package com.peter.voiceassistant.notifications

import android.app.Activity
import android.content.Intent
import android.os.Bundle
import android.widget.Button
import android.widget.CheckBox
import android.widget.EditText
import android.widget.TextView
import android.widget.Toast
import com.peter.voiceassistant.R
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Opt-in settings for notification reading (PETER 4.1, P5 —
 * tracker 111). Modelled on
 * [com.peter.voiceassistant.accessibility.AccessibilitySettingsActivity]:
 * the same three-gate shape — system switch, master switch here,
 * per-app allowlist — and the same "refuses with the missing
 * grant named, never silently pretends" rule.
 *
 * The listener does nothing until the user enables it in system
 * Settings → Notification access → Peter (only the user can flip
 * that switch — the app cannot enable its own listener), AND
 * ticks the master switch here, AND adds at least one app below.
 * Everything starts OFF.
 *
 * The allowlist is package names, typed in by hand. That is
 * deliberate: listing installed apps would need
 * QUERY_ALL_PACKAGES, a restricted permission this app does not
 * ask for. The package name of an app is shown in its Play Store
 * URL, or in Settings → Apps → [app] → App info (scroll down).
 * This screen also shows what Peter has read (newest first) and
 * can clear the store.
 */
class NotificationSettingsActivity : Activity() {

    private lateinit var statusText: TextView
    private lateinit var masterCheck: CheckBox
    private lateinit var allowedText: TextView
    private lateinit var packageInput: EditText
    private lateinit var logText: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_notification_settings)

        statusText = findViewById(R.id.notifStatusText)
        masterCheck = findViewById(R.id.notifMasterCheck)
        allowedText = findViewById(R.id.notifAllowedText)
        packageInput = findViewById(R.id.notifPackageInput)
        logText = findViewById(R.id.notifLogText)

        masterCheck.isChecked = PeterNotificationListenerService.isMasterEnabled(this)
        masterCheck.setOnCheckedChangeListener { _, checked ->
            PeterNotificationListenerService.setMasterEnabled(this, checked)
            refreshStatus()
        }

        findViewById<Button>(R.id.notifAddButton).setOnClickListener {
            val pkg = packageInput.text.toString().trim()
            if (pkg.isEmpty()) {
                Toast.makeText(this, "Type an app package name first", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val allowed = PeterNotificationListenerService.allowedPackages(this).toMutableSet()
            allowed.add(pkg)
            PeterNotificationListenerService.setAllowedPackages(this, allowed)
            packageInput.setText("")
            refreshStatus()
        }
        findViewById<Button>(R.id.notifRemoveButton).setOnClickListener {
            val pkg = packageInput.text.toString().trim()
            if (pkg.isEmpty()) {
                Toast.makeText(this, "Type an app package name first", Toast.LENGTH_SHORT).show()
                return@setOnClickListener
            }
            val allowed = PeterNotificationListenerService.allowedPackages(this).toMutableSet()
            allowed.remove(pkg)
            PeterNotificationListenerService.setAllowedPackages(this, allowed)
            packageInput.setText("")
            refreshStatus()
        }
        findViewById<Button>(R.id.notifSystemSettingsButton).setOnClickListener {
            startActivity(PeterNotificationListenerService.systemSettingsIntent())
        }
        findViewById<Button>(R.id.notifRefreshButton).setOnClickListener {
            refreshStatus()
            refreshLog()
        }
        findViewById<Button>(R.id.notifClearButton).setOnClickListener {
            NotificationStore(this).clear()
            refreshLog()
            Toast.makeText(this, "Stored notifications cleared", Toast.LENGTH_SHORT).show()
        }
        findViewById<Button>(R.id.notifBackButton).setOnClickListener {
            finish()
        }

        refreshStatus()
        refreshLog()
    }

    private fun refreshStatus() {
        val on = PeterNotificationListenerService.isEnabled(this)
        val master = PeterNotificationListenerService.isMasterEnabled(this)
        val allowed = PeterNotificationListenerService.allowedPackages(this)
        statusText.text = if (on) {
            "Listener is ON in system Settings. Master switch: " +
                (if (master) "on" else "OFF") + ". " +
                "Peter reads nothing until the master switch is on " +
                "and an app is listed below."
        } else {
            "Listener is OFF. Enable it in Settings → Notification " +
                "access → Peter first — the app cannot enable its " +
                "own listener. Master switch: " +
                (if (master) "on" else "OFF") + " (it only takes " +
                "effect once the listener is on)."
        }
        allowedText.text = if (allowed.isEmpty()) {
            "No apps allowed yet."
        } else {
            allowed.sorted().joinToString("\n")
        }
    }

    private fun refreshLog() {
        val entries = NotificationStore(this).all()
        logText.text = if (entries.isEmpty()) {
            "No notifications read yet."
        } else {
            val format = SimpleDateFormat("HH:mm", Locale.getDefault())
            entries.take(20).joinToString("\n") {
                val time = format.format(Date(it.postedAtMillis))
                val state = if (it.removed) " (dismissed)" else ""
                "$time — ${it.packageName}: " +
                    "${it.title.ifEmpty { it.text }.take(80)}$state"
            }
        }
    }
}
