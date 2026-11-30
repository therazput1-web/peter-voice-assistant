package com.peter.voiceassistant.dashboard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Unit tests for the redesigned dashboard (PETER 4.0, Phase 7/8
 * prep — tracker 3H.64).
 *
 * NOTE — not yet runnable in this repo: the app module has no test
 * dependency, so these tests need
 * `testImplementation("junit:junit:4.13.2")` added to
 * android-app/app/build.gradle.kts (Phase 7/8) before `./gradlew
 * :app:testDebugUnitTest` can run them. Same situation as
 * `accessibility/AccessibilityPolicyTest.kt`. The ViewModel and the
 * format logic are pure Kotlin (no Android imports), so they are
 * verified in this VM by a standalone logic check of the same cases
 * (see docs/android/dashboard-redesign.md §7) — the tests below
 * mirror those checks so the Gradle run covers them once wired up.
 * Nothing here touches Android framework classes on purpose.
 */
class DashboardViewModelTest {

    private fun entry(
        action: String = "CLICK",
        target: String = "0/2/1",
        packageName: String = "com.example.app",
        allowed: Boolean = true,
        reason: String = "allowed",
        timeMillis: Long = 1_700_000_000_000L,
    ) = RecentActivityEntry(
        timeMillis = timeMillis,
        action = action,
        target = target,
        packageName = packageName,
        allowed = allowed,
        reason = reason,
    )

    private class FakeSource(
        var snapshot: DashboardViewModel.DashboardSnapshot,
    ) : DashboardViewModel.DashboardDataSource {
        var clearCalls = 0
        override fun loadSnapshot(): DashboardViewModel.DashboardSnapshot =
            snapshot
        override fun clearActionLog() {
            clearCalls++
            snapshot = snapshot.copy(recentActivity = emptyList())
        }
    }

    private fun snapshotWithLog() =
        DashboardViewModel.DashboardSnapshot(
            status = AssistantStatus.CONNECTED,
            tokenState = TokenState.SAVED,
            wakeWordOn = true,
            recentActivity = listOf(
                entry(action = "CLICK", reason = "allowed"),
                entry(
                    action = "TYPE_TEXT", target = "1/0",
                    allowed = false, reason = "password field",
                ),
            ),
            memoryCounts = MemoryCounts(
                memories = null, routines = 3,
                reminders = 2, pendingExpenses = 1,
            ),
            privacyRows = listOf(
                PrivacyStoreRow(
                    "Reminders (this phone)", 2, false, "on this phone",
                ),
                PrivacyStoreRow(
                    "Accessibility action log", 2, true, "can delete here",
                ),
            ),
        )

    // -- refresh / state -------------------------------------------------

    @Test
    fun `refresh loads snapshot into state`() {
        val vm = DashboardViewModel(FakeSource(snapshotWithLog()))
        vm.refresh()
        assertEquals(AssistantStatus.CONNECTED, vm.state.status)
        assertEquals(TokenState.SAVED, vm.state.tokenState)
        assertTrue(vm.state.wakeWordOn)
        assertEquals(2, vm.state.recentActivity.size)
    }

    @Test
    fun `status text names the server when not connected`() {
        val state = DashboardState(
            status = AssistantStatus.NOT_CONNECTED,
            serverUrl = "http://127.0.0.1:8765",
        )
        assertTrue(DashboardFormat.statusText(state).contains("Not connected"))
        assertTrue(DashboardFormat.statusText(state).contains("127.0.0.1:8765"))
    }

    @Test
    fun `token text never claims the token value is shown`() {
        val saved = DashboardFormat.tokenText(
            DashboardState(tokenState = TokenState.SAVED),
        )
        assertTrue(saved.contains("never shown"))
        val missing = DashboardFormat.tokenText(
            DashboardState(tokenState = TokenState.MISSING),
        )
        assertTrue(missing.contains("not saved"))
    }

    // -- recent activity -------------------------------------------------

