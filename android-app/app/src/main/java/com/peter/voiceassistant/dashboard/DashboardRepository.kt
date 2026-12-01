package com.peter.voiceassistant.dashboard

import android.content.Context
import com.peter.voiceassistant.AlarmStore
import com.peter.voiceassistant.NudgeStore
import com.peter.voiceassistant.PendingExpenseStore
import com.peter.voiceassistant.PeterClient
import com.peter.voiceassistant.WakeWordSettings
import com.peter.voiceassistant.accessibility.PeterAccessibilityService
import org.json.JSONArray
import org.json.JSONObject

/**
 * The real [DashboardViewModel.DashboardDataSource] (PETER 4.0,
 * Phase 7/8 prep — tracker 3H.64; live backend wired in Phase 5).
 *
 * Reads on-device state only, plus one connection check against
 * Peter's local dashboard server and one `GET /status` for the
 * server-side counts (memories / history / expenses — counts
 * only, no record contents). Nothing here leaves the device:
 * the server is 127.0.0.1, and no record contents are read — only
 * counts and the action log, which by construction contains no
 * typed text, field content, OTPs or screenshots.
 *
 * When the status endpoint does not answer, the server counts
 * stay `null` ("not available yet") — the repository never guesses
 * them and never scrapes the HTML dashboard page.
 *
 * Threading: [loadSnapshot] does network I/O — call it off the
 * main thread (the Activity does). [clearActionLog] is local only.
 */
class DashboardRepository(
    private val context: Context,
) : DashboardViewModel.DashboardDataSource {

    override fun loadSnapshot(): DashboardViewModel.DashboardSnapshot {
        val appContext = context.applicationContext
        val prefs = appContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val serverUrl = prefs.getString(KEY_SERVER, DEFAULT_SERVER)
            ?: DEFAULT_SERVER
        val tokenSaved = prefs.getString(KEY_TOKEN, "").orEmpty().isNotBlank()

        // One cheap check, same as MainActivity's status checker:
        // GET / must answer 200. No token needed for GET /.
        // Phase 5: GET /status then supplies the server-side counts
        // (counts only); when it does not answer they stay unknown.
        val client = PeterClient(serverUrl)
        val connected = client.ping()
        val serverStatus = if (connected) client.getStatus() else null
        val status = if (connected) {
            AssistantStatus.CONNECTED
        } else {
            AssistantStatus.NOT_CONNECTED
        }

        val activity = readActionLog(appContext)
        val reminders = AlarmStore(appContext).all().size
        val routines = NudgeStore(appContext).load().size
        val pendingExpenses = PendingExpenseStore(appContext).all().size

        val serverRows = if (serverStatus != null) {
            listOf(
                PrivacyStoreRow(
                    name = "Memories (Peter)",
                    records = serverStatus.memories,
                    deletable = false,
                    note = "Manage them on the Memory screen; " +
                        "deletes live on the laptop / by voice.",
                ),
                PrivacyStoreRow(
                    name = "Recent commands (Peter)",
                    records = serverStatus.history,
                    deletable = false,
                    note = "Kept on Peter; see the dashboard page.",
                ),
                PrivacyStoreRow(
                    name = "Expenses this month (Peter)",
                    records = serverStatus.expenses,
                    deletable = false,
                    note = "Kept on Peter; see the dashboard page.",
                ),
            )
        } else {
            listOf(
                PrivacyStoreRow(
                    name = "Memories, history, expenses (Peter)",
                    records = null,
                    deletable = false,
                    note = "Count not available yet — Peter's status " +
                        "endpoint did not answer.",
                ),
            )
        }

        val privacyRows = listOf(
            PrivacyStoreRow(
                name = "Reminders (this phone)",
                records = reminders,
                deletable = false,
                note = "Delete one at a time from the main screen; " +
                    "there is no delete-all here.",
            ),
            PrivacyStoreRow(
                name = "Routine patterns (this phone)",
                records = routines,
                deletable = false,
                note = "Learned on-device; re-sync from the main screen.",
            ),
            PrivacyStoreRow(
                name = "Bank expenses to review",
                records = pendingExpenses,
                deletable = false,
                note = "Review them on the Bank expenses screen; " +
                    "nothing is stored without your approval.",
            ),
            PrivacyStoreRow(
                name = "Accessibility action log",
                records = activity.size,
                deletable = true,
                note = "Actions Peter took in other apps (allowed / " +
                    "refused). No typed text or field content.",
            ),
        ) + serverRows

        val note = when {
            serverStatus != null -> "Server counts are live (GET /status). " +
                "On-device counts below are live."
            connected -> "Peter is connected, but its status endpoint did " +
                "not answer, so server counts are not available yet. " +
                "On-device counts below are live."
            else -> "Peter is not connected, so server counts are unavailable. " +
                "On-device counts below are live."
        }

        return DashboardViewModel.DashboardSnapshot(
            status = status,
            serverUrl = serverUrl,
            tokenState = if (tokenSaved) TokenState.SAVED else TokenState.MISSING,
            wakeWordOn = WakeWordSettings.isEnabled(appContext),
            recentActivity = activity,
            memoryCounts = MemoryCounts(
                memories = serverStatus?.memories,
                routines = routines,
                reminders = reminders,
                pendingExpenses = pendingExpenses,
            ),
            privacyRows = privacyRows,
            dataNote = note,
        )
    }

    /**
     * Delete the on-device accessibility action log. Same key the
     * Accessibility Service writes (`PeterAccessibilityService`
     * companion constants — no duplicate string literals). Only
     * called after the user confirms in a dialog.
     */
    override fun clearActionLog() {
        context.applicationContext
            .getSharedPreferences(
                PeterAccessibilityService.PREFS, Context.MODE_PRIVATE,
            )
            .edit()
            .remove(PeterAccessibilityService.KEY_ACTION_LOG)
            .apply()
    }

    /**
     * Read the action log newest-first, capped so a long log cannot
     * flood the screen. A corrupt store reads as empty — same rule
     * as the service's own `actionLog()`. Entries carry no field
     * content by construction (see the service's `logAction`).
     */
    private fun readActionLog(appContext: Context): List<RecentActivityEntry> {
        val prefs = appContext.getSharedPreferences(
            PeterAccessibilityService.PREFS, Context.MODE_PRIVATE,
        )
        val raw = prefs.getString(PeterAccessibilityService.KEY_ACTION_LOG, "[]")
            ?: "[]"
        return try {
            val arr = JSONArray(raw)
            val out = mutableListOf<RecentActivityEntry>()
            for (i in arr.length() - 1 downTo 0) {
                val obj: JSONObject = arr.optJSONObject(i) ?: continue
                out.add(
                    RecentActivityEntry(
                        timeMillis = obj.optLong("ts", 0L),
                        action = obj.optString("action", ""),
                        target = obj.optString("target", ""),
                        packageName = obj.optString("package", ""),
                        allowed = obj.optBoolean("allowed", false),
                        reason = obj.optString("reason", ""),
                    ),
                )
                if (out.size >= MAX_LOG_READ) break
            }
            out
        } catch (_: Exception) {
            emptyList()
        }
    }

    companion object {
        /** Same preference file / keys as MainActivity (peter_prefs). */
        private const val PREFS = "peter_prefs"
        private const val KEY_SERVER = "server_url"
        private const val KEY_TOKEN = "dashboard_token"
        private const val DEFAULT_SERVER = "http://127.0.0.1:8765"

        /** Log rows read per refresh (display caps at 8 anyway). */
        private const val MAX_LOG_READ = 50
    }
}
