package com.peter.voiceassistant

import android.Manifest
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.media.AudioFormat
import android.media.AudioRecord
import android.media.MediaRecorder
import android.os.Build
import android.os.IBinder
import android.provider.Settings
import android.app.NotificationManager
import com.peter.voiceassistant.agent.PhoneAgentSettings
import com.peter.voiceassistant.overlay.PeterOverlayService

/**
 * Foreground service that listens for "Hey Peter" (v3.7.0, B6).
 *
 * Android 8+ requires always-on listening to run as a foreground
 * service with a persistent notification ("Peter is listening") —
 * that notification is also the visible mic indicator: while this
 * service runs, Peter is listening, and the user can see it in the
 * status bar and in the app. There is no silent background listening.
 *
 * On wake (score >= 0.7) the service stops itself, opens Peter's
 * main screen, and the main screen starts tap-to-talk listening
 * immediately — the user speaks their command right away. The
 * detector keeps its state across the handover (reset on start).
 *
 * Battery: the service checks [WakeWordSettings.shouldListen] before
 * starting and stops itself when battery saver turns on (see
 * [BatteryReceiver] for the low-battery path). Listening is also
 * capped by a 1-hour session: after 60 minutes the service stops
 * with a notification, so a forgotten toggle cannot drain the phone
 * overnight. The user turns it on again from the app.
 *
 * Honest limits: the shipped model is TTS-trained and false-triggers
 * on "peter pan" (~0.97, v3.6.0 A12). The service does not claim
 * otherwise. If the ONNX models fail to load, the service refuses to
 * start and the app says why — it never pretends to listen.
 */
class PeterListeningService : Service() {

    companion object {
        const val ACTION_WAKE = "com.peter.voiceassistant.WAKE"
        const val ACTION_MIC_STATE = "com.peter.voiceassistant.MIC_STATE"
        const val EXTRA_LISTENING = "listening"

        /** One listening session stops by itself after this long. */
        const val MAX_SESSION_MS = 60 * 60 * 1000L

        fun start(context: Context) {
            if (!WakeWordSettings.shouldListen(context)) return
            val intent = Intent(context, PeterListeningService::class.java)
            // Framework only (no AndroidX): startForegroundService on O+.
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                context.startForegroundService(intent)
            } else {
                context.startService(intent)
            }
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, PeterListeningService::class.java))
            broadcastMicState(context, false)
        }

        fun broadcastMicState(context: Context, listening: Boolean) {
            context.sendBroadcast(Intent(ACTION_MIC_STATE).apply {
                putExtra(EXTRA_LISTENING, listening)
                setPackage(context.packageName)
            })
        }
    }

    private var listeningThread: Thread? = null
    private var stopRequested = false
    private var startedAt = 0L

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        PeterNotifications.createChannels(this)
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (!WakeWordSettings.shouldListen(this)) {
            stopSelf()
            return START_NOT_STICKY
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            stopSelf()
            return START_NOT_STICKY
        }
        // Promote immediately before ONNX model loading so Android 12–15
        // never raises ForegroundServiceDidNotStartInTimeException.
        val listeningNotif = PeterNotifications.listeningNotification(
            this, "Listening for \"Hey Peter\" — tap to stop."
        )
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                startForeground(
                    PeterNotifications.NOTIF_LISTENING,
                    listeningNotif,
                    ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE,
                )
            } else {
                startForeground(PeterNotifications.NOTIF_LISTENING, listeningNotif)
            }
        } catch (_: Exception) {
            stopSelf()
            return START_NOT_STICKY
        }
        val detector = OnnxWakeWordDetector(this)
        if (!detector.isReady) {
            // Never pretend to listen: tell the user and stop.
            PeterNotifications.createChannels(this)
            (getSystemService(NOTIFICATION_SERVICE) as NotificationManager).notify(
                PeterNotifications.NOTIF_LISTENING,
                PeterNotifications.listeningNotification(
                    this,
                    detector.loadError ?: "Wake word is not available on this phone."
                )
            )
            detector.close()
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                stopForeground(STOP_FOREGROUND_DETACH)
            }
            stopSelf()
            return START_NOT_STICKY
        }
        startedAt = System.currentTimeMillis()
        broadcastMicState(this, true)
        stopRequested = false
        listeningThread = Thread({ listenLoop(detector) }, "peter-wakeword").apply { start() }
        return START_STICKY
    }

    private fun listenLoop(detector: OnnxWakeWordDetector) {
        val bufferSize = AudioRecord.getMinBufferSize(
            WakeWordFramer.SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT
        ).coerceAtLeast(WakeWordFramer.FRAME_SAMPLES * 2)
        val recorder = AudioRecord(
            MediaRecorder.AudioSource.MIC,
            WakeWordFramer.SAMPLE_RATE,
            AudioFormat.CHANNEL_IN_MONO,
            AudioFormat.ENCODING_PCM_16BIT,
            bufferSize
        )
        try {
            recorder.startRecording()
            val frame = ShortArray(WakeWordFramer.FRAME_SAMPLES)
            while (!stopRequested) {
                if (System.currentTimeMillis() - startedAt > MAX_SESSION_MS) {
                    // One-hour session cap: stop, do not drain overnight.
                    PeterNotifications.postNudge(
                        this,
                        "Peter stopped listening after an hour to save battery. " +
                            "Turn \"Hey Peter\" on again from the app if you want it."
                    )
                    break
                }
                if (WakeWordSettings.isBatterySaverOn(this)) break
                var read = 0
                while (read < frame.size) {
                    val n = recorder.read(frame, read, frame.size - read)
                    if (n <= 0) break
                    read += n
                }
                if (read < frame.size) continue
                val score = try {
                    detector.feed(frame)
                } catch (_: Exception) {
                    null
                }
                if (score != null && score >= OnnxWakeWordDetector.THRESHOLD) {
                    onWake()
                    break
                }
            }
        } catch (_: Exception) {
            // Mic errors end listening; the app stays usable for tap-to-talk.
        } finally {
            try { recorder.stop() } catch (_: Exception) {}
            recorder.release()
            detector.close()
            broadcastMicState(this, false)
            stopSelf()
        }
    }

    private fun onWake() {
        if (PhoneAgentSettings.isOverlayOnWakeEnabled(this) &&
            Settings.canDrawOverlays(this)
        ) {
            PeterOverlayService.start(this, fromWakeWord = true)
            return
        }
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or
                Intent.FLAG_ACTIVITY_CLEAR_TOP or
                Intent.FLAG_ACTIVITY_SINGLE_TOP
            putExtra(ACTION_WAKE, true)
        }
        startActivity(intent)
    }

    override fun onDestroy() {
        stopRequested = true
        listeningThread?.interrupt()
        broadcastMicState(this, false)
        super.onDestroy()
    }
}
