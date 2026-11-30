package com.peter.voiceassistant.accessibility

/**
 * Pure-Kotlin policy gate for Peter's Accessibility Service
 * (PETER 4.0, Phase 5 prep — tracker items 1D.1, 3D.21–3D.28).
 *
 * Deliberately free of Android imports so the rules can be unit-tested
 * on the JVM without a device or Robolectric. The service
 * ([PeterAccessibilityService]) must call [decide] before performing
 * ANY node or global action, and must log the decision either way.
 *
 * Design rules (non-negotiable):
 * - Fail closed: anything not explicitly allowed is refused.
 * - Nothing is allowed by default: every action type starts DISABLED
 *   and is only enabled by an explicit per-action opt-in the user
 *   toggles in the app (Phase 5 settings UI — not built yet).
 * - Password fields are never acted on, and payment screens are never
 *   acted on (except GLOBAL_BACK, which only leaves the screen).
 * - No field content is ever read for the policy: the caller passes
 *   only labels/hints, never typed text or passwords.
 */
enum class AccessibilityActionType {
    CLICK,
    SCROLL_FORWARD,
    SCROLL_BACKWARD,
    TYPE_TEXT,
    GLOBAL_BACK,
    GLOBAL_HOME,
    SCREENSHOT,
}

/**
 * What the service knows about the action's target. Deliberately
 * minimal: no node text content, no typed values, no screenshots.
 * [label] is a UI label / hint (button text, content description),
 * used ONLY for the payment-screen heuristic — never logged verbatim.
 */
data class ActionTarget(
    val packageName: String,
    val className: String?,
    /** True when the target node reports isPassword() or a password input type. */
    val isPasswordField: Boolean,
    /** True when the target node is an editable text field. */
    val isEditable: Boolean,
    /** Short UI label / hint of the target node, if any. May be null. */
    val label: String?,
    /** True when the active window looks like a payment / checkout screen. */
    val isPaymentScreen: Boolean,
)

data class PolicyDecision(val allowed: Boolean, val reason: String) {
    companion object {
        fun allow(reason: String) = PolicyDecision(true, reason)
        fun deny(reason: String) = PolicyDecision(false, reason)
    }
}

object AccessibilityPolicy {

    /**
     * Words that mark a screen (or a button on it) as payment-related.
     * This is a heuristic, not a guarantee: a payment screen that uses
     * none of these words will NOT be caught by it, which is why the
     * service ALSO refuses TYPE_TEXT into any password/PIN field and
     * why consequential actions (pay/confirm/submit) must never be
     * driven through accessibility at all — see docs/android/
     * accessibility-design.md. When in doubt the service refuses.
     */
    val PAYMENT_KEYWORDS = listOf(
        "pay", "payment", "upi", "pin", "otp", "cvv",
        "confirm payment", "proceed to pay", "card number",
        "net banking", "netbanking", "wallet", "expiry",
        "enter pin", "verify payment",
    )

    /** Case-insensitive substring match on a UI label. Null/blank never matches. */
    fun looksLikePayment(label: String?): Boolean {
        if (label.isNullOrBlank()) return false
        val lower = label.lowercase()
        return PAYMENT_KEYWORDS.any { lower.contains(it) }
    }

    /**
     * The single gate for every accessibility action. Checks, in order:
     * 1. service connected, 2. action type explicitly enabled by the
     *    user, 3. password-field refusal, 4. payment-screen refusal,
     *    5. TYPE_TEXT only into editable fields.
     */
    fun decide(
        action: AccessibilityActionType,
        target: ActionTarget,
        enabledActions: Set<AccessibilityActionType>,
        serviceConnected: Boolean,
    ): PolicyDecision {
        if (!serviceConnected) {
            return PolicyDecision.deny("Accessibility service is not connected")
        }
        if (action !in enabledActions) {
            return PolicyDecision.deny(
                "Action $action is not enabled — user has not opted in to it"
            )
        }
        if (target.isPasswordField) {
            return PolicyDecision.deny(
                "Refused: target is a password field — Peter never acts on password fields"
            )
        }
        if (target.isPaymentScreen) {
            // Leaving a payment screen is always safe; doing anything
            // on one is not.
            if (action == AccessibilityActionType.GLOBAL_BACK) {
                return PolicyDecision.allow("GLOBAL_BACK off a payment screen is safe")
            }
            return PolicyDecision.deny(
                "Refused: active window looks like a payment screen — " +
                    "Peter never acts on payment screens"
            )
        }
        if (action == AccessibilityActionType.TYPE_TEXT && !target.isEditable) {
            return PolicyDecision.deny(
                "Refused: TYPE_TEXT needs an editable text field"
            )
        }
        return PolicyDecision.allow("Allowed: $action on ${target.packageName}")
    }
}
