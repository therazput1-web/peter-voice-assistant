package com.peter.voiceassistant.dashboard

import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Dashboard state model + pure display logic (PETER 4.0, Phase 7/8
 * prep — tracker 3H.64, Android dashboard redesign).
 *
 * Pure Kotlin on purpose: no Android imports, so this file is
 * unit-testable on the JVM exactly like
 * `accessibility/AccessibilityPolicy.kt`. The Activity and the
 * repository are the only Android-dependent pieces; everything the
 * user sees is derived here from a [DashboardState].
 *
 * Privacy rules baked into the model:
 * - Recent activity comes from the on-device action log only
 *   (Accessibility Service log, `SharedPreferences
 *   "peter_accessibility"`). That log records action, target element
 *   id, package, allowed/refused and reason — never typed text, field
 *   content, OTPs or screenshots — so nothing shown here can leak
 *   field content either.
 * - The dashboard token is never displayed and never stored in this
 *   state. [TokenState] records only whether a token is saved.
 * - Memory / history counts are counts only. Where a count is not
 *   available yet it is `null` (unknown), never a made-up number.
 * - Sample data, if any is ever needed for screenshots, uses the
 *   fictional user "Alex" — no real person's data is hardcoded.
 */
enum class AssistantStatus {
    /** Peter's dashboard server answered GET / (200). */
    CONNECTED,
    /** The server did not answer (Peter not running with --dashboard). */
    NOT_CONNECTED,
    /** No check has run yet. */
    UNKNOWN,
}

enum class TokenState {
    /** A token is saved in the app's preferences (value never shown). */
    SAVED,
    /** No token saved — commands will be refused with 401. */
    MISSING,
    /** Token presence has not been checked yet. */
    UNKNOWN,
}

/** One read-only row of the on-device action log. */
data class RecentActivityEntry(
    /** Epoch milliseconds of the action. */
    val timeMillis: Long,
    /** Action type, e.g. "CLICK" — never user-typed text. */
    val action: String,
    /** Target element id / path, e.g. "0/2/1" — never field content. */
    val target: String,
    /** Package the action ran in, e.g. "com.example.app". */
    val packageName: String,
    /** Whether the action was allowed by the policy gate. */
    val allowed: Boolean,
    /** Short reason, e.g. "password field" or "allowed". */
    val reason: String,
)

/** Counts of what Peter remembers. `null` = not available yet. */
data class MemoryCounts(
    /** Long-term memories (Peter's memory store). */
    val memories: Int? = null,
    /** Learned routine patterns synced to this phone. */
    val routines: Int? = null,
    /** Reminders / alarms set on this phone. */
    val reminders: Int? = null,
    /** Bank expenses still waiting for review. */
    val pendingExpenses: Int? = null,
)

/**
 * One row of the privacy summary: what Peter keeps, where, and
 * whether the user can delete it from this screen. Counts only —
 * no record contents are ever carried in this model.
 */
data class PrivacyStoreRow(
    /** Store name, e.g. "Reminders (this phone)". */
    val name: String,
    /** Number of records, or null when the count is not known yet. */
    val records: Int?,
    /** True when this screen offers a delete for this store. */
    val deletable: Boolean,
    /** One line: where it lives / how to delete it. */
    val note: String,
)

/** Everything the redesigned dashboard shows, in one value. */
data class DashboardState(
    val status: AssistantStatus = AssistantStatus.UNKNOWN,
    val serverUrl: String = "http://127.0.0.1:8765",
    val tokenState: TokenState = TokenState.UNKNOWN,
    /** "Hey Peter" listening toggle (opt-in, off by default). */
    val wakeWordOn: Boolean = false,
    /** Newest first. Capped for display by [DashboardFormat]. */
    val recentActivity: List<RecentActivityEntry> = emptyList(),
    val memoryCounts: MemoryCounts = MemoryCounts(),
    val privacyRows: List<PrivacyStoreRow> = emptyList(),
    /** Epoch millis of the last refresh, or null if never refreshed. */
    val lastRefreshMillis: Long? = null,
    /**
     * Honest footnote shown under the sections, e.g. which counts
     * are still "not connected yet" and why. Never blanked out.
     */
    val dataNote: String = "",
) {
    companion object {
        fun empty(): DashboardState = DashboardState()
    }
}

