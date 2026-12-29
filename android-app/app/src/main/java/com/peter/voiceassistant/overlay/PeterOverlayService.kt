package com.peter.voiceassistant.overlay

import android.Manifest
import android.annotation.SuppressLint
import android.app.Service
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.content.pm.ServiceInfo
import android.content.res.Configuration
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.RectF
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.media.AudioManager
import android.media.ToneGenerator
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import android.provider.Settings
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.speech.tts.TextToSpeech
import android.speech.tts.UtteranceProgressListener
import android.text.TextUtils
import android.util.DisplayMetrics
import android.view.ContextThemeWrapper
import android.view.Gravity
import android.view.MotionEvent
import android.view.View
import android.view.WindowManager
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import com.peter.voiceassistant.MainActivity
import com.peter.voiceassistant.PeterClient
import com.peter.voiceassistant.PeterListeningService
import com.peter.voiceassistant.PeterNotifications
import com.peter.voiceassistant.WakeWordSettings
import com.peter.voiceassistant.agent.GeminiVisionClient
import com.peter.voiceassistant.agent.PhoneAgentProtocol
import com.peter.voiceassistant.agent.PhoneAgentRunner
import com.peter.voiceassistant.agent.PhoneAgentSettings
import org.json.JSONObject
import java.util.Locale
import kotlin.math.abs

/**
 * System-wide floating overlay assistant for Peter (`SYSTEM_ALERT_WINDOW`).
 *
 * Renders:
 * 1. Animated rainbow screen-edge glow (`EdgeGlowView`),
 * 2. Draggable floating mascot bubble + live Hindi/Hinglish step pill + Stop button,
 * 3. Floating transcription / response / action-steps / confirmation card with
 *    "Open chat", "Say the next thing, or 'bye'", and continuous voice follow-up.
 */
class PeterOverlayService : Service(), TextToSpeech.OnInitListener {

    companion object {
        const val ACTION_SHOW = "com.peter.voiceassistant.overlay.SHOW"
        const val ACTION_STOP = "com.peter.voiceassistant.overlay.STOP"
        const val EXTRA_INITIAL_QUERY = "initial_query"
        const val EXTRA_FROM_WAKE_WORD = "from_wake_word"

        private const val PREFS_MAIN = "peter_prefs"
        private const val KEY_SERVER = "server_url"
        private const val KEY_TOKEN = "dashboard_token"
        private const val KEY_LANG = "language"
        private const val DEFAULT_SERVER = "http://127.0.0.1:8765"

        @Volatile
        var isRunning: Boolean = false
            private set

        fun start(
            context: Context,
            initialQuery: String? = null,
            fromWakeWord: Boolean = false,
        ) {
            if (!Settings.canDrawOverlays(context)) {
                Toast.makeText(
                    context,
                    "Floating overlay ke liye 'Display over other apps' permission chahiye.",
                    Toast.LENGTH_LONG,
                ).show()
                return
            }
            if (context.checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED
            ) {
                Toast.makeText(
                    context,
                    "Floating assistant ke liye Microphone permission chahiye.",
                    Toast.LENGTH_LONG,
                ).show()
                return
            }
            val intent = Intent(context, PeterOverlayService::class.java).apply {
                action = ACTION_SHOW
                if (!initialQuery.isNullOrBlank()) putExtra(EXTRA_INITIAL_QUERY, initialQuery)
                putExtra(EXTRA_FROM_WAKE_WORD, fromWakeWord)
            }
            // When launched from an Activity UI button, startService() avoids
            // Android 14/15 ForegroundServiceDidNotStartInTimeException while the
            // service still promotes to foreground best-effort inside onStartCommand.
            // Use startForegroundService() only when waking from background.
            try {
                if (fromWakeWord && Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                    context.startForegroundService(intent)
                } else {
                    context.startService(intent)
                }
            } catch (e: Exception) {
                try {
                    if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
                        context.startForegroundService(intent)
                    } else {
                        context.startService(intent)
                    }
                } catch (e2: Exception) {
                    Toast.makeText(
                        context,
                        "Floating overlay start error: ${e2.javaClass.simpleName}: ${e2.message}",
                        Toast.LENGTH_LONG,
                    ).show()
                }
            }
        }

