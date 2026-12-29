package com.peter.voiceassistant.agent

import android.Manifest
import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Bundle
import android.provider.Settings
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.Spinner
import android.widget.TextView
import android.widget.Toast
import com.peter.voiceassistant.R
import com.peter.voiceassistant.accessibility.PeterAccessibilityService
import com.peter.voiceassistant.overlay.PeterOverlayService

/**
 * Setup & control panel for Peter's floating overlay assistant and
 * autonomous multi-step screen/browser agent.
 */
class PhoneAgentSettingsActivity : Activity() {

    private lateinit var statusText: TextView
    private lateinit var keyInput: EditText
    private lateinit var modelSpinner: Spinner
    private lateinit var personaInput: EditText
    private lateinit var overlayWakeCheck: CheckBox
    private lateinit var continuousCheck: CheckBox
    private lateinit var visionCheck: CheckBox
    private lateinit var unrestrictedCheck: CheckBox

    private val models = listOf("gemini-2.5-flash", "gemini-2.0-flash")

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_phone_agent_settings)

        statusText = findViewById(R.id.agentSetupStatusText)
        keyInput = findViewById(R.id.agentGeminiKeyInput)
        modelSpinner = findViewById(R.id.agentModelSpinner)
        personaInput = findViewById(R.id.agentPersonaInput)
        overlayWakeCheck = findViewById(R.id.agentOverlayWakeCheck)
        continuousCheck = findViewById(R.id.agentContinuousCheck)
        visionCheck = findViewById(R.id.agentVisionScreenshotCheck)
        unrestrictedCheck = findViewById(R.id.agentUnrestrictedAppsCheck)

        modelSpinner.adapter = ArrayAdapter(
            this,
            android.R.layout.simple_spinner_dropdown_item,
            models,
        )

        loadValues()

        findViewById<Button>(R.id.agentGrantOverlayButton).setOnClickListener {
            try {
                startActivity(
                    Intent(
                        Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                        Uri.parse("package:$packageName"),
                    ),
                )
            } catch (_: Exception) {
                try {
                    startActivity(Intent(Settings.ACTION_MANAGE_OVERLAY_PERMISSION))
                } catch (_: Exception) {
                    Toast.makeText(
                        this,
                        "Settings -> Apps -> Peter -> Display over other apps manually ON karein.",
                        Toast.LENGTH_LONG,
                    ).show()
                }
            }
        }
        findViewById<Button>(R.id.agentOpenAccessibilityButton).setOnClickListener {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        findViewById<Button>(R.id.agentEnableAllActionsButton).setOnClickListener {
            PhoneAgentSettings.enableRecommendedAccessibilityActions(this)
            Toast.makeText(
                this,
                "All accessibility agent actions opted in (password & payment screens stay blocked).",
                Toast.LENGTH_LONG,
            ).show()
            refreshStatus()
        }
        findViewById<Button>(R.id.agentSaveButton).setOnClickListener {
            saveValues()
            Toast.makeText(this, "Phone Agent settings saved", Toast.LENGTH_SHORT).show()
            refreshStatus()
        }
        findViewById<Button>(R.id.agentLaunchOverlayButton).setOnClickListener {
            saveValues()
            if (!PhoneAgentSettings.canDrawOverlay(this)) {
                Toast.makeText(
                    this,
                    "Pehle step 1 dabakar 'Display over other apps' permission allow karein.",
                    Toast.LENGTH_LONG,
                ).show()
                return@setOnClickListener
            }
            if (checkSelfPermission(Manifest.permission.RECORD_AUDIO)
                != PackageManager.PERMISSION_GRANTED
            ) {
                requestPermissions(arrayOf(Manifest.permission.RECORD_AUDIO), 41)
                return@setOnClickListener
            }
            PeterOverlayService.start(this)
            // Keep Activity alive briefly so Android 14/15 foreground service
            // promotion succeeds before returning to the home screen.
            window.decorView.postDelayed({
                if (!isFinishing && !isDestroyed && PeterOverlayService.isRunning) {
                    moveTaskToBack(true)
                }
            }, 650L)
        }
        findViewById<Button>(R.id.agentBackButton).setOnClickListener { finish() }
    }

    override fun onRequestPermissionsResult(
        requestCode: Int,
        permissions: Array<out String>,
        grantResults: IntArray,
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        refreshStatus()
        if (requestCode == 41 &&
            grantResults.isNotEmpty() &&
            grantResults[0] == PackageManager.PERMISSION_GRANTED &&
            PhoneAgentSettings.canDrawOverlay(this)
        ) {
            PeterOverlayService.start(this)
            window.decorView.postDelayed({
                if (!isFinishing && !isDestroyed && PeterOverlayService.isRunning) {
                    moveTaskToBack(true)
                }
            }, 650L)
        }
    }

    override fun onResume() {
        super.onResume()
        refreshStatus()
    }

    private fun loadValues() {
        keyInput.setText(PhoneAgentSettings.getGeminiApiKey(this))
        val idx = models.indexOf(PhoneAgentSettings.getGeminiModel(this)).takeIf { it >= 0 } ?: 0
        modelSpinner.setSelection(idx)
        personaInput.setText(PhoneAgentSettings.getPersonaName(this))
        overlayWakeCheck.isChecked = PhoneAgentSettings.isOverlayOnWakeEnabled(this)
        continuousCheck.isChecked = PhoneAgentSettings.isContinuousFollowUpEnabled(this)
        visionCheck.isChecked = PhoneAgentSettings.isVisionScreenshotsEnabled(this)
        unrestrictedCheck.isChecked = PhoneAgentSettings.isUnrestrictedAppsEnabled(this)
    }

    private fun saveValues() {
        PhoneAgentSettings.setGeminiApiKey(this, keyInput.text.toString())
        PhoneAgentSettings.setGeminiModel(
            this,
            modelSpinner.selectedItem?.toString() ?: PhoneAgentSettings.DEFAULT_MODEL,
        )
        PhoneAgentSettings.setPersonaName(this, personaInput.text.toString())
        PhoneAgentSettings.setOverlayOnWakeEnabled(this, overlayWakeCheck.isChecked)
        PhoneAgentSettings.setContinuousFollowUpEnabled(this, continuousCheck.isChecked)
        PhoneAgentSettings.setVisionScreenshotsEnabled(this, visionCheck.isChecked)
        PhoneAgentSettings.setUnrestrictedAppsEnabled(this, unrestrictedCheck.isChecked)
    }

    private fun refreshStatus() {
        val micOk = checkSelfPermission(Manifest.permission.RECORD_AUDIO) ==
            PackageManager.PERMISSION_GRANTED
        val overlayOk = PhoneAgentSettings.canDrawOverlay(this)
        val a11yOk = PeterAccessibilityService.isEnabled(this)
        val actionsCount = PeterAccessibilityService.enabledActions(this).size
        val unrestrictedOn = PhoneAgentSettings.isUnrestrictedAppsEnabled(this)
        val keyOk = PhoneAgentSettings.getGeminiApiKey(this).isNotEmpty()
        val coreReady = micOk && overlayOk && a11yOk && actionsCount >= 6
        statusText.text = buildString {
            appendLine(if (coreReady) "✓ Readiness: READY FOR VOICE OVERLAY" else "Setup Checklist (complete ✕ items below):")
            appendLine("${if (micOk) "✓" else "✕"} Microphone permission: ${if (micOk) "GRANTED" else "Will prompt on Launch"}")
            appendLine("${if (overlayOk) "✓" else "✕"} Floating Overlay (Step 1): ${if (overlayOk) "ON" else "OFF"}")
            appendLine("${if (a11yOk) "✓" else "✕"} Accessibility Service (Step 2): ${if (a11yOk) "ON" else "OFF"}")
            appendLine("${if (actionsCount >= 6) "✓" else "✕"} Accessibility Actions (Step 3): $actionsCount / 7")
            appendLine("${if (unrestrictedOn) "✓" else "•"} Unrestricted App Mode: ${if (unrestrictedOn) "ON (banking/UPI still blocked)" else "Browser + WhatsApp + Maps + YouTube"}")
            append("${if (keyOk) "✓" else "•"} Direct Gemini Vision Key: ${if (keyOk) "Configured" else "Not set (or connect Termux --dashboard)"}")
        }
    }
}
