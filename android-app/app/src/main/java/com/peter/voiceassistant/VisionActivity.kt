package com.peter.voiceassistant

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import android.provider.MediaStore
import android.speech.tts.TextToSpeech
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import java.util.Locale

/**
 * Photo OCR screen (v3.7.0, B7; study §2.5).
 *
 * Camera (ACTION_IMAGE_CAPTURE) or gallery (ACTION_PICK) -> ML Kit
 * Text Recognition v2 (Latin + Devanagari) -> the text is shown and
 * spoken back ("is photo me kya likha hai"), and "Add to my notes"
 * sends it to Peter over POST /command as
 * "mere notes me ye likh lo: <text>" — that is the second-brain feed:
 * Peter's existing notes skill files it, and the second brain
 * indexes it next time it rebuilds.
 *
 * Honest limits: in the manual-pipeline APK, ML Kit is absent and
 * the screen says so instead of pretending to read the photo (see
 * [MlKitOcr]). Handwriting is not promised: ML Kit reads printed
 * text well and handwriting poorly — the phone test (B7) must check
 * a Hindi textbook page, a handwritten note and a whiteboard
 * separately and record where it fails. The photo itself is never
 * sent anywhere — recognition is on-device, and only the recognised
 * *text* goes to Peter, on this device, when the user taps the button.
 */
class VisionActivity : Activity(), TextToSpeech.OnInitListener {

    companion object {
        private const val REQ_CAMERA = 3
        private const val REQ_GALLERY = 4
        private const val REQ_CAMERA_PERMISSION = 5
    }

    private lateinit var ocrStatus: TextView
    private lateinit var ocrText: TextView
    private var tts: TextToSpeech? = null
    private var lastText: String = ""
    private var lastScript: String = ""

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_vision)
        ocrStatus = findViewById(R.id.ocrStatus)
        ocrText = findViewById(R.id.ocrText)
        tts = TextToSpeech(this, this)

        findViewById<Button>(R.id.cameraButton).setOnClickListener { onCameraTapped() }
        findViewById<Button>(R.id.galleryButton).setOnClickListener { onGalleryTapped() }
        findViewById<Button>(R.id.speakButton).setOnClickListener { speakLastText() }
        findViewById<Button>(R.id.addToNotesButton).setOnClickListener { addToNotes() }
        findViewById<Button>(R.id.backButton).setOnClickListener { finish() }
    }

    override fun onInit(status: Int) {
        if (status == TextToSpeech.SUCCESS) {
            tts?.setLanguage(Locale("hi", "IN"))
        }
    }

    override fun onDestroy() {
        tts?.stop()
        tts?.shutdown()
        super.onDestroy()
    }

    private fun onCameraTapped() {
        if (checkSelfPermission(Manifest.permission.CAMERA)
            != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.CAMERA), REQ_CAMERA_PERMISSION)
            return
        }
        startActivityForResult(
            Intent(MediaStore.ACTION_IMAGE_CAPTURE), REQ_CAMERA
        )
    }

    private fun onGalleryTapped() {
        startActivityForResult(
            Intent(Intent.ACTION_PICK, MediaStore.Images.Media.EXTERNAL_CONTENT_URI),
            REQ_GALLERY
        )
    }

    override fun onRequestPermissionsResult(
        requestCode: Int, permissions: Array<out String>, grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_CAMERA_PERMISSION &&
            grantResults.firstOrNull() == PackageManager.PERMISSION_GRANTED
        ) {
            onCameraTapped()
        } else if (requestCode == REQ_CAMERA_PERMISSION) {
            Toast.makeText(
                this, "Camera permission ke bina photo nahi le sakte",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    @Deprecated("Deprecated in Java")
    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        if (resultCode != RESULT_OK) return
        val bitmap: Bitmap? = when (requestCode) {
            REQ_CAMERA -> data?.extras?.get("data") as? Bitmap
            REQ_GALLERY -> data?.data?.let { uri -> bitmapFromUri(uri) }
            else -> null
        }
        if (bitmap == null) {
            ocrStatus.text = "Photo nahi mili — dobara try karo."
            return
        }
        recognize(bitmap)
    }

    private fun bitmapFromUri(uri: Uri): Bitmap? {
        return try {
            contentResolver.openInputStream(uri)?.use { stream ->
                BitmapFactory.decodeStream(stream)
            }
        } catch (_: Exception) {
            null
        }
    }

    private fun recognize(bitmap: Bitmap) {
        ocrStatus.text = "Padh raha hoon…"
        ocrText.text = ""
        Thread {
            val result = MlKitOcr.create(this).recognize(bitmap)
            runOnUiThread {
                when (result) {
                    is OcrResult.Found -> {
                        lastText = result.text
                        lastScript = result.script
                        ocrStatus.text = "Ye likha hai (${result.script}):"
                        ocrText.text = result.text
                        speakLastText()
                    }
                    is OcrResult.NoText -> {
                        ocrStatus.text = "Is photo me koi text nahi mila."
                    }
                    is OcrResult.Unavailable -> {
                        ocrStatus.text = result.reason
                    }
                }
            }
        }.start()
    }

    private fun speakLastText() {
        if (lastText.isBlank()) {
            Toast.makeText(this, "Pehle koi photo padhao.", Toast.LENGTH_SHORT).show()
            return
        }
        // Cap what is spoken: long pages are shown, not read aloud whole.
        val toSpeak = if (lastText.length > 600) lastText.take(600) + "…" else lastText
        tts?.speak(toSpeak, TextToSpeech.QUEUE_FLUSH, null, "peter-ocr")
    }

    /** Second-brain feed: the recognised text goes to Peter's notes. */
    private fun addToNotes() {
        if (lastText.isBlank()) {
            Toast.makeText(this, "Pehle koi photo padhao.", Toast.LENGTH_SHORT).show()
            return
        }
        val prefs = getSharedPreferences("peter_prefs", MODE_PRIVATE)
        val url = prefs.getString("server_url", "http://127.0.0.1:8765")
            ?: "http://127.0.0.1:8765"
        val token = prefs.getString("dashboard_token", "")?.takeIf { it.isNotBlank() }
        val command = "mere notes me ye likh lo: $lastText"
        Thread {
            val client = PeterClient(url, token)
            val reply = client.sendCommand(command)
            runOnUiThread {
                if (reply != null) {
                    Toast.makeText(this, "Notes me add ho gaya.", Toast.LENGTH_SHORT).show()
                } else {
                    Toast.makeText(
                        this,
                        "Peter is not running — notes me add nahi hua. " +
                            "Start Peter with --dashboard and try again.",
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
        }.start()
    }
}
