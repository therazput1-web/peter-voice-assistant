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
            val intent = Intent(
                Settings.ACTION_MANAGE_OVERLAY_PERMISSION,
                Uri.parse("package:$packageName"),
            )
            startActivity(intent)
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
            finish()
        }
        findViewById<Button>(R.id.agentBackButton).setOnClickListener { finish() }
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
        val overlayOk = PhoneAgentSettings.canDrawOverlay(this)
        val a11yOk = PeterAccessibilityService.isEnabled(this)
        val actionsCount = PeterAccessibilityService.enabledActions(this).size
        val keyOk = PhoneAgentSettings.getGeminiApiKey(this).isNotEmpty()
        statusText.text = buildString {
            appendLine("• Floating Overlay permission: ${if (overlayOk) "ON" else "OFF (Step 1 required)"}")
            appendLine("• Accessibility Service: ${if (a11yOk) "ON" else "OFF (Step 2 required)"}")
            appendLine("• Accessibility Actions opted in: $actionsCount / 7")
            append("• Direct Gemini Vision key: ${if (keyOk) "Configured" else "Not set (can also use Termux --dashboard)"}")
        }
    }
}
