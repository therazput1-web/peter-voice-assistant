package com.peter.voiceassistant.accessibility

import android.app.Activity
import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.provider.Settings
import android.widget.Button
import android.widget.CheckBox
import android.widget.LinearLayout
import android.widget.TextView
import com.peter.voiceassistant.R
import org.json.JSONArray
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Per-action opt-in settings for the Accessibility Service
 * (PETER 4.0, Phase 5 — tracker 1D.1).
 *
 * The service does nothing until the user enables it in system
 * Settings → Accessibility → Peter (only the user can flip that
 * switch — the app cannot enable its own service), AND opts in
 * here to each action type separately. Every action starts OFF;
 * toggling one on here is the explicit opt-in the policy gate
 * checks. Turning the service off in system Settings, or a toggle
 * off here, degrades gracefully: Peter refuses with the missing
 * grant named, never silently pretends the action happened.
 *
 * This screen also shows the action log (newest first): every
 * action and refusal, with its reason. The log carries no typed
 * text, field content, OTPs or screenshots by construction.
 */
class AccessibilitySettingsActivity : Activity() {

    private lateinit var statusText: TextView
    private lateinit var logText: TextView
    private lateinit var togglesBox: LinearLayout
    private val boxes = mutableMapOf<AccessibilityActionType, CheckBox>()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_accessibility_settings)

        statusText = findViewById(R.id.a11yStatusText)
        logText = findViewById(R.id.a11yLogText)
        togglesBox = findViewById(R.id.a11yTogglesBox)

        for (action in AccessibilityActionType.values()) {
            val box = CheckBox(this).apply {
                text = action.name + " — " + describe(action)
                isChecked = action in PeterAccessibilityService.enabledActions(this@AccessibilitySettingsActivity)
                setOnCheckedChangeListener { _, checked ->
                    val enabled = PeterAccessibilityService.enabledActions(
                        this@AccessibilitySettingsActivity,
                    ).toMutableSet()
                    if (checked) enabled.add(action) else enabled.remove(action)
                    PeterAccessibilityService.setEnabledActions(
                        this@AccessibilitySettingsActivity, enabled,
                    )
                    refreshStatus()
                }
            }
            boxes[action] = box
            togglesBox.addView(box)
        }

        findViewById<Button>(R.id.a11ySystemSettingsButton).setOnClickListener {
            startActivity(Intent(Settings.ACTION_ACCESSIBILITY_SETTINGS))
        }
        findViewById<Button>(R.id.a11yRefreshButton).setOnClickListener {
            refreshStatus()
            refreshLog()
        }
        findViewById<Button>(R.id.a11yBackButton).setOnClickListener {
            finish()
        }

        refreshStatus()
        refreshLog()
    }

    private fun describe(action: AccessibilityActionType): String = when (action) {
        AccessibilityActionType.CLICK -> "tap buttons and links"
        AccessibilityActionType.SCROLL_FORWARD -> "scroll down"
        AccessibilityActionType.SCROLL_BACKWARD -> "scroll up"
        AccessibilityActionType.TYPE_TEXT -> "type into editable fields (never passwords)"
        AccessibilityActionType.GLOBAL_BACK -> "go back"
        AccessibilityActionType.GLOBAL_HOME -> "go to the home screen"
        AccessibilityActionType.SCREENSHOT -> "take one screenshot per request (Android 11+)"
    }

    private fun refreshStatus() {
        val on = PeterAccessibilityService.isEnabled(this)
        val enabled = PeterAccessibilityService.enabledActions(this)
        statusText.text = if (on) {
            "Service is ON in system Settings. Actions opted in: " +
                (enabled.joinToString(", ") { it.name }.ifEmpty { "none" }) +
                ". Password fields and payment screens are always refused."
        } else {
            "Service is OFF. Enable it in Settings → Accessibility → " +
                "Peter first — the app cannot enable its own service. " +
                "Actions opted in here: " +
                (enabled.joinToString(", ") { it.name }.ifEmpty { "none" }) +
                " (they only take effect once the service is on)."
        }
    }

    private fun refreshLog() {
        val prefs = getSharedPreferences(
            PeterAccessibilityService.PREFS, Context.MODE_PRIVATE,
        )
        val raw = prefs.getString(PeterAccessibilityService.KEY_ACTION_LOG, "[]")
            ?: "[]"
        val lines = try {
            val arr = JSONArray(raw)
            val format = SimpleDateFormat("HH:mm", Locale.getDefault())
            (arr.length() - 1 downTo 0).mapNotNull { i ->
                val obj = arr.optJSONObject(i) ?: return@mapNotNull null
                val time = format.format(Date(obj.optLong("ts", 0L)))
                val verdict = if (obj.optBoolean("allowed", false)) {
                    "allowed"
                } else {
                    "refused: " + obj.optString("reason", "")
                }
                "$time — ${obj.optString("action", "")} · " +
                    "${obj.optString("target", "")} ($verdict)"
            }
        } catch (_: Exception) {
            emptyList()
        }
        logText.text = if (lines.isEmpty()) {
            "No activity recorded yet."
        } else {
            lines.take(20).joinToString("\n")
        }
    }
}
