package com.peter.voiceassistant.accessibility

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Unit tests for the Accessibility allow-list / refusal logic
 * (PETER 4.0, Phase 5 prep — tracker 1D.1).
 *
 * NOTE — not yet runnable in this repo: the app module has no test
 * dependency, so these tests need
 * `testImplementation("junit:junit:4.13.2")` added to
 * android-app/app/build.gradle.kts (Phase 5) before `./gradlew
 * :app:testDebugUnitTest` can run them. The same rules are verified
 * in this VM by a standalone kotlinc run of AccessibilityPolicy.kt
 * (see docs/android/accessibility-design.md §6) — the tests below
 * mirror those checks so the Gradle run covers them once wired up.
 * Nothing here touches Android framework classes on purpose.
 */
class AccessibilityPolicyTest {

    private fun target(
        isPassword: Boolean = false,
        isEditable: Boolean = false,
        isPayment: Boolean = false,
        label: String? = null,
    ) = ActionTarget(
        packageName = "com.example.app",
        className = "android.widget.Button",
        isPasswordField = isPassword,
        isEditable = isEditable,
        label = label,
        isPaymentScreen = isPayment,
    )

    private val allEnabled = AccessibilityActionType.values().toSet()

    @Test
    fun `click allowed when enabled and target is ordinary`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.CLICK, target(), allEnabled, serviceConnected = true,
        )
        assertTrue(decision.allowed)
    }

    @Test
    fun `everything refused when service not connected`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.CLICK, target(), allEnabled, serviceConnected = false,
        )
        assertFalse(decision.allowed)
    }

    @Test
    fun `action refused when user has not enabled that action type`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.CLICK, target(), emptySet(), serviceConnected = true,
        )
        assertFalse(decision.allowed)
    }

    @Test
    fun `click on password field refused even when enabled`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.CLICK, target(isPassword = true),
            allEnabled, serviceConnected = true,
        )
        assertFalse(decision.allowed)
    }

    @Test
    fun `typing into password field refused`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.TYPE_TEXT,
            target(isPassword = true, isEditable = true),
            allEnabled, serviceConnected = true,
        )
        assertFalse(decision.allowed)
    }

    @Test
    fun `typing into editable non-password field allowed`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.TYPE_TEXT,
            target(isEditable = true), allEnabled, serviceConnected = true,
        )
        assertTrue(decision.allowed)
    }

    @Test
    fun `typing into non-editable field refused`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.TYPE_TEXT, target(),
            allEnabled, serviceConnected = true,
        )
        assertFalse(decision.allowed)
    }

    @Test
    fun `click on payment screen refused`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.CLICK, target(isPayment = true),
            allEnabled, serviceConnected = true,
        )
        assertFalse(decision.allowed)
    }

    @Test
    fun `screenshot on payment screen refused`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.SCREENSHOT, target(isPayment = true),
            allEnabled, serviceConnected = true,
        )
        assertFalse(decision.allowed)
    }

    @Test
    fun `going back off a payment screen is allowed`() {
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.GLOBAL_BACK, target(isPayment = true),
            allEnabled, serviceConnected = true,
        )
        assertTrue(decision.allowed)
    }

    @Test
    fun `payment keyword heuristic matches and ignores blank labels`() {
        assertTrue(AccessibilityPolicy.looksLikePayment("Confirm Payment"))
        assertTrue(AccessibilityPolicy.looksLikePayment("Enter UPI PIN"))
        assertFalse(AccessibilityPolicy.looksLikePayment("Search songs"))
        assertFalse(AccessibilityPolicy.looksLikePayment(null))
        assertFalse(AccessibilityPolicy.looksLikePayment("  "))
    }
}