    @Test
    fun `activity lines cap at eight and mark refusals`() {
        val entries = (1..10).map { entry(action = "CLICK", target = "0/$it") }
        val lines = DashboardFormat.activityLines(entries)
        assertEquals(DashboardFormat.MAX_ACTIVITY_SHOWN, lines.size)
        val refused = DashboardFormat.activityLines(
            listOf(entry(allowed = false, reason = "password field")),
        )
        assertTrue(refused.single().contains("refused"))
        assertTrue(refused.single().contains("password field"))
    }

    @Test
    fun `activity lines say so when the log is empty`() {
        assertEquals(
            listOf("No activity recorded yet."),
            DashboardFormat.activityLines(emptyList()),
        )
    }

    @Test
    fun `filter matches action target and package case-insensitively`() {
        val entries = listOf(
            entry(action = "CLICK", packageName = "com.example.app"),
            entry(action = "SCROLL", packageName = "com.other.app"),
        )
        assertEquals(1, DashboardFormat.filterActivity(entries, "scroll").size)
        assertEquals(
            1,
            DashboardFormat.filterActivity(entries, "EXAMPLE").size,
        )
        assertEquals(2, DashboardFormat.filterActivity(entries, "  ").size)
        assertEquals(
            0,
            DashboardFormat.filterActivity(entries, "no-such-action").size,
        )
    }

    // -- memory / privacy counts ------------------------------------------

    @Test
    fun `memory total is null when nothing is known`() {
        assertNull(DashboardFormat.memoryTotal(MemoryCounts()))
        assertTrue(
            DashboardFormat.memoryText(MemoryCounts())
                .contains("not available yet"),
        )
    }

    @Test
    fun `memory total sums only the known counts`() {
        val counts = MemoryCounts(
            memories = null, routines = 3,
            reminders = 2, pendingExpenses = 1,
        )
        assertEquals(6, DashboardFormat.memoryTotal(counts))
    }

    @Test
    fun `privacy total sums known rows and lists deletable stores`() {
        val rows = snapshotWithLog().privacyRows
        assertEquals(4, DashboardFormat.privacyTotal(rows))
        assertEquals(
            listOf("Accessibility action log"),
            DashboardFormat.deletableStores(rows),
        )
    }

    // -- clear-log confirmation gate --------------------------------------

    @Test
    fun `request then confirm clears the log and refreshes`() {
        val source = FakeSource(snapshotWithLog())
        val vm = DashboardViewModel(source)
        vm.refresh()
        assertTrue(vm.requestClearActionLog())
        assertTrue(vm.clearConfirmationPending)
        assertTrue(vm.confirmClearActionLog())
        assertEquals(1, source.clearCalls)
        assertTrue(vm.state.recentActivity.isEmpty())
        assertFalse(vm.clearConfirmationPending)
    }

    @Test
    fun `confirm without a request deletes nothing`() {
        val source = FakeSource(snapshotWithLog())
        val vm = DashboardViewModel(source)
        vm.refresh()
        assertFalse(vm.confirmClearActionLog())
        assertEquals(0, source.clearCalls)
        assertEquals(2, vm.state.recentActivity.size)
    }

    @Test
    fun `request on an empty log arms nothing`() {
        val source = FakeSource(
            DashboardViewModel.DashboardSnapshot(recentActivity = emptyList()),
        )
        val vm = DashboardViewModel(source)
        vm.refresh()
        assertFalse(vm.requestClearActionLog())
        assertFalse(vm.clearConfirmationPending)
    }

    @Test
    fun `cancel disarms the delete without clearing`() {
        val source = FakeSource(snapshotWithLog())
        val vm = DashboardViewModel(source)
        vm.refresh()
        assertTrue(vm.requestClearActionLog())
        vm.cancelClearActionLog()
        assertFalse(vm.clearConfirmationPending)
        assertFalse(vm.confirmClearActionLog())
        assertEquals(0, source.clearCalls)
    }

    @Test
    fun `refresh disarms a pending delete`() {
        val source = FakeSource(snapshotWithLog())
        val vm = DashboardViewModel(source)
        vm.refresh()
        assertTrue(vm.requestClearActionLog())
        vm.refresh()
        assertFalse(vm.clearConfirmationPending)
        assertFalse(vm.confirmClearActionLog())
        assertEquals(0, source.clearCalls)
    }
}
