package com.peter.voiceassistant.dashboard

/**
 * Dashboard state holder (PETER 4.0, Phase 7/8 prep — tracker
 * 3H.64, Android dashboard redesign).
 *
 * Deliberately NOT an AndroidX `ViewModel`: this app uses framework
 * classes only (see `MainActivity.kt` — no AndroidX dependency), so
 * there is no `androidx.lifecycle` to extend. This is a plain Kotlin
 * holder the Activity owns; it keeps no Android reference and no
 * Context, so it is unit-testable on the JVM. If the app ever adopts
 * AndroidX, this class is the piece that becomes a real ViewModel —
 * the [DashboardDataSource] contract and the confirmation rules
 * below do not change.
 *
 * Confirmation rule (the safety core of this screen): nothing
 * destructive happens from a single tap. [requestClearActionLog]
 * only arms the delete; the log is actually cleared by
 * [confirmClearActionLog], which the Activity calls only from the
 * "Delete" button of an [android.app.AlertDialog]. Confirming
 * without a prior request is a no-op, and cancelling disarms it.
 * The only destructive action this screen offers at all is clearing
 * the on-device accessibility action log; everything else is
 * display-only (see docs/android/dashboard-redesign.md §3).
 */
class DashboardViewModel(private val source: DashboardDataSource) {

    /**
     * What the Activity supplies. Kept behind an interface so the
     * ViewModel tests run against a fake and the real implementation
     * ([DashboardRepository]) is the only class that touches
     * SharedPreferences / the network.
     */
    interface DashboardDataSource {
        /** Read the current dashboard snapshot (on-device + server). */
        fun loadSnapshot(): DashboardSnapshot
        /** Delete the on-device accessibility action log. */
        fun clearActionLog()
    }

    /**
     * One refresh worth of raw data. Memory counts stay nullable:
     * `null` means "not available yet" (server not connected, or the
     * live backend not wired), and the screen must say so instead
     * of showing 0.
     */
    data class DashboardSnapshot(
        val status: AssistantStatus = AssistantStatus.UNKNOWN,
        val serverUrl: String = "http://127.0.0.1:8765",
        val tokenState: TokenState = TokenState.UNKNOWN,
        val wakeWordOn: Boolean = false,
        /** Newest first; the display caps it (see DashboardFormat). */
        val recentActivity: List<RecentActivityEntry> = emptyList(),
        val memoryCounts: MemoryCounts = MemoryCounts(),
        val privacyRows: List<PrivacyStoreRow> = emptyList(),
        val dataNote: String = "",
    )

    var state: DashboardState = DashboardState.empty()
        private set

    /** True after [requestClearActionLog] until confirm / cancel. */
    var clearConfirmationPending: Boolean = false
        private set

    /** Reload from the source. Also disarms a pending delete. */
    fun refresh() {
        val snap = source.loadSnapshot()
        state = DashboardState(
            status = snap.status,
            serverUrl = snap.serverUrl,
            tokenState = snap.tokenState,
            wakeWordOn = snap.wakeWordOn,
            recentActivity = snap.recentActivity,
            memoryCounts = snap.memoryCounts,
            privacyRows = snap.privacyRows,
            lastRefreshMillis = System.currentTimeMillis(),
            dataNote = snap.dataNote,
        )
        clearConfirmationPending = false
    }

    /**
     * Arm the "clear action log" delete. Returns false (and arms
     * nothing) when there is nothing to delete.
     */
    fun requestClearActionLog(): Boolean {
        if (state.recentActivity.isEmpty()) return false
        clearConfirmationPending = true
        return true
    }

    /** Cancel a pending delete. Never touches the log. */
    fun cancelClearActionLog() {
        clearConfirmationPending = false
    }

    /**
     * Delete the action log — only when a delete was requested first.
     * Returns false and deletes nothing when called without a
     * request (e.g. a stray double-tap after a refresh disarmed it).
     * On success the state is reloaded so the screen shows the
     * now-empty log.
     */
    fun confirmClearActionLog(): Boolean {
        if (!clearConfirmationPending) return false
        source.clearActionLog()
        clearConfirmationPending = false
        refresh()
        return true
    }
}