/** Pure formatting / filtering for [DashboardState]. No Android. */
object DashboardFormat {

    /** How many recent-activity rows the screen shows at most. */
    const val MAX_ACTIVITY_SHOWN = 8

    private val timeFormat = SimpleDateFormat("HH:mm", Locale.getDefault())

    fun statusText(state: DashboardState): String = when (state.status) {
        AssistantStatus.CONNECTED ->
            "Connected to Peter (${state.serverUrl})"
        AssistantStatus.NOT_CONNECTED ->
            "Not connected — start Peter with --dashboard " +
                "(${state.serverUrl})"
        AssistantStatus.UNKNOWN ->
            "Checking connection…"
    }

    fun tokenText(state: DashboardState): String = when (state.tokenState) {
        TokenState.SAVED ->
            "Dashboard token: saved in this app. " +
                "The token itself is never shown."
        TokenState.MISSING ->
            "Dashboard token: not saved. Paste it on the main screen " +
                "or Peter will refuse commands (401)."
        TokenState.UNKNOWN ->
            "Dashboard token: not checked yet."
    }

    fun wakeWordText(state: DashboardState): String =
        if (state.wakeWordOn) {
            "“Hey Peter” listening is ON — tap the main screen to stop it."
        } else {
            "“Hey Peter” listening is OFF (opt-in, off by default)."
        }

    /**
     * Case-insensitive filter over action / target / package. A blank
     * query returns the entries unchanged. Matching never looks at
     * field content — there is none in these entries by construction.
     */
    fun filterActivity(
        entries: List<RecentActivityEntry>,
        query: String,
    ): List<RecentActivityEntry> {
        val q = query.trim().lowercase(Locale.getDefault())
        if (q.isEmpty()) return entries
        return entries.filter {
            it.action.lowercase(Locale.getDefault()).contains(q) ||
                it.target.lowercase(Locale.getDefault()).contains(q) ||
                it.packageName.lowercase(Locale.getDefault()).contains(q)
        }
    }

    /** Display lines for the recent-activity section (newest first). */
    fun activityLines(entries: List<RecentActivityEntry>): List<String> {
        if (entries.isEmpty()) {
            return listOf("No activity recorded yet.")
        }
        return entries.take(MAX_ACTIVITY_SHOWN).map { entry ->
            val time = timeFormat.format(Date(entry.timeMillis))
            val verdict = if (entry.allowed) "allowed" else "refused"
            val target = entry.target.ifBlank { "—" }
            "$time — ${entry.action} · $target ($verdict: ${entry.reason})"
        }
    }

    /**
     * Total memories across the known counts, or null when no count
     * is known at all (so the screen says "not available yet"
     * instead of showing a fake 0).
     */
    fun memoryTotal(counts: MemoryCounts): Int? {
        val known = listOfNotNull(
            counts.memories, counts.routines,
            counts.reminders, counts.pendingExpenses,
        )
        return if (known.isEmpty()) null else known.sum()
    }

    fun memoryText(counts: MemoryCounts): String {
        val total = memoryTotal(counts)
        if (total == null) {
            return "Memory: not available yet — connect to Peter " +
                "to see counts."
        }
        fun part(label: String, value: Int?): String =
            "$label ${value ?: "—"}"
        return "Memory: $total stored in total — " +
            part("memories", counts.memories) + ", " +
            part("routines", counts.routines) + ", " +
            part("reminders", counts.reminders) + ", " +
            part("expenses to review", counts.pendingExpenses) + "."
    }

    /** Total records across privacy rows with a known count. */
    fun privacyTotal(rows: List<PrivacyStoreRow>): Int =
        rows.sumOf { it.records ?: 0 }

    fun privacyLines(rows: List<PrivacyStoreRow>): List<String> {
        if (rows.isEmpty()) {
            return listOf("Nothing stored yet — or not checked yet.")
        }
        return rows.map { row ->
            val count = row.records?.toString() ?: "—"
            val deletable = if (row.deletable) " · can delete here" else ""
            "${row.name}: $count records$deletable — ${row.note}"
        }
    }

    /** Names of the stores this screen can delete (with confirm). */
    fun deletableStores(rows: List<PrivacyStoreRow>): List<String> =
        rows.filter { it.deletable }.map { it.name }
}
