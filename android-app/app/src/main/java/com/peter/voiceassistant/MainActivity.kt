package com.peter.voiceassistant

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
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
 * Framework classes only (no AndroidX): the app builds with just
 * the Android SDK + the Kotlin compiler, no library downloads.
 */
class MainActivity : Activity(), TextToSpeech.OnInitListener {

    companion object {
        private const val PREFS = "peter_prefs"
        private const val KEY_SERVER = "server_url"
        private const val KEY_TOKEN = "dashboard_token"
        private const val KEY_LANG = "language"
        private const val DEFAULT_SERVER = "http://127.0.0.1:8765"
        private const val REQ_MIC = 1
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

        tts = TextToSpeech(this, this)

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

    override fun onResume() {
        super.onResume()
        handler.post(statusChecker)
    }

    override fun onPause() {
        super.onPause()
        handler.removeCallbacks(statusChecker)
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
        if (!connected) {
            val msg = "Peter se connection nahi hai — pehle Peter ko " +
                "--dashboard ke saath chalao."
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
        if (requestCode == REQ_MIC &&
            grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED
        ) {
            startListening()
        } else if (requestCode == REQ_MIC) {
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
