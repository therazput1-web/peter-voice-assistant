package com.peter.voiceassistant.notifications

/**
 * Pure-Kotlin policy gate for Peter's notification reading
 * (PETER 4.1, P5 — tracker 111: opt-in notification reading).
 *
 * Deliberately free of Android imports so the rules can be
 * unit-tested on the JVM without a device or Robolectric, exactly
 * like [com.peter.voiceassistant.accessibility.AccessibilityPolicy].
 * The listener ([PeterNotificationListenerService]) must call
 * [decide] before storing ANY notification, and must drop
 * anything that [looksLikeOtp] — the same rule the SMS receiver
 * already follows: OTPs and personal codes are never shown or
 * stored.
 *
 * Design rules (non-negotiable):
 * - Fail closed: anything not explicitly allowed is refused.
 * - Nothing is allowed by default: the master switch starts OFF
 *   and every app starts OFF; the user opts in per app in the
 *   app's notification settings, and must ALSO enable the
 *   listener in system Settings → Notification access (only the
 *   user can flip that switch — the app cannot enable its own
 *   listener).
 * - Peter's own notifications are never captured (no feedback
 *   loop): the app's own package is refused even if listed.
 * - Content stays on-device: the store is the phone's own
 *   SharedPreferences ([NotificationStore]). Nothing is sent
 *   anywhere; the cross-device sync (tracker 123) is a separate,
 *   explicitly-paired channel and does not read this store
 *   unless the user asks for it.
 */
data class NotificationPolicyDecision(val allowed: Boolean, val reason: String) {
    companion object {
        fun allow(reason: String) = NotificationPolicyDecision(true, reason)
        fun deny(reason: String) = NotificationPolicyDecision(false, reason)
    }
}

object NotificationPolicy {

    /** Peter's own package — never captured, even if listed. */
    const val OWN_PACKAGE = "com.peter.voiceassistant"

    /** Words that mark a message as a one-time code, not a notification to keep. */
    val OTP_KEYWORDS = listOf(
        "otp", "one-time", "one time", "verification code",
        "verification-code", "login code", "sign-in code", "auth code",
    )

    /**
     * True when the title/text looks like a one-time code: a 4–8
     * digit run next to a code keyword. This is a heuristic, not a
     * guarantee — a code phrased with none of these words will NOT
     * be caught, which is why the allowlist is per-app and starts
     * empty: only opt in apps whose notifications you are happy
     * for Peter to see.
     */
    fun looksLikeOtp(title: String?, text: String?): Boolean {
        val combined = listOfNotNull(title, text).joinToString(" ").lowercase()
        if (combined.isBlank()) return false
        if (OTP_KEYWORDS.none { combined.contains(it) }) return false
        return Regex("\\b\\d{4,8}\\b").containsMatchIn(combined)
    }

    /**
     * The single gate for every captured notification. Checks, in
     * order: 1. listener switched on in system Settings, 2. master
     * opt-in on in the app, 3. this app explicitly allowed,
     * 4. not Peter's own package.
     */
    fun decide(
        packageName: String,
        listenerEnabled: Boolean,
        masterEnabled: Boolean,
        allowedPackages: Set<String>,
    ): NotificationPolicyDecision {
        if (!listenerEnabled) {
            return NotificationPolicyDecision.deny(
                "Notification listener is not enabled in system Settings"
            )
        }
        if (!masterEnabled) {
            return NotificationPolicyDecision.deny(
                "Notification reading is not enabled — user has not opted in"
            )
        }
        if (packageName == OWN_PACKAGE) {
            return NotificationPolicyDecision.deny(
                "Refused: Peter never captures his own notifications"
            )
        }
        if (packageName !in allowedPackages) {
            return NotificationPolicyDecision.deny(
                "App $packageName is not allowed — user has not opted it in"
            )
        }
        return NotificationPolicyDecision.allow(
            "Allowed: $packageName is opted in"
        )
    }
}
