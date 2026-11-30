package com.peter.voiceassistant.dashboard

import android.app.Activity
import android.app.AlertDialog
import android.content.Intent
import android.os.Bundle
import android.widget.Button
import android.widget.TextView
import android.widget.Toast
import com.peter.voiceassistant.MainActivity
import com.peter.voiceassistant.R
import com.peter.voiceassistant.SmsReviewActivity
import com.peter.voiceassistant.VisionActivity

/**
 * Redesigned dashboard (PETER 4.0, Phase 7/8 prep — tracker 3H.64).
 *
 * One scrollable screen, six sections (see
 * docs/android/dashboard-redesign.md):
 * 1. Assistant status — connected / not connected + wake-word state.
 * 2. Recent activity — the on-device action log, read-only display.
 * 3. Memory counts — counts only, "not available yet" where the
 *    live backend is not wired.
 * 4. Quick actions — open the existing screens (talk, bank
 *    expenses, photo OCR). No new permission is requested here.
 * 5. Privacy summary — what is stored, what can be deleted.
 * 6. Token status — saved / missing; the token value is never shown.
 *
 * Display-first: the only destructive action on this screen is
 * clearing the accessibility action log, and it needs a
 * confirmation dialog first (the ViewModel also refuses to clear
 * without a prior request). Nothing here deletes memories,
 * reminders, expenses or the token — those deletes live where they
 * already exist, or are Phase 7/8 work.
 *
 * WIRING NOTE — this Activity is not registered in
 * AndroidManifest.xml yet, and MainActivity has no button to open
 * it. That registration is deliberately left to Phase 7/8 (this
 * stream is additive-only and must not touch the manifest or any
 * existing file). Until then this Activity compiles but is not
 * reachable from the launcher; see the design doc §6.
 */
class DashboardActivity : Activity() {

    private lateinit var viewModel: DashboardViewModel

    private lateinit var statusText: TextView
    private lateinit var tokenText: TextView
    private lateinit var wakeWordText: TextView
    private lateinit var activityText: TextView
    private lateinit var memoryText: TextView
    private lateinit var privacyText: TextView
    private lateinit var noteText: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_dashboard)

        viewModel = DashboardViewModel(DashboardRepository(this))

        statusText = findViewById(R.id.dashboardStatusText)
        tokenText = findViewById(R.id.dashboardTokenText)
        wakeWordText = findViewById(R.id.dashboardWakeWordText)
        activityText = findViewById(R.id.dashboardActivityText)
        memoryText = findViewById(R.id.dashboardMemoryText)
        privacyText = findViewById(R.id.dashboardPrivacyText)
        noteText = findViewById(R.id.dashboardNoteText)

        findViewById<Button>(R.id.dashboardRefreshButton)
            .setOnClickListener { refresh() }
        findViewById<Button>(R.id.dashboardTalkButton).setOnClickListener {
            startActivity(Intent(this, MainActivity::class.java))
        }
        findViewById<Button>(R.id.dashboardExpensesButton).setOnClickListener {
            startActivity(Intent(this, SmsReviewActivity::class.java))
        }
        findViewById<Button>(R.id.dashboardOcrButton).setOnClickListener {
            startActivity(Intent(this, VisionActivity::class.java))
        }
        findViewById<Button>(R.id.dashboardClearLogButton)
            .setOnClickListener { onClearLogTapped() }

        refresh()
    }

    /** Refresh off the main thread: the snapshot pings the server. */
    private fun refresh() {
        noteText.text = "Refreshing…"
        Thread {
            viewModel.refresh()
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                bind()
            }
        }.start()
    }

    private fun bind() {
        val state = viewModel.state
        statusText.text = DashboardFormat.statusText(state)
        tokenText.text = DashboardFormat.tokenText(state)
        wakeWordText.text = DashboardFormat.wakeWordText(state)
        activityText.text =
            DashboardFormat.activityLines(state.recentActivity)
                .joinToString("\n")
        memoryText.text = DashboardFormat.memoryText(state.memoryCounts)
        privacyText.text =
            DashboardFormat.privacyLines(state.privacyRows)
                .joinToString("\n")
        noteText.text = state.dataNote
    }

    /**
     * The one destructive action on this screen. Two gates: the
     * ViewModel refuses when there is nothing to delete, and the
     * dialog below is the user's confirmation. Deleting only clears
     * the accessibility action log — it never touches memories,
     * reminders, expenses or the token.
     */
    private fun onClearLogTapped() {
        if (!viewModel.requestClearActionLog()) {
            Toast.makeText(
                this, "Action log is already empty.",
                Toast.LENGTH_SHORT,
            ).show()
            return
        }
        AlertDialog.Builder(this)
            .setTitle("Clear action log?")
            .setMessage(
                "This deletes the list of actions Peter took in " +
                    "other apps (allowed / refused). It does not " +
                    "delete memories, reminders or expenses.",
            )
            .setPositiveButton("Delete") { _, _ ->
                if (viewModel.confirmClearActionLog()) {
                    bind()
                    Toast.makeText(
                        this, "Action log cleared.",
                        Toast.LENGTH_SHORT,
                    ).show()
                }
            }
            .setNegativeButton("Cancel") { _, _ ->
                viewModel.cancelClearActionLog()
            }
            .setOnCancelListener { viewModel.cancelClearActionLog() }
            .show()
    }
}