        fun stop(context: Context) {
            context.stopService(Intent(context, PeterOverlayService::class.java))
        }
    }

    private lateinit var windowManager: WindowManager
    private val mainHandler = Handler(Looper.getMainLooper())

    private var edgeGlowView: EdgeGlowView? = null
    private var mascotDock: LinearLayout? = null
    private var mascotView: PeterMascotView? = null
    private var pillContainer: LinearLayout? = null
    private var pillBadge: TextView? = null
    private var pillText: TextView? = null
    private var pillStopButton: TextView? = null

    private var cardDock: LinearLayout? = null
    private var cardHeaderTitle: TextView? = null
    private var cardBodyScroll: ScrollView? = null
    private var cardBodyText: TextView? = null
    private var cardMicWave: MiniMicWaveView? = null
    private var cardStepsToggle: TextView? = null
    private var cardStepsList: TextView? = null
    private var cardActionsRow: LinearLayout? = null
    private var cardOpenChatButton: Button? = null
    private var cardSpeakButton: Button? = null
    private var cardConfirmRow: LinearLayout? = null
    private var cardConfirmYes: Button? = null
    private var cardConfirmNo: Button? = null
    private var cardFooterHint: TextView? = null

    private var mascotParams: WindowManager.LayoutParams? = null
    private var cardParams: WindowManager.LayoutParams? = null

    private var visualState: AgentVisualState = AgentVisualState.IDLE
    private var toneGenerator: ToneGenerator? = null
    private var tts: TextToSpeech? = null
    private var ttsReady = false
    private var recognizer: SpeechRecognizer? = null
    private var isListeningStt = false
    private var followUpAfterTts = false
    private var wakeWordPausedForOverlay = false

    private var agentRunner: PhoneAgentRunner? = null
    private var agentThread: Thread? = null
    private var pendingConfirmDecision: ((Boolean) -> Unit)? = null
    private var pendingHandoffDecision: ((Boolean) -> Unit)? = null
    private val conversationHistory = mutableListOf<String>()
    private val sessionArtifacts = mutableListOf<String>()
    private var latestSteps: List<AgentStepEntry> = emptyList()
    private var stepsExpanded = false
    private var lastStepSpokenAt = 0L
    private var lastStepSpokenText = ""

    private val idleDismissRunnable = Runnable {
        if (visualState == AgentVisualState.WAITING_FOLLOWUP && !isListeningStt) {
            stopSelf()
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onCreate() {
        super.onCreate()
        isRunning = true
        try {
            PeterNotifications.createChannels(this)
        } catch (_: Exception) {
        }
        windowManager = getSystemService(WINDOW_SERVICE) as WindowManager
        try {
            tts = TextToSpeech(this, this)
        } catch (_: Exception) {
            tts = null
        }
    }

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == ACTION_STOP) {
            stopSelf()
            return START_NOT_STICKY
        }

        if (!Settings.canDrawOverlays(this)) {
            Toast.makeText(
                this,
                "Floating overlay ke liye 'Display over other apps' permission chahiye.",
                Toast.LENGTH_LONG,
            ).show()
            stopSelf()
            return START_NOT_STICKY
        }

        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO)
            == PackageManager.PERMISSION_GRANTED
        ) {
            val notif = PeterNotifications.listeningNotification(
                this,
                "${PhoneAgentSettings.getPersonaName(this)} floating assistant active",
            )
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.UPSIDE_DOWN_CAKE) {
                    startForeground(
                        PeterNotifications.NOTIF_OVERLAY,
                        notif,
                        ServiceInfo.FOREGROUND_SERVICE_TYPE_MICROPHONE,
                    )
                } else {
                    startForeground(PeterNotifications.NOTIF_OVERLAY, notif)
                }
            } catch (_: Exception) {
                // Best-effort foreground promotion: keep the TYPE_APPLICATION_OVERLAY
                // windows running instead of silently killing the overlay on Android 14/15
                // OEM restrictions (e.g., Xiaomi/Realme/Samsung FGS eligibility timing).
            }
        }

        // Pause background wake-word AudioRecord while SpeechRecognizer is active
        if (WakeWordSettings.isEnabled(this)) {
            wakeWordPausedForOverlay = true
            PeterListeningService.stop(this)
        }

        if (mascotDock == null) {
            if (!attachOverlays()) {
                stopSelf()
                return START_NOT_STICKY
            }
        }

        val initialQuery = intent?.getStringExtra(EXTRA_INITIAL_QUERY)?.trim()
        if (!initialQuery.isNullOrEmpty()) {
            handleSpokenCommand(initialQuery)
        } else {
            startVoiceTurn(followUp = false)
        }
        return START_NOT_STICKY
    }

    override fun onDestroy() {
        isRunning = false
        mainHandler.removeCallbacksAndMessages(null)
        agentRunner?.cancel()
        stopStt()
        try {
            recognizer?.destroy()
        } catch (_: Exception) {
        }
        recognizer = null
        try {
            tts?.stop()
            tts?.shutdown()
        } catch (_: Exception) {
        }
        tts = null
        try {
            toneGenerator?.release()
        } catch (_: Exception) {
        }
        toneGenerator = null
        detachOverlays()

        if (wakeWordPausedForOverlay && WakeWordSettings.shouldListen(this)) {
            PeterListeningService.start(this)
        }
        super.onDestroy()
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        val (screenW, screenH) = screenSizePx()
        val isLandscape = newConfig.orientation == Configuration.ORIENTATION_LANDSCAPE
        val mascotSize = dp(64)
        mascotParams?.let { mp ->
            mp.x = mp.x.coerceIn(0, (screenW - mascotSize).coerceAtLeast(0))
            mp.y = mp.y.coerceIn(dp(16), (screenH - mascotSize - dp(16)).coerceAtLeast(dp(16)))
            mascotDock?.let { dock ->
                try {
                    windowManager.updateViewLayout(dock, mp)
                } catch (_: Exception) {
                }
            }
        }
        cardParams?.let { cp ->
            cp.width = (screenW - dp(32)).coerceAtMost(dp(if (isLandscape) 420 else 380))
            cp.y = dp(if (isLandscape) 72 else 120)
            cardDock?.let { card ->
                try {
                    windowManager.updateViewLayout(card, cp)
                } catch (_: Exception) {
                }
            }
        }
    }

    // -- TextToSpeech -------------------------------------------------------

    override fun onInit(status: Int) {
        ttsReady = status == TextToSpeech.SUCCESS
        if (!ttsReady) return
        val locale = when (selectedLanguage()) {
            "English" -> Locale("en", "IN")
            else -> Locale("hi", "IN")
        }
        tts?.setLanguage(locale)
        tts?.setOnUtteranceProgressListener(object : UtteranceProgressListener() {
            override fun onStart(utteranceId: String?) {}
            override fun onDone(utteranceId: String?) {
                if (utteranceId == "peter-overlay-reply" && followUpAfterTts) {
                    mainHandler.postDelayed({
                        if (isRunning && pendingConfirmDecision == null &&
                            PhoneAgentSettings.isContinuousFollowUpEnabled(this@PeterOverlayService)
                        ) {
                            startVoiceTurn(followUp = true)
                        }
                    }, 320L)
                } else if (utteranceId == "peter-overlay-confirm") {
                    mainHandler.postDelayed({
                        if (isRunning && pendingConfirmDecision != null) {
                            startVoiceTurn(followUp = true)
                        }
                    }, 250L)
                } else if (utteranceId == "peter-overlay-bye") {
                    mainHandler.postDelayed({ stopSelf() }, 250L)
                }
            }

            @Deprecated("Deprecated in Java")
            override fun onError(utteranceId: String?) {}
        })
    }

    private fun speak(text: String, utteranceId: String, autoFollowUp: Boolean) {
        followUpAfterTts = autoFollowUp
        val engine = tts
        if (!ttsReady || engine == null || text.isBlank()) {
            if (autoFollowUp && PhoneAgentSettings.isContinuousFollowUpEnabled(this)) {
                mainHandler.postDelayed({ startVoiceTurn(followUp = true) }, 450L)
            }
            return
        }
        engine.speak(text, TextToSpeech.QUEUE_FLUSH, null, utteranceId)
    }

    private fun speakStepStatus(status: String) {
        val clean = status.trim()
        if (clean.isEmpty() || clean == "स्क्रीन देख रहा हूँ…" || clean == "Samajh raha hoon…") {
            return
        }
        val now = System.currentTimeMillis()
        if (clean == lastStepSpokenText || (clean != "ठीक है" && now - lastStepSpokenAt < 3000L)) {
            return
        }
        val engine = tts
        if (!ttsReady || engine == null) return
        lastStepSpokenAt = now
        lastStepSpokenText = clean
        followUpAfterTts = false
        engine.speak(clean, TextToSpeech.QUEUE_FLUSH, null, "peter-overlay-step")
    }

    // -- Overlay Windows ----------------------------------------------------

    @SuppressLint("ClickableViewAccessibility")
    private fun attachOverlays(): Boolean {
        val uiCtx = ContextThemeWrapper(this, android.R.style.Theme_Material_Light)
        val density = resources.displayMetrics.density
        val (screenW, screenH) = screenSizePx()

        // 1. Full-screen edge glow (non-touchable, best-effort so OEM quirks never block mascot)
        try {
            val glow = EdgeGlowView(uiCtx).apply {
                setAgentState(AgentVisualState.LISTENING)
            }
            val glowParams = WindowManager.LayoutParams(
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE or
                    WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                    WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
                PixelFormat.TRANSLUCENT,
            ).apply {
                gravity = Gravity.TOP or Gravity.START
            }
            windowManager.addView(glow, glowParams)
            edgeGlowView = glow
        } catch (_: Exception) {
            edgeGlowView = null
        }

        // 2. Draggable mascot + status pill dock (top-right by default)
        val dock = LinearLayout(uiCtx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }

        val pill = LinearLayout(uiCtx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(13), dp(8), dp(11), dp(8))
            background = GradientDrawable().apply {
                setColor(0xF5FFFFFF.toInt())
                cornerRadius = dp(18).toFloat()
                setStroke(dp(1), 0x24000000)
            }
            elevation = dp(6).toFloat()
        }

        val textCol = LinearLayout(uiCtx).apply {
            orientation = LinearLayout.VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.WRAP_CONTENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            )
        }
        val badge = TextView(uiCtx).apply {
            textSize = 11f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(0xFF00838F.toInt())
            text = "Listening"
        }
        val statusTxt = TextView(uiCtx).apply {
            textSize = 13f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(0xFF1A202C.toInt())
            maxWidth = (screenW * 0.56f).toInt()
            maxLines = 2
            ellipsize = TextUtils.TruncateAt.END
            visibility = View.GONE
        }
        textCol.addView(badge)
        textCol.addView(statusTxt)

        val stopBtn = TextView(uiCtx).apply {
            text = "■"
            textSize = 13f
            setTextColor(0xFFD32F2F.toInt())
            setPadding(dp(10), dp(4), dp(4), dp(4))
            visibility = View.GONE
            setOnClickListener {
                pendingHandoffDecision?.invoke(false)
                pendingHandoffDecision = null
                agentRunner?.cancel()
                stopStt()
                tts?.stop()
                positionCardAtBottom(false)
                updateState(AgentVisualState.WAITING_FOLLOWUP, "Stopped", 0, 0)
                showCard(
                    title = PhoneAgentSettings.getPersonaName(this@PeterOverlayService),
                    body = "Kaam rok diya gaya hai.",
                    showActions = true,
                    showConfirm = false,
                    hint = "Say the next thing, or \"bas\"",
                )
            }
        }
        pill.addView(textCol)
        pill.addView(stopBtn)

        val mascotSize = dp(64)
        val mascot = PeterMascotView(uiCtx).apply {
            layoutParams = LinearLayout.LayoutParams(mascotSize, mascotSize).apply {
                marginStart = dp(8)
            }
        }
        dock.addView(pill)
        dock.addView(mascot)

        val mParams = WindowManager.LayoutParams(
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.END
            x = dp(12)
            y = dp(44)
        }
        try {
            windowManager.addView(dock, mParams)
        } catch (e: Exception) {
            Toast.makeText(
                this,
                "Overlay window permission blocked (${e.javaClass.simpleName}): " +
                    "Settings -> Apps -> Peter -> Display over other apps / Pop-up windows allow karein.",
                Toast.LENGTH_LONG,
            ).show()
            detachOverlays()
            return false
        }

        mascotDock = dock
        mascotView = mascot
        pillContainer = pill
        pillBadge = badge
        pillText = statusTxt
        pillStopButton = stopBtn
        mascotParams = mParams

        // Drag + tap + long-press on mascot
        var downRawX = 0f
        var downRawY = 0f
        var startX = 0
        var startY = 0
        var moved = false
        var downTime = 0L
        mascot.setOnTouchListener { _, event ->
            when (event.action) {
                MotionEvent.ACTION_DOWN -> {
                    downRawX = event.rawX
                    downRawY = event.rawY
                    startX = mParams.x
                    startY = mParams.y
                    moved = false
                    downTime = System.currentTimeMillis()
                    true
                }
                MotionEvent.ACTION_MOVE -> {
                    val dx = event.rawX - downRawX
                    val dy = event.rawY - downRawY
                    if (abs(dx) > 8f * density || abs(dy) > 8f * density) {
                        moved = true
                        // Gravity is TOP | END so dragging left increases x
                        mParams.x = (startX - dx.toInt()).coerceIn(0, screenW - mascotSize)
                        mParams.y = (startY + dy.toInt()).coerceIn(dp(24), screenH - mascotSize - dp(24))
                        try {
                            windowManager.updateViewLayout(dock, mParams)
                        } catch (_: Exception) {
                        }
                    }
                    true
                }
                MotionEvent.ACTION_UP -> {
                    if (!moved) {
                        if (System.currentTimeMillis() - downTime > 550L) {
                            openMainChat()
                        } else {
                            onMascotTapped()
                        }
                    }
                    true
                }
                else -> false
            }
        }

        // 3. Floating transcription / response card
        val card = LinearLayout(uiCtx).apply {
            orientation = LinearLayout.VERTICAL
            setPadding(dp(16), dp(14), dp(16), dp(12))
            background = GradientDrawable().apply {
                setColor(0xF7FFFFFF.toInt())
                cornerRadius = dp(20).toFloat()
                setStroke(dp(1), 0x26000000)
            }
            elevation = dp(10).toFloat()
        }

        val headerRow = LinearLayout(uiCtx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val hdrTitle = TextView(uiCtx).apply {
            text = "✦ ${PhoneAgentSettings.getPersonaName(this@PeterOverlayService)}"
            textSize = 13f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(0xFF0D47A1.toInt())
            layoutParams = LinearLayout.LayoutParams(0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f)
        }
        val closeBtn = TextView(uiCtx).apply {
            text = "✕"
            textSize = 15f
            setTextColor(0xFF5F6368.toInt())
            setPadding(dp(10), dp(2), dp(4), dp(2))
            setOnClickListener { stopSelf() }
        }
        headerRow.addView(hdrTitle)
        headerRow.addView(closeBtn)

        val bodyTxt = TextView(uiCtx).apply {
            textSize = 15f
            setTextColor(0xFF1F2430.toInt())
            setLineSpacing(dp(2).toFloat(), 1.08f)
            setPadding(0, dp(6), 0, dp(6))
        }
        val bodyScroll = object : ScrollView(uiCtx) {
            override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
                val maxH = MeasureSpec.makeMeasureSpec(dp(135), MeasureSpec.AT_MOST)
                super.onMeasure(widthMeasureSpec, maxH)
            }
        }.apply {
            layoutParams = LinearLayout.LayoutParams(
                0,
                LinearLayout.LayoutParams.WRAP_CONTENT,
                1f,
            )
            isVerticalScrollBarEnabled = true
            addView(bodyTxt)
        }
        val micWave = MiniMicWaveView(uiCtx).apply {
            layoutParams = LinearLayout.LayoutParams(dp(26), dp(24)).apply {
                marginStart = dp(10)
            }
            visibility = View.GONE
        }
        val bodyRow = LinearLayout(uiCtx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            )
            addView(bodyScroll)
            addView(micWave)
        }

        val stepsToggle = TextView(uiCtx).apply {
            textSize = 12f
            setTextColor(0xFF00796B.toInt())
            setTypeface(typeface, Typeface.BOLD)
            setPadding(0, dp(2), 0, dp(4))
            visibility = View.GONE
            setOnClickListener {
                stepsExpanded = !stepsExpanded
                refreshStepsListView()
            }
        }
        val stepsList = TextView(uiCtx).apply {
            textSize = 11.5f
            setTextColor(0xFF455A64.toInt())
            setPadding(dp(8), dp(4), dp(8), dp(6))
            background = GradientDrawable().apply {
                setColor(0xFFF3F6FA.toInt())
                cornerRadius = dp(10).toFloat()
            }
            visibility = View.GONE
        }
        val stepsScroll = ScrollView(uiCtx).apply {
            layoutParams = LinearLayout.LayoutParams(
                LinearLayout.LayoutParams.MATCH_PARENT,
                LinearLayout.LayoutParams.WRAP_CONTENT,
            )
            addView(stepsList)
        }

        val actionsRow = LinearLayout(uiCtx).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(0, dp(4), 0, dp(2))
        }
        val openChatBtn = Button(uiCtx).apply {
            text = "Open chat"
            isAllCaps = false
            textSize = 13f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = GradientDrawable().apply {
                setColor(0xFFEC5A47.toInt())
                cornerRadius = dp(16).toFloat()
            }
            setPadding(dp(14), dp(6), dp(14), dp(6))
            layoutParams = LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f,
            ).apply { marginEnd = dp(8) }
            setOnClickListener { openMainChat() }
        }
        val speakBtn = Button(uiCtx).apply {
            text = "🎙 Bolna hai"
            isAllCaps = false
            textSize = 13f
            setTypeface(typeface, Typeface.BOLD)
            setTextColor(Color.WHITE)
            background = GradientDrawable().apply {
                setColor(0xFF00897B.toInt())
                cornerRadius = dp(16).toFloat()
            }
            setPadding(dp(14), dp(6), dp(14), dp(6))
            layoutParams = LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f,
            )
            setOnClickListener {
                tts?.stop()
                startVoiceTurn(followUp = true)
            }
        }
        actionsRow.addView(openChatBtn)
        actionsRow.addView(speakBtn)

        val confirmRow = LinearLayout(uiCtx).apply {
            orientation = LinearLayout.HORIZONTAL
            visibility = View.GONE
            setPadding(0, dp(6), 0, dp(2))
        }
        val yesBtn = Button(uiCtx).apply {
            text = "✓ Haan, kar do"
            isAllCaps = false
            setTextColor(Color.WHITE)
            background = GradientDrawable().apply {
                setColor(0xFF2E7D32.toInt())
                cornerRadius = dp(14).toFloat()
            }
            layoutParams = LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f,
            ).apply { marginEnd = dp(8) }
            setOnClickListener {
                if (pendingHandoffDecision != null) {
                    resolveUserHandoff(true)
                } else {
                    resolveConfirmation(true)
                }
            }
        }
        val noBtn = Button(uiCtx).apply {
            text = "✕ Nahi"
            isAllCaps = false
            setTextColor(Color.WHITE)
            background = GradientDrawable().apply {
                setColor(0xFFC62828.toInt())
                cornerRadius = dp(14).toFloat()
            }
            layoutParams = LinearLayout.LayoutParams(
                0, LinearLayout.LayoutParams.WRAP_CONTENT, 1f,
            )
            setOnClickListener {
                if (pendingHandoffDecision != null) {
                    resolveUserHandoff(false)
                } else {
                    resolveConfirmation(false)
                }
            }
        }
        confirmRow.addView(yesBtn)
        confirmRow.addView(noBtn)

        val footerHint = TextView(uiCtx).apply {
            text = "🎙 Say the next thing, or \"bas\""
            textSize = 11.5f
            setTextColor(0xFF607D8B.toInt())
            gravity = Gravity.CENTER_HORIZONTAL
            setPadding(0, dp(6), 0, 0)
        }

        card.addView(headerRow)
        card.addView(bodyRow)
        card.addView(stepsToggle)
        card.addView(stepsScroll)
        card.addView(actionsRow)
        card.addView(confirmRow)
        card.addView(footerHint)

        val cParams = WindowManager.LayoutParams(
            (screenW - dp(32)).coerceAtMost(dp(380)),
            WindowManager.LayoutParams.WRAP_CONTENT,
            WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
            WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE or
                WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN,
            PixelFormat.TRANSLUCENT,
        ).apply {
            gravity = Gravity.TOP or Gravity.CENTER_HORIZONTAL
            y = dp(120)
        }
        try {
            windowManager.addView(card, cParams)
        } catch (e: Exception) {
            Toast.makeText(
                this,
                "Overlay card error: ${e.javaClass.simpleName}: ${e.message}",
                Toast.LENGTH_LONG,
            ).show()
            detachOverlays()
            return false
        }

        cardDock = card
        cardHeaderTitle = hdrTitle
        cardBodyScroll = bodyScroll
        cardBodyText = bodyTxt
        cardMicWave = micWave
        cardStepsToggle = stepsToggle
        cardStepsList = stepsList
        cardActionsRow = actionsRow
        cardOpenChatButton = openChatBtn
        cardSpeakButton = speakBtn
        cardConfirmRow = confirmRow
        cardConfirmYes = yesBtn
        cardConfirmNo = noBtn
        cardFooterHint = footerHint
        cardParams = cParams
        return true
    }

    private fun detachOverlays() {
        cardMicWave?.setActive(false)
        cardMicWave = null
        listOf(cardDock, mascotDock, edgeGlowView).forEach { view ->
            if (view != null) {
                try {
                    windowManager.removeViewImmediate(view)
                } catch (_: Exception) {
                }
            }
        }
        cardDock = null
        mascotDock = null
        edgeGlowView = null
    }

    private fun updateState(
        newState: AgentVisualState,
        pillStatus: String?,
        step: Int,
        maxSteps: Int,
        packageName: String? = null,
    ) {
        visualState = newState
        mainHandler.removeCallbacks(idleDismissRunnable)
        edgeGlowView?.setAgentState(newState)
        mascotView?.setAgentState(newState)
        mascotView?.setActivityBadge(
            ConversationSignals.inferActivityBadge(newState, pillStatus, packageName),
        )

        val cleanSpeechBubble = (newState == AgentVisualState.THINKING ||
            newState == AgentVisualState.ACTING) && !pillStatus.isNullOrBlank()
        pillBadge?.visibility = if (cleanSpeechBubble) View.GONE else View.VISIBLE
        pillBadge?.text = when (newState) {
            AgentVisualState.LISTENING -> "● Listening"
            AgentVisualState.THINKING -> if (step > 0) "Step $step/$maxSteps" else "Thinking…"
            AgentVisualState.ACTING -> if (step > 0) "Step $step/$maxSteps" else "Acting…"
            AgentVisualState.SPEAKING -> "Speaking"
            AgentVisualState.WAITING_FOLLOWUP -> PhoneAgentSettings.getPersonaName(this)
            AgentVisualState.WAITING_USER -> "Your turn"
            AgentVisualState.CONFIRM_NEEDED -> "Confirm?"
            AgentVisualState.ERROR -> "Alert"
            AgentVisualState.IDLE -> PhoneAgentSettings.getPersonaName(this)
        }
        pillBadge?.setTextColor(
            when (newState) {
                AgentVisualState.LISTENING -> 0xFF00838F.toInt()
                AgentVisualState.THINKING -> 0xFFE65100.toInt()
                AgentVisualState.ACTING -> 0xFF2E7D32.toInt()
                AgentVisualState.WAITING_USER -> 0xFFE65100.toInt()
                AgentVisualState.CONFIRM_NEEDED -> 0xFFEF6C00.toInt()
                AgentVisualState.ERROR -> 0xFFC62828.toInt()
                else -> 0xFF1A237E.toInt()
            },
        )
        if (!pillStatus.isNullOrBlank()) {
            pillText?.text = pillStatus
            pillText?.visibility = View.VISIBLE
        } else {
            pillText?.visibility = View.GONE
        }

        val showMicWave = newState == AgentVisualState.LISTENING
        cardMicWave?.visibility = if (showMicWave) View.VISIBLE else View.GONE
        cardMicWave?.setActive(showMicWave)

        val showStop = newState == AgentVisualState.THINKING || newState == AgentVisualState.ACTING
        pillStopButton?.visibility = if (showStop) View.VISIBLE else View.GONE

        // Collapse big card during active UI automation so Chrome/player is unobstructed
        if (newState == AgentVisualState.THINKING || newState == AgentVisualState.ACTING) {
            cardDock?.visibility = View.GONE
        }
        if (newState == AgentVisualState.WAITING_FOLLOWUP) {
            mainHandler.postDelayed(idleDismissRunnable, 45_000L)
        }
    }

    private fun showCard(
        title: String,
        body: String,
        showActions: Boolean,
        showConfirm: Boolean,
        hint: String?,
    ) {
        cardDock?.visibility = View.VISIBLE
        cardHeaderTitle?.text = "✦ $title"
        cardBodyText?.text = body
        cardActionsRow?.visibility = if (showActions) View.VISIBLE else View.GONE
        cardConfirmRow?.visibility = if (showConfirm) View.VISIBLE else View.GONE
        if (!hint.isNullOrBlank()) {
            cardFooterHint?.text = hint
            cardFooterHint?.visibility = View.VISIBLE
        } else {
            cardFooterHint?.visibility = View.GONE
        }
        refreshStepsListView()
    }

    private fun refreshStepsListView() {
        if (latestSteps.isEmpty()) {
            cardStepsToggle?.visibility = View.GONE
            cardStepsList?.visibility = View.GONE
            return
        }
        cardStepsToggle?.visibility = View.VISIBLE
        cardStepsToggle?.text = if (stepsExpanded) {
            "▾ Steps (${latestSteps.size}) — hide"
        } else {
            "▸ Steps (${latestSteps.size}) — show"
        }
        if (stepsExpanded) {
            cardStepsList?.text = latestSteps.joinToString("\n") { s ->
                val mark = if (s.ok) "✓" else "!"
                "$mark ${s.step}. ${s.statusText}"
            }
            cardStepsList?.visibility = View.VISIBLE
        } else {
            cardStepsList?.visibility = View.GONE
        }
    }

    private fun onMascotTapped() {
        if (visualState == AgentVisualState.THINKING || visualState == AgentVisualState.ACTING) {
            agentRunner?.cancel()
            updateState(AgentVisualState.WAITING_FOLLOWUP, "Paused", 0, 0)
            showCard(
                PhoneAgentSettings.getPersonaName(this),
                "Action pause kar diya gaya hai. Aage kya karna hai?",
                showActions = true,
                showConfirm = false,
                hint = "Say the next thing, or \"bye\"",
            )
            return
        }
        tts?.stop()
        if (isListeningStt) {
            stopStt()
            updateState(AgentVisualState.WAITING_FOLLOWUP, "Tap to speak", 0, 0)
        } else {
            startVoiceTurn(followUp = true)
        }
    }

    private fun openMainChat() {
        val intent = Intent(this, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_SINGLE_TOP
        }
        startActivity(intent)
        stopSelf()
    }

    // -- Voice Recognition (Main Thread) ------------------------------------

    private fun startVoiceTurn(followUp: Boolean) {
        if (checkSelfPermission(Manifest.permission.RECORD_AUDIO)
            != PackageManager.PERMISSION_GRANTED
        ) {
            updateState(AgentVisualState.ERROR, "Mic permission missing", 0, 0)
            showCard(
                PhoneAgentSettings.getPersonaName(this),
                "Mic permission chahiye — Peter app me microphone permission allow karo.",
                showActions = true,
                showConfirm = false,
                hint = null,
            )
            return
        }
        if (!SpeechRecognizer.isRecognitionAvailable(this)) {
            updateState(AgentVisualState.ERROR, "STT unavailable", 0, 0)
            showCard(
                PhoneAgentSettings.getPersonaName(this),
                "Is phone par Speech Recognition available nahi hai.",
                showActions = true,
                showConfirm = false,
                hint = null,
            )
            return
        }

        stopStt()
        try {
            recognizer?.destroy()
        } catch (_: Exception) {
        }

        if (pendingConfirmDecision == null && pendingHandoffDecision == null) {
            latestSteps = emptyList()
            stepsExpanded = false
            updateState(AgentVisualState.LISTENING, "Boliye…", 0, 0)
            showCard(
                title = PhoneAgentSettings.getPersonaName(this),
                body = if (followUp) "Sun raha hoon… agla command boliye." else "Sun raha hoon… boliye.",
                showActions = false,
                showConfirm = false,
                hint = "Listening…",
            )
        } else if (pendingHandoffDecision != null) {
            updateState(AgentVisualState.WAITING_USER, "'हो गया' बोलें…", 0, 0)
        } else {
            updateState(AgentVisualState.CONFIRM_NEEDED, "Haan ya Nahi boliye…", 0, 0)
        }

        val sttLocale = if (selectedLanguage() == "English") "en-IN" else "hi-IN"
        try {
            recognizer = SpeechRecognizer.createSpeechRecognizer(this).apply {
                setRecognitionListener(object : RecognitionListener {
                    override fun onReadyForSpeech(params: Bundle?) {}
                    override fun onBeginningOfSpeech() {}
                    override fun onBufferReceived(buffer: ByteArray?) {}
                    override fun onEndOfSpeech() {}
                    override fun onEvent(eventType: Int, params: Bundle?) {}

                    override fun onRmsChanged(rmsdB: Float) {
                        edgeGlowView?.pushAudioRms(rmsdB)
                        mascotView?.pushAudioRms(rmsdB)
                        cardMicWave?.pushAudioRms(rmsdB)
                    }

                    override fun onPartialResults(partialResults: Bundle?) {
                        val partial = partialResults
                            ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                            ?.firstOrNull().orEmpty()
                        if (partial.isNotBlank() &&
                            pendingConfirmDecision == null &&
                            pendingHandoffDecision == null
                        ) {
                            cardBodyText?.text = partial
                            cardBodyScroll?.post { cardBodyScroll?.fullScroll(View.FOCUS_DOWN) }
                        }
                    }

                    override fun onResults(results: Bundle?) {
                        isListeningStt = false
                        val spoken = results
                            ?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                            ?.firstOrNull().orEmpty().trim()
                        if (spoken.isEmpty()) {
                            handleEmptyStt(followUp)
                            return
                        }
                        handleSpokenCommand(spoken)
                    }

                    override fun onError(error: Int) {
                        isListeningStt = false
                        handleSttError(error, followUp)
                    }
                })
            }

            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, sttLocale)
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
                // Tolerate brief mid-sentence pauses during multi-step Hinglish commands.
                putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_COMPLETE_SILENCE_LENGTH_MILLIS, 2800L)
                putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_POSSIBLY_COMPLETE_SILENCE_LENGTH_MILLIS, 2200L)
                putExtra(RecognizerIntent.EXTRA_SPEECH_INPUT_MINIMUM_LENGTH_MILLIS, 4000L)
            }
            isListeningStt = true
            playChime(ToneGenerator.TONE_PROP_BEEP, 70)
            recognizer?.startListening(intent)
        } catch (e: Exception) {
            isListeningStt = false
            updateState(AgentVisualState.WAITING_FOLLOWUP, "Tap to speak", 0, 0)
            showCard(
                PhoneAgentSettings.getPersonaName(this),
                "Voice mic start error (${e.javaClass.simpleName}) — Google Speech Recognition check karein, ya tap karke retry karein.",
                showActions = true,
                showConfirm = false,
                hint = "Tap 🎙 Bolna hai to retry",
            )
        }
    }

    private fun stopStt() {
        if (!isListeningStt) return
        isListeningStt = false
        try {
            recognizer?.stopListening()
        } catch (_: Exception) {
        }
    }

    private fun handleEmptyStt(followUp: Boolean) {
        if (pendingHandoffDecision != null) {
            updateState(AgentVisualState.WAITING_USER, "Continue दबाएं", 0, 0)
            return
        }
        if (pendingConfirmDecision != null) {
            updateState(AgentVisualState.CONFIRM_NEEDED, "Confirm buttons tap karein", 0, 0)
            return
        }
        updateState(AgentVisualState.WAITING_FOLLOWUP, "Tap to speak", 0, 0)
        if (!followUp) {
            showCard(
                PhoneAgentSettings.getPersonaName(this),
                "Kuch sunaai nahi diya — mic par tap karke dobara boliye.",
                showActions = true,
                showConfirm = false,
                hint = "Say the next thing, or \"bas\"",
            )
        }
    }

    private fun handleSttError(error: Int, followUp: Boolean) {
        if (pendingHandoffDecision != null) {
            updateState(AgentVisualState.WAITING_USER, "Continue दबाएं", 0, 0)
            return
        }
        if (pendingConfirmDecision != null) {
            updateState(AgentVisualState.CONFIRM_NEEDED, "Tap Confirm or Cancel", 0, 0)
            return
        }
        if (followUp && (error == SpeechRecognizer.ERROR_NO_MATCH ||
                error == SpeechRecognizer.ERROR_SPEECH_TIMEOUT)
        ) {
            updateState(AgentVisualState.WAITING_FOLLOWUP, "Ready", 0, 0)
            return
        }
        val msg = when (error) {
            SpeechRecognizer.ERROR_NO_MATCH,
            SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> "Samajh nahi aaya — dobara boliye."
            SpeechRecognizer.ERROR_NETWORK,
            SpeechRecognizer.ERROR_SERVER -> "Voice recognition ke liye internet chahiye."
            else -> "Mic error ($error) — tap karke dobara try karein."
        }
        updateState(AgentVisualState.WAITING_FOLLOWUP, "Tap to retry", 0, 0)
        showCard(
            PhoneAgentSettings.getPersonaName(this),
            msg,
            showActions = true,
            showConfirm = false,
            hint = "Say the next thing, or \"bas\"",
        )
    }

    // -- Routing & Agent Execution ------------------------------------------

    private fun handleSpokenCommand(spoken: String) {
        // Resolve pending user handoff (CAPTCHA / OTP) first if active
        if (pendingHandoffDecision != null) {
            when {
                ConversationSignals.isResumeSignal(spoken) -> resolveUserHandoff(true)
                ConversationSignals.isNegative(spoken) ||
                    ConversationSignals.shouldStopConversation(spoken) -> resolveUserHandoff(false)
                else -> speak("पूरा होने पर 'हो गया' बोलें या Continue दबाएं।", "peter-overlay-handoff", false)
            }
            return
        }

        // Resolve pending confirmation if awaiting user approval
        if (pendingConfirmDecision != null) {
            when {
                ConversationSignals.isAffirmative(spoken) -> resolveConfirmation(true)
                ConversationSignals.isNegative(spoken) -> resolveConfirmation(false)
                else -> speak("Kripya Haan ya Nahi boliye.", "peter-overlay-confirm", false)
            }
            return
        }

        if (ConversationSignals.shouldStopConversation(spoken)) {
            updateState(AgentVisualState.SPEAKING, "Bye!", 0, 0)
            showCard(
                PhoneAgentSettings.getPersonaName(this),
                "Theek hai, milte hain! Bye.",
                showActions = false,
                showConfirm = false,
                hint = null,
            )
            speak("Theek hai, bye!", "peter-overlay-bye", false)
            return
        }

        val cleaned = PhoneAgentProtocol.stripWakeWordPrefix(
            spoken,
            PhoneAgentSettings.getPersonaName(this),
        )
        conversationHistory.add("User: $cleaned")
        while (conversationHistory.size > 10) conversationHistory.removeAt(0)
        PhoneAgentSettings.appendOverlayTurn(this, true, cleaned)

        // Screen/App/Browser automation vs Local Peter skill
        if (ConversationSignals.isScreenOrAppTask(cleaned)) {
            runAutonomousPhoneAgent(cleaned)
            return
        }

        runBackendOrGeminiChat(cleaned)
    }

    private fun runAutonomousPhoneAgent(goal: String) {
        agentRunner?.cancel()
        latestSteps = emptyList()
        stepsExpanded = false
        lastStepSpokenAt = 0L
        lastStepSpokenText = ""
        playChime(ToneGenerator.TONE_PROP_ACK, 85)
        updateState(AgentVisualState.THINKING, "Samajh raha hoon…", 0, PhoneAgentRunner.MAX_STEPS)

        val prefs = getSharedPreferences(PREFS_MAIN, MODE_PRIVATE)
        val serverUrl = prefs.getString(KEY_SERVER, DEFAULT_SERVER) ?: DEFAULT_SERVER
        val token = prefs.getString(KEY_TOKEN, "")?.takeIf { it.isNotBlank() }

        val runner = PhoneAgentRunner(
            context = applicationContext,
            serverUrl = serverUrl,
            dashboardToken = token,
            callbacks = object : PhoneAgentRunner.Callbacks {
                override fun onStateChanged(
                    state: AgentVisualState,
                    statusPill: String,
                    step: Int,
                    maxSteps: Int,
                    packageName: String?,
                ) {
                    mainHandler.post {
                        updateState(state, statusPill, step, maxSteps, packageName)
                        if (state == AgentVisualState.ACTING ||
                            (state == AgentVisualState.THINKING &&
                                (statusPill.contains("load") || statusPill.contains("इंतज़ार") ||
                                    statusPill.contains("लगा हूँ")))
                        ) {
                            speakStepStatus(statusPill)
                        }
                    }
                }

                override fun onOverlayCaptureVisibility(hidden: Boolean) {
                    mainHandler.post {
                        val vis = if (hidden) View.INVISIBLE else View.VISIBLE
                        mascotDock?.visibility = vis
                        edgeGlowView?.visibility = vis
                        if (hidden) cardDock?.visibility = View.GONE
                    }
                }

                override fun onOverlayBoundsNorm(): IntArray? {
                    val dock = mascotDock ?: return null
                    val loc = IntArray(2)
                    dock.getLocationOnScreen(loc)
                    val (sw, sh) = screenSizePx()
                    if (sw <= 0 || sh <= 0) return null
                    val left = ((loc[0] * 1000) / sw).coerceIn(0, 1000)
                    val top = ((loc[1] * 1000) / sh).coerceIn(0, 1000)
                    val right = (((loc[0] + dock.width) * 1000) / sw).coerceIn(0, 1000)
                    val bottom = (((loc[1] + dock.height) * 1000) / sh).coerceIn(0, 1000)
                    return intArrayOf(left, top, right, bottom)
                }

                override fun onNeedConfirmation(promptHi: String, decision: (Boolean) -> Unit) {
                    mainHandler.post {
                        pendingHandoffDecision = null
                        pendingConfirmDecision = decision
                        cardConfirmYes?.text = "✓ Haan, kar do"
                        cardConfirmNo?.text = "✕ Nahi"
                        positionCardAtBottom(false)
                        updateState(AgentVisualState.CONFIRM_NEEDED, "Confirm?", 0, 0)
                        showCard(
                            title = "${PhoneAgentSettings.getPersonaName(this@PeterOverlayService)} · Confirm",
                            body = promptHi,
                            showActions = false,
                            showConfirm = true,
                            hint = "Boliye 'Haan' ya 'Nahi', ya button tap karein",
                        )
                        speak(promptHi, "peter-overlay-confirm", false)
                    }
                }

                override fun onNeedUserHandoff(promptHi: String, onResolved: (Boolean) -> Unit) {
                    mainHandler.post {
                        pendingConfirmDecision = null
                        pendingHandoffDecision = onResolved
                        playChime(ToneGenerator.TONE_PROP_PROMPT, 120)
                        cardConfirmYes?.text = "✓ हो गया, आगे बढ़ो"
                        cardConfirmNo?.text = "✕ रोक दो"
                        updateState(AgentVisualState.WAITING_USER, "आपकी बारी", 0, 0)
                        positionCardAtBottom(true)
                        showCard(
                            title = "${PhoneAgentSettings.getPersonaName(this@PeterOverlayService)} · आपकी बारी",
                            body = promptHi,
                            showActions = false,
                            showConfirm = true,
                            hint = "खुद पूरा करें, फिर Continue दबाएं (या माइक टैप कर 'हो गया' बोलें)",
                        )
                        speak(promptHi, "peter-overlay-handoff", false)
                    }
                }

                override fun onArtifactRecorded(artifactLabel: String) {
                    mainHandler.post {
                        if (artifactLabel !in sessionArtifacts) {
                            sessionArtifacts.add(artifactLabel)
                            while (sessionArtifacts.size > 10) sessionArtifacts.removeAt(0)
                        }
                    }
                }

                override fun onFinished(
                    replyHi: String,
                    steps: List<AgentStepEntry>,
                    success: Boolean,
                ) {
                    mainHandler.post {
                        pendingConfirmDecision = null
                        pendingHandoffDecision = null
                        positionCardAtBottom(false)
                        latestSteps = steps
                        conversationHistory.add("Assistant: $replyHi")
                        PhoneAgentSettings.appendOverlayTurn(this@PeterOverlayService, false, replyHi)
                        if (success) {
                            playChime(ToneGenerator.TONE_PROP_BEEP2, 110)
                        }
                        val displayReply = if (success && !replyHi.trimStart().startsWith("✓")) {
                            "✓ $replyHi"
                        } else {
                            replyHi
                        }
                        updateState(
                            if (success) AgentVisualState.SPEAKING else AgentVisualState.WAITING_FOLLOWUP,
                            if (success) "हो गया" else "Finished",
                            0,
                            0,
                        )
                        showCard(
                            title = if (success) {
                                "${PhoneAgentSettings.getPersonaName(this@PeterOverlayService)} · हो गया"
                            } else {
                                PhoneAgentSettings.getPersonaName(this@PeterOverlayService)
                            },
                            body = displayReply,
                            showActions = true,
                            showConfirm = false,
                            hint = "🎙 Say the next thing, or \"bas\"",
                        )
                        speak(replyHi, "peter-overlay-reply", true)
                    }
                }
            },
        )
        agentRunner = runner
        agentThread = Thread(
            { runner.run(goal, conversationHistory.toList(), sessionArtifacts.toList()) },
            "peter-phone-agent",
        ).apply { start() }
    }

    private fun runBackendOrGeminiChat(spoken: String) {
        updateState(AgentVisualState.THINKING, "Soch raha hoon…", 0, 0)
        val prefs = getSharedPreferences(PREFS_MAIN, MODE_PRIVATE)
        val serverUrl = prefs.getString(KEY_SERVER, DEFAULT_SERVER) ?: DEFAULT_SERVER
        val token = prefs.getString(KEY_TOKEN, "")?.takeIf { it.isNotBlank() }
        val geminiKey = PhoneAgentSettings.getGeminiApiKey(this)
        val model = PhoneAgentSettings.getGeminiModel(this)
        val persona = PhoneAgentSettings.getPersonaName(this)

        Thread {
            var reply: String? = null
            if (!token.isNullOrBlank()) {
                val client = PeterClient(serverUrl, token)
                val backendReply = client.sendCommand(spoken)
                if (!backendReply.isNullOrBlank()) {
                    reply = backendReply
                }
            }
            if (reply == null && geminiKey.isNotEmpty()) {
                val prompt = "You are $persona, a helpful Indian voice assistant. " +
                    "Reply concisely in natural Hinglish/Hindi (1-2 sentences) to: \"$spoken\""
                val reqJson = PhoneAgentProtocol.buildGeminiChatRequestJson(prompt)
                val res = GeminiVisionClient.generatePlan(geminiKey, model, reqJson)
                if (res.ok) {
                    reply = extractPlainGeminiText(res.body)
                }
            }
            val finalReply = reply?.takeIf { it.isNotBlank() }
                ?: "Peter backend (--dashboard) ya Gemini API key Settings me set karein taaki main iska jawab de sakoon."

            mainHandler.post {
                conversationHistory.add("Assistant: $finalReply")
                PhoneAgentSettings.appendOverlayTurn(this, false, finalReply)
                updateState(AgentVisualState.SPEAKING, "Done", 0, 0)
                showCard(
                    title = persona,
                    body = finalReply,
                    showActions = true,
                    showConfirm = false,
                    hint = "Say the next thing, or \"bas\"",
                )
                speak(finalReply, "peter-overlay-reply", true)
            }
        }.start()
    }

    private fun extractPlainGeminiText(rawBody: String): String? {
        return try {
            val top = JSONObject(rawBody)
            top.optJSONArray("candidates")
                ?.optJSONObject(0)
                ?.optJSONObject("content")
                ?.optJSONArray("parts")
                ?.optJSONObject(0)
                ?.optString("text", "")
                ?.trim()
                ?.ifEmpty { null }
        } catch (_: Exception) {
            null
        }
    }

    private fun resolveConfirmation(approved: Boolean) {
        val cb = pendingConfirmDecision ?: return
        pendingConfirmDecision = null
        stopStt()
        updateState(
            AgentVisualState.ACTING,
            if (approved) "Theek hai, kar raha hoon…" else "Cancel kar raha hoon…",
            0,
            0,
        )
        cb.invoke(approved)
    }

    private fun resolveUserHandoff(resumed: Boolean) {
        val cb = pendingHandoffDecision ?: return
        pendingHandoffDecision = null
        stopStt()
        positionCardAtBottom(false)
        cardDock?.visibility = View.GONE
        updateState(
            AgentVisualState.ACTING,
            if (resumed) "हम्म, देख रहा हूँ…" else "रोक रहा हूँ…",
            0,
            0,
        )
        cb.invoke(resumed)
    }

    private fun positionCardAtBottom(atBottom: Boolean) {
        val cp = cardParams ?: return
        val card = cardDock ?: return
        cp.gravity = (if (atBottom) Gravity.BOTTOM else Gravity.TOP) or Gravity.CENTER_HORIZONTAL
        cp.y = dp(if (atBottom) 24 else 120)
        try {
            windowManager.updateViewLayout(card, cp)
        } catch (_: Exception) {
        }
    }

    private fun selectedLanguage(): String =
        getSharedPreferences(PREFS_MAIN, MODE_PRIVATE)
            .getString(KEY_LANG, "Hindi") ?: "Hindi"

    @Suppress("DEPRECATION")
    private fun screenSizePx(): Pair<Int, Int> {
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val b = windowManager.currentWindowMetrics.bounds
            b.width() to b.height()
        } else {
            val m = DisplayMetrics()
            windowManager.defaultDisplay.getRealMetrics(m)
            m.widthPixels to m.heightPixels
        }
    }

    private fun playChime(toneType: Int, durationMs: Int) {
        try {
            if (toneGenerator == null) {
                toneGenerator = ToneGenerator(AudioManager.STREAM_NOTIFICATION, 55)
            }
            toneGenerator?.startTone(toneType, durationMs)
        } catch (_: Exception) {
            // Audio chimes are purely cosmetic and must never break overlay execution.
        }
    }

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()

    /**
     * Compact 4-bar audio-reactive coral equalizer shown inside the live
     * transcription card while Peter is listening.
     */
    private class MiniMicWaveView(context: Context) : View(context) {
        private val barPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
            style = Paint.Style.FILL
            color = 0xFFE53935.toInt()
        }
        private val barRect = RectF()
        private var level = 0.25f
        private var phase = 0f
        private var active = false

        fun setActive(isActive: Boolean) {
            active = isActive
            if (isActive) postInvalidateOnAnimation()
        }

        fun pushAudioRms(rmsdB: Float) {
            val normalized = ((rmsdB + 2f) / 12f).coerceIn(0.15f, 1f)
            level = level * 0.55f + normalized * 0.45f
            if (active) invalidate()
        }

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val w = width.toFloat()
            val h = height.toFloat()
            if (w <= 0f || h <= 0f) return
            val barCount = 4
            val gap = w * 0.11f
            val barW = (w - gap * (barCount - 1)) / barCount
            val radius = barW * 0.5f
            for (i in 0 until barCount) {
                val wave = 0.5f + 0.5f * kotlin.math.sin((phase + i * 1.15f).toDouble()).toFloat()
                val frac = (0.22f + level * (0.38f + 0.40f * wave)).coerceIn(0.18f, 0.96f)
                val barH = h * frac
                val left = i * (barW + gap)
                val top = (h - barH) * 0.5f
                barRect.set(left, top, left + barW, top + barH)
                canvas.drawRoundRect(barRect, radius, radius, barPaint)
            }
            if (active) {
                phase = (phase + 0.28f) % 62.8318f
                level = (level * 0.92f).coerceAtLeast(0.22f)
                postInvalidateOnAnimation()
            }
        }
    }
}
