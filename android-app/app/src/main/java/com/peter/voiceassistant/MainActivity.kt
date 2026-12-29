package com.peter.voiceassistant

import android.Manifest
import android.app.Activity
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.PackageManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.view.View
import android.widget.AdapterView
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.EditText
import android.widget.ListView
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import com.peter.voiceassistant.accessibility.AccessibilitySettingsActivity
import com.peter.voiceassistant.agent.PhoneAgentSettings
import com.peter.voiceassistant.agent.PhoneAgentSettingsActivity
import com.peter.voiceassistant.notifications.NotificationSettingsActivity
import com.peter.voiceassistant.dashboard.DashboardActivity
import com.peter.voiceassistant.dashboard.MemoryActivity
import com.peter.voiceassistant.overlay.ConversationSignals
import com.peter.voiceassistant.overlay.PeterOverlayService
import java.text.SimpleDateFormat
import java.util.Calendar
import java.util.Date
import java.util.Locale

/**
 * Peter APK v1 — the native face for Peter.
 *
 * Peter himself keeps running in Termux (laptop: `python main.py`);
 * this app only talks to his local dashboard server over
 * POST /command on 127.0.0.1. Tap the mic, speak, Peter answers
 * out loud.
 *
 * v1 limits (honest): tap-to-talk only — there is NO wake word in
 * the app yet ("Hey Peter" listening lives in Termux Peter, not
 * here). Speech recognition is Android's SpeechRecognizer, which
 * needs network unless an on-device pack is installed. No offline
 * speech-to-text yet.
 *
 * v2 (v3.7.0, B6/B7): the app now owns time and listening —
 * foreground "Hey Peter" service (opt-in, OFF by default), exact
 * alarms that survive a reboot, reminder/nudge/low-battery
 * notifications, a bank-SMS expense review screen (pending approval
 * only), and on-device photo OCR (ML Kit, Gradle build only).
 * Framework classes only (no AndroidX): the app builds with just
 * the Android SDK + the Kotlin compiler, no library downloads —
 * except ONNX Runtime, which the build scripts fetch as an AAR for
 * the wake-word detector (see tools/build-manual.sh).
 */
class MainActivity : Activity(), TextToSpeech.OnInitListener {

    companion object {
        private const val PREFS = "peter_prefs"
        private const val KEY_SERVER = "server_url"
        private const val KEY_TOKEN = "dashboard_token"
        private const val KEY_LANG = "language"
        private const val DEFAULT_SERVER = "http://127.0.0.1:8765"
        private const val REQ_MIC = 1
        private const val REQ_MIC_FOR_OVERLAY = 2
        private const val REQ_NOTIFICATIONS = 6
        private const val STATUS_CHECK_MS = 10_000L
    }

    // Language choices: what you speak + what Peter answers in.
    // Bhojpuri has no native TTS voice — Hindi voice reads it,
    // same as Termux Peter.
    private val languages = listOf("English", "Hindi", "Bhojpuri")
    private val speechLocales = mapOf(
        "English" to "en-IN",
        "Hindi" to "hi-IN",
        "Bhojpuri" to "hi-IN"
    )
    private val ttsLocales = mapOf(
        "English" to Locale("en", "IN"),
        "Hindi" to Locale("hi", "IN"),
        "Bhojpuri" to Locale("hi", "IN")
    )

    private lateinit var statusDot: TextView
    private lateinit var statusText: TextView
    private lateinit var statusHint: TextView
    private lateinit var micIndicator: TextView
    private lateinit var wakeWordButton: Button
    private lateinit var reminderText: EditText
    private lateinit var reminderTime: EditText
    private lateinit var chatList: ListView
    private lateinit var heardText: TextView
    private lateinit var textInput: EditText
    private lateinit var micButton: Button
    private lateinit var langSpinner: Spinner
    private lateinit var serverInput: EditText
    private lateinit var tokenInput: EditText

    private lateinit var adapter: ChatAdapter
    private var tts: TextToSpeech? = null
    private var recognizer: SpeechRecognizer? = null
    private var listening = false
    private var connected = false

    /** Visible mic indicator: while the wake-word service runs, Peter is listening. */
    private val micStateReceiver = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            val on = intent.getBooleanExtra(
                PeterListeningService.EXTRA_LISTENING, false
            )
            micIndicator.text = if (on) {
                "● Listening for \"Hey Peter\" — tap the wake-word button to stop."
            } else {
                ""
            }
            updateWakeWordButton()
        }
    }

    private val handler = Handler(Looper.getMainLooper())
    private val statusChecker = object : Runnable {
        override fun run() {
            checkConnection()
            handler.postDelayed(this, STATUS_CHECK_MS)
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_main)

        statusDot = findViewById(R.id.statusDot)
        statusText = findViewById(R.id.statusText)
        statusHint = findViewById(R.id.statusHint)
        micIndicator = findViewById(R.id.micIndicator)
        wakeWordButton = findViewById(R.id.wakeWordButton)
        reminderText = findViewById(R.id.reminderText)
        reminderTime = findViewById(R.id.reminderTime)
        chatList = findViewById(R.id.chatList)
        heardText = findViewById(R.id.heardText)
        textInput = findViewById(R.id.textInput)
        micButton = findViewById(R.id.micButton)
        langSpinner = findViewById(R.id.langSpinner)
        serverInput = findViewById(R.id.serverInput)
        tokenInput = findViewById(R.id.tokenInput)

        adapter = ChatAdapter(this, mutableListOf())
        chatList.adapter = adapter
        adapter.add(ChatMessage(false, "Namaste! Main Peter hoon. Mic dabao aur bolo."))

        val prefs = getSharedPreferences(PREFS, MODE_PRIVATE)
        serverInput.setText(prefs.getString(KEY_SERVER, DEFAULT_SERVER))
        tokenInput.setText(prefs.getString(KEY_TOKEN, ""))

        langSpinner.adapter = ArrayAdapter(
            this, android.R.layout.simple_spinner_dropdown_item, languages
        )
        langSpinner.setSelection(
            languages.indexOf(prefs.getString(KEY_LANG, "Hindi") ?: "Hindi")
                .takeIf { it >= 0 } ?: 1
        )
        langSpinner.onItemSelectedListener =
            object : AdapterView.OnItemSelectedListener {
                override fun onItemSelected(
                    parent: AdapterView<*>?, v: View?,
                    pos: Int, id: Long
                ) {
                    prefs.edit().putString(KEY_LANG, languages[pos]).apply()
                    applyTtsLanguage()
                }

                override fun onNothingSelected(parent: AdapterView<*>?) {}
            }

        try {
            tts = TextToSpeech(this, this)
        } catch (_: Exception) {
            tts = null
        }

        try {
            PeterNotifications.createChannels(this)
        } catch (_: Exception) {
        }
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS)
                != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(
                arrayOf(Manifest.permission.POST_NOTIFICATIONS),
                REQ_NOTIFICATIONS
            )
        }

        wakeWordButton.setOnClickListener { onWakeWordTapped() }
        findViewById<Button>(R.id.launchOverlayButton).setOnClickListener {
            onLaunchOverlayTapped()
        }
        findViewById<Button>(R.id.phoneAgentSettingsButton).setOnClickListener {
            startActivity(Intent(this, PhoneAgentSettingsActivity::class.java))
        }
        findViewById<Button>(R.id.smsReviewButton).setOnClickListener {
            startActivity(Intent(this, SmsReviewActivity::class.java))
        }
        findViewById<Button>(R.id.visionButton).setOnClickListener {
            startActivity(Intent(this, VisionActivity::class.java))
        }
        findViewById<Button>(R.id.dashboardButton).setOnClickListener {
            startActivity(Intent(this, DashboardActivity::class.java))
        }
        findViewById<Button>(R.id.memoryButton).setOnClickListener {
            startActivity(Intent(this, MemoryActivity::class.java))
        }
        findViewById<Button>(R.id.accessibilityButton).setOnClickListener {
            startActivity(Intent(this, AccessibilitySettingsActivity::class.java))
        }
        findViewById<Button>(R.id.notificationButton).setOnClickListener {
            startActivity(Intent(this, NotificationSettingsActivity::class.java))
        }
        findViewById<Button>(R.id.setReminderButton).setOnClickListener {
            onSetReminderTapped()
        }
        findViewById<Button>(R.id.syncNudgesButton).setOnClickListener {
            onSyncNudgesTapped()
        }
        updateWakeWordButton()
        if (intent?.getBooleanExtra(PeterListeningService.ACTION_WAKE, false) == true) {
            onMicTapped()
        }

        micButton.setOnClickListener { onMicTapped() }
        findViewById<Button>(R.id.sendButton).setOnClickListener {
            val text = textInput.text.toString().trim()
            if (text.isNotEmpty()) {
                textInput.setText("")
                sendCommand(text)
            }
        }
        findViewById<Button>(R.id.saveServerButton).setOnClickListener {
            val url = serverInput.text.toString().trim()
            if (url.isEmpty()) {
                Toast.makeText(this, "Server address khaali hai", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val token = tokenInput.text.toString().trim()
            prefs.edit()
                .putString(KEY_SERVER, url)
                .putString(KEY_TOKEN, token)
                .apply()
            Toast.makeText(this, "Server saved", Toast.LENGTH_SHORT).show()
            checkConnection()
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        // Woken by "Hey Peter": start tap-to-talk at once.
        if (intent.getBooleanExtra(PeterListeningService.ACTION_WAKE, false)) {
            onMicTapped()
        }
    }

    override fun onResume() {
        super.onResume()
        // A low-battery notice from earlier is stale once the phone
        // is charging or back above 20% — clear it, do not leave it
        // sitting there after the problem is gone.
        try {
            if (BatteryReceiver.isCharging(this) ||
                BatteryReceiver.batteryPercent(this) >= 20
            ) {
                PeterNotifications.cancelLowBattery(this)
            }
        } catch (_: Exception) {
        }
        handler.post(statusChecker)
        // Android 14+ (targetSdk 34) requires RECEIVER_NOT_EXPORTED for
        // non-system broadcasts; omitting it throws SecurityException on launch.
        val micFilter = IntentFilter(PeterListeningService.ACTION_MIC_STATE)
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                registerReceiver(micStateReceiver, micFilter, Context.RECEIVER_NOT_EXPORTED)
            } else {
                @Suppress("UnspecifiedRegisterReceiverFlag")
                registerReceiver(micStateReceiver, micFilter)
            }
        } catch (_: Exception) {
        }
        updateWakeWordButton()
        val overlayTurns = PhoneAgentSettings.consumeOverlayTurns(this)
        if (overlayTurns.isNotEmpty()) {
            overlayTurns.forEach { (fromUser, text) ->
                adapter.add(ChatMessage(fromUser, text))
            }
            chatList.setSelection(adapter.count - 1)
        }
    }

    override fun onPause() {
        super.onPause()
        handler.removeCallbacks(statusChecker)
        try {
            unregisterReceiver(micStateReceiver)
        } catch (_: Exception) {
        }
        stopListening()
    }

    override fun onDestroy() {
        tts?.stop()
        tts?.shutdown()
        recognizer?.destroy()
        super.onDestroy()
    }

    // -- TextToSpeech ------------------------------------------------------

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) applyTtsLanguage()
    }

    private fun applyTtsLanguage() {
        val lang = currentLanguage()
        val locale = ttsLocales[lang] ?: Locale("hi", "IN")
        val result = tts?.setLanguage(locale)
        if (result == TextToSpeech.LANG_MISSING_DATA ||
            result == TextToSpeech.LANG_NOT_SUPPORTED
        ) {
            Toast.makeText(
                this,
                "$lang voice not on this phone — using the default voice",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    private fun speak(text: String) {
        tts?.speak(text, TextToSpeech.QUEUE_FLUSH, null, "peter-reply")
    }

    // -- Connection ----------------------------------------------------------

    private fun serverUrl(): String =
        getSharedPreferences(PREFS, MODE_PRIVATE)
            .getString(KEY_SERVER, DEFAULT_SERVER) ?: DEFAULT_SERVER

    /** The dashboard token, saved once from Peter's first dashboard start. */
    private fun dashboardToken(): String? =
        getSharedPreferences(PREFS, MODE_PRIVATE)
            .getString(KEY_TOKEN, "")?.takeIf { it.isNotBlank() }

    private fun currentLanguage(): String =
        langSpinner.selectedItem?.toString() ?: "Hindi"

    private fun checkConnection() {
        val url = serverUrl()
        Thread {
            val ok = PeterClient(url).ping()
            runOnUiThread {
                connected = ok
                statusDot.text = "●"
                statusDot.setTextColor(
                    if (ok) 0xFF2E7D32.toInt() else 0xFFC62828.toInt()
                )
                statusText.text = if (ok) {
                    "Connected to Peter ($url)"
                } else {
                    "Not connected — start Peter with --dashboard"
                }
                statusHint.text = if (ok) {
                    "Peter is running. Tap the mic and speak."
                } else {
                    "On the phone: in Termux run Peter with --dashboard. " +
                        "On the laptop: python main.py --dashboard."
                }
            }
        }.start()
    }

    // -- Commands ------------------------------------------------------------

    private fun sendCommand(text: String) {
        adapter.add(ChatMessage(true, text))
        chatList.setSelection(adapter.count - 1)
        val canUseOverlay = PhoneAgentSettings.canDrawOverlay(this) &&
            checkSelfPermission(Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED
        val wantsScreenAgent = ConversationSignals.isScreenOrAppTask(text) ||
            (!connected && PhoneAgentSettings.getGeminiApiKey(this).isNotEmpty())
        if (wantsScreenAgent && canUseOverlay) {
            adapter.add(ChatMessage(false, "Floating assistant overlay par kaam shuru kar raha hoon…"))
            chatList.setSelection(adapter.count - 1)
            PeterOverlayService.start(this, initialQuery = text)
            return
        }
        if (!connected) {
            val msg = "Peter se connection nahi hai — pehle Peter ko " +
                "--dashboard ke saath chalao, ya Agent Settings me overlay & Gemini key set karo."
            adapter.add(ChatMessage(false, msg))
            speak(msg)
            return
        }
        val url = serverUrl()
        Thread {
            val client = PeterClient(url, dashboardToken())
            val reply = client.sendCommand(text)
            runOnUiThread {
                val answer = reply?.takeIf { it.isNotBlank() }
                    ?: if (client.lastHttpCode == 401) {
                        "Token galat hai ya khaali hai — Peter ke dashboard " +
                            "token ko neeche paste karo aur Save dabao. " +
                            "Token Peter ke pehli baar --dashboard chalane par milta hai."
                    } else {
                        "Peter ne kuch jawab nahi diya."
                    }
                adapter.add(ChatMessage(false, answer))
                chatList.setSelection(adapter.count - 1)
                speak(answer)
            }
        }.start()
    }

    // -- Wake word (v2, opt-in, OFF by default) -----------------------

    private fun updateWakeWordButton() {
        val enabled = WakeWordSettings.isEnabled(this)
        wakeWordButton.text = if (enabled) {
            "“Hey Peter” ON — tap to turn off"
        } else {
            "“Hey Peter” OFF — tap to turn on"
        }
    }

    private fun onWakeWordTapped() {
        if (WakeWordSettings.isEnabled(this)) {
            WakeWordSettings.setEnabled(this, false)
            PeterListeningService.stop(this)
            updateWakeWordButton()
            Toast.makeText(this, "“Hey Peter” band ho gaya.", Toast.LENGTH_SHORT).show()
            return
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQ_MIC)
            Toast.makeText(
                this,
                "Mic permission milne par “Hey Peter” on karna — dobara dabao.",
                Toast.LENGTH_LONG
            ).show()
            return
        }
        if (WakeWordSettings.isBatterySaverOn(this)) {
            Toast.makeText(
                this,
                "Battery saver on hai — “Hey Peter” battery saver me nahi chalta.",
                Toast.LENGTH_LONG
            ).show()
            return
        }
        if (WakeWordSettings.isBatteryLow(this)) {
            Toast.makeText(
                this,
                "Battery low hai — pehle phone charge karo, phir " +
                    "“Hey Peter” on karna.",
                Toast.LENGTH_LONG
            ).show()
            return
        }
        WakeWordSettings.setEnabled(this, true)
        PeterListeningService.start(this)
        updateWakeWordButton()
        Toast.makeText(
            this,
            "“Hey Peter” on — Peter ab background me sun raha hai. " +
                "Upar notification dikhega jab tak sun raha hai.",
            Toast.LENGTH_LONG
        ).show()
    }

    private fun onLaunchOverlayTapped() {
        if (!PhoneAgentSettings.canDrawOverlay(this)) {
            Toast.makeText(
                this,
                "Floating overlay ke liye pehle permission allow karein.",
                Toast.LENGTH_LONG,
            ).show()
            startActivity(Intent(this, PhoneAgentSettingsActivity::class.java))
            return
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), REQ_MIC_FOR_OVERLAY)
            return
        }
        PeterOverlayService.start(this)
        handler.postDelayed({
            if (!isFinishing && !isDestroyed && PeterOverlayService.isRunning) {
                moveTaskToBack(true)
            }
        }, 650L)
    }

    // -- Quick reminder (v2, exact alarm) --------------------------------

    private fun onSetReminderTapped() {
        val text = reminderText.text.toString().trim()
        val time = reminderTime.text.toString().trim()
        if (text.isEmpty() || time.isEmpty()) {
            Toast.makeText(
                this, "Reminder text aur time (HH:MM) dono likho.",
                Toast.LENGTH_SHORT
            ).show()
            return
        }
        val parts = time.split(":")
        val hour = parts.getOrNull(0)?.toIntOrNull()
        val minute = parts.getOrNull(1)?.toIntOrNull()
        if (parts.size != 2 || hour == null || minute == null ||
            hour !in 0..23 || minute !in 0..59
        ) {
            Toast.makeText(
                this, "Time HH:MM me likho, jaise 07:30.",
                Toast.LENGTH_SHORT
            ).show()
            return
        }
        val trigger = Calendar.getInstance().apply {
            set(Calendar.HOUR_OF_DAY, hour)
            set(Calendar.MINUTE, minute)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
            if (timeInMillis <= System.currentTimeMillis()) {
                add(Calendar.DAY_OF_YEAR, 1)
            }
        }.timeInMillis
        val alarm = PeterAlarm(
            id = System.currentTimeMillis(),
            triggerAtMillis = trigger,
            text = text
        )
        val result = AlarmScheduler.schedule(this, alarm)
        reminderText.setText("")
        reminderTime.setText("")
        val whenText = SimpleDateFormat("h:mm a", Locale.getDefault())
            .format(Date(trigger))
        if (result == AlarmScheduler.Result.EXACT) {
            Toast.makeText(
                this, "Reminder set: $whenText — \"$text\"",
                Toast.LENGTH_SHORT
            ).show()
        } else {
            Toast.makeText(
                this,
                "Reminder set (inexact): exact alarms are off in Settings, " +
                    "so $whenText par thoda late baj sakta hai.",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    // -- Routine nudges (v3.8.0, APK v3) --------------------------------
    //
    // Ask Peter for the routine patterns he learned on-device and
    // schedule a weekly nudge for each (5 min before the pattern
    // hour, nudges channel). Nothing is scheduled when Peter has no
    // patterns — learning is opt-in, "learn my routine" turns it on.

    private fun onSyncNudgesTapped() {
        // No `connected` gate here on purpose: that flag is only as
        // fresh as the last 10-second status check, so it can say
        // "not connected" about a Peter that just started. The sync
        // itself reports NOT_CONNECTED when Peter really is not
        // there — the outcome is the source of truth, not the flag.
        Toast.makeText(this, "Routine sync ho rahi hai…", Toast.LENGTH_SHORT).show()
        val url = serverUrl()
        val token = dashboardToken()
        val appContext = applicationContext
        Thread {
            val outcome = NudgeSync.syncNow(appContext, url, token)
            runOnUiThread {
                // The activity may be gone by the time the network
                // answers; toasting into a dead activity crashes.
                if (isFinishing || isDestroyed) return@runOnUiThread
                val msg = when (outcome.kind) {
                    NudgeSync.Kind.SYNCED -> if (outcome.count == 1) {
                        "1 routine nudge set — Peter will remind you before your usual time."
                    } else {
                        "${outcome.count} routine nudges set — Peter will remind you before your usual times."
                    }
                    NudgeSync.Kind.NONE ->
                        "Peter ne abhi koi routine nahi seekhi — " +
                            "pehle usse kaho 'learn my routine'."
                    NudgeSync.Kind.NOT_CONNECTED ->
                        "Peter se connection nahi hai — pehle Peter ko " +
                            "--dashboard ke saath chalao."
                    NudgeSync.Kind.UNAUTHORISED ->
                        "Token galat hai ya khaali hai — Peter ke dashboard " +
                            "token ko neeche paste karo aur Save dabao."
                }
                Toast.makeText(this, msg, Toast.LENGTH_LONG).show()
            }
        }.start()
    }

    // -- Tap-to-talk ---------------------------------------------------------

    private fun onMicTapped() {
        if (listening) {
            stopListening()
            return
        }
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(
                arrayOf(Manifest.permission.RECORD_AUDIO), REQ_MIC
            )
            return
        }
        startListening()
    }

    override fun onRequestPermissionsResult(
        requestCode: Int, permissions: Array<out String>, grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_MIC_FOR_OVERLAY &&
            grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED
        ) {
            onLaunchOverlayTapped()
        } else if (requestCode == REQ_MIC &&
            grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED
        ) {
            startListening()
        } else if (requestCode == REQ_MIC || requestCode == REQ_MIC_FOR_OVERLAY) {
            Toast.makeText(
                this,
                "Mic permission ke bina Peter sun nahi sakta",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    private fun startListening() {
        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            Toast.makeText(
                this,
                "Speech recognition is not available on this phone",
                Toast.LENGTH_LONG
            ).show()
            return
        }
        recognizer?.destroy()
        recognizer = SpeechRecognizer.createSpeechRecognizer(this).apply {
            setRecognitionListener(object : RecognitionListener {
                override fun onReadyForSpeech(params: Bundle?) {
                    heardText.text = "Sun raha hoon… bolo."
                }

                override fun onResults(results: Bundle?) {
                    val heard = results
                        ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                        ?.firstOrNull().orEmpty()
                    stopListening()
                    if (heard.isBlank()) {
                        heardText.text = "Kuch sunaai nahi diya — dobara bolo."
                        return
                    }
                    heardText.text = "Heard: $heard"
                    sendCommand(heard)
                }

                override fun onError(error: Int) {
                    stopListening()
                    heardText.text = when (error) {
                        SpeechRecognizer.ERROR_NO_MATCH ->
                            "Samajh nahi aaya — dobara bolo."
                        SpeechRecognizer.ERROR_NETWORK,
                        SpeechRecognizer.ERROR_SERVER ->
                            "Speech recognition needs internet on this phone."
                        SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS ->
                            "Mic permission nahi mili."
                        else -> "Mic error ($error) — dobara try karo."
                    }
                }

                override fun onBeginningOfSpeech() {}
                override fun onBufferReceived(buffer: ByteArray?) {}
                override fun onEndOfSpeech() {}
                override fun onEvent(eventType: Int, params: Bundle?) {}
                override fun onPartialResults(partialResults: Bundle?) {}
                override fun onRmsChanged(rmsdB: Float) {}
            })
        }
        val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
            putExtra(
                RecognizerIntent.EXTRA_LANGUAGE_MODEL,
                RecognizerIntent.LANGUAGE_MODEL_FREE_FORM
            )
            putExtra(
                RecognizerIntent.EXTRA_LANGUAGE,
                speechLocales[currentLanguage()] ?: "hi-IN"
            )
            putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
        }
        listening = true
        micButton.text = "■ Stop — sun raha hoon…"
        recognizer?.startListening(intent)
    }

    private fun stopListening() {
        if (!listening) return
        listening = false
        micButton.text = "🎙 Tap to talk"
        try {
            recognizer?.stopListening()
        } catch (_: Exception) {
        }
    }
}
