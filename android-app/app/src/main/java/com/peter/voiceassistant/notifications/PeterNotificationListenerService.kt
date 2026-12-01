package com.peter.voiceassistant.notifications

import android.app.Notification
import android.content.Context
import android.content.Intent
import android.provider.Settings
import android.service.notification.NotificationListenerService
import android.service.notification.StatusBarNotification

/**
 * Peter's NotificationListenerService (PETER 4.1, P5 — tracker
 * 111: opt-in notification reading).
 *
 * Declared in AndroidManifest.xml with
 * `android:permission="android.permission.BIND_NOTIFICATION_LISTENER_SERVICE"`.
 * The service does nothing until the user enables it in system
 * Settings → Notification access → Peter (only the user can flip
 * that switch — the app cannot enable its own listener), AND
 * switches the master opt-in on in the app's notification
 * settings, AND opts in each app separately. Every app starts
 * OFF; a notification from an app that is not opted in is
 * dropped, never stored.
 *
 * What it does (when all three gates pass):
 * - [onNotificationPosted]: stores the app, a short title and a
 *   short text in [NotificationStore] — the phone's local store.
 *   Ongoing notifications (music players, navigation) are
 *   skipped: they are status, not messages. One-time codes are
 *   dropped by [NotificationPolicy.looksLikeOtp].
 * - [onNotificationRemoved]: marks the stored entry removed, so
 *   the store mirrors what is still showing.
 *
 * What it NEVER does:
 * - Capture from an app the user has not opted in, or when the
 *   master switch is off.
 * - Capture Peter's own notifications (no feedback loop).
 * - Store OTPs / verification codes, full notification bodies,
 *   or attachments.
 * - Send anything off-device: the store is on the phone. The
 *   cross-device sync (tracker 123) is a separate,
 *   explicitly-paired channel — not built here.
 *
 * Honest limits (same as the rest of this app):
 * - NOT verified on a real phone. The APK has never run on a
 *   real device; Gradle does not build in this VM. This code is
 *   written and reviewed, not device-tested — the tracker row
 *   stays PARTIAL for exactly that reason.
 * - The OTP heuristic is a heuristic: a code phrased with none
 *   of its keywords will not be caught, which is why the
 *   allowlist is per-app and starts empty.
 */
class PeterNotificationListenerService : NotificationListenerService() {

    companion object {
        const val PREFS = "peter_notifications"
        const val KEY_MASTER_ENABLED = "master_enabled"
        const val KEY_ALLOWED_PACKAGES = "allowed_packages"
        const val KEY_LAST_CONNECTED = "last_connected_millis"

        /** True when the user has this listener switched on in system Settings. */
        fun isEnabled(context: Context): Boolean {
            val enabled = Settings.Secure.getString(
                context.contentResolver,
                "enabled_notification_listeners",
            ) ?: return false
            return enabled.split(":").any {
                it.endsWith("/.notifications.PeterNotificationListenerService") ||
                    it.endsWith("/com.peter.voiceassistant.notifications.PeterNotificationListenerService")
            }
        }

        /** The master opt-in: false by default, flipped in the app's settings. */
        fun isMasterEnabled(context: Context): Boolean {
            val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            return prefs.getBoolean(KEY_MASTER_ENABLED, false)
        }

        fun setMasterEnabled(context: Context, enabled: Boolean) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putBoolean(KEY_MASTER_ENABLED, enabled)
                .apply()
        }

        /** Packages the user has explicitly allowed (empty by default). */
        fun allowedPackages(context: Context): Set<String> {
            val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            return prefs.getStringSet(KEY_ALLOWED_PACKAGES, emptySet()) ?: emptySet()
        }

        fun setAllowedPackages(context: Context, packages: Set<String>) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putStringSet(KEY_ALLOWED_PACKAGES, packages)
                .apply()
        }

        /** When the listener last connected, or 0 when it never has. */
        fun lastConnectedMillis(context: Context): Long {
            val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            return prefs.getLong(KEY_LAST_CONNECTED, 0L)
        }

        /** Opens system Settings → Notification access, where the user enables Peter. */
        fun systemSettingsIntent(): Intent =
            Intent(Settings.ACTION_NOTIFICATION_LISTENER_SETTINGS)
    }

    override fun onListenerConnected() {
        super.onListenerConnected()
        applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .putLong(KEY_LAST_CONNECTED, System.currentTimeMillis())
            .apply()
    }

    override fun onNotificationPosted(sbn: StatusBarNotification?) {
        if (sbn == null) return
        // Ongoing notifications (music, navigation, downloads) are
        // status, not messages — skip them.
        if (sbn.isOngoing) return
        val packageName = sbn.packageName ?: return
        val decision = NotificationPolicy.decide(
            packageName = packageName,
            listenerEnabled = isEnabled(applicationContext),
            masterEnabled = isMasterEnabled(applicationContext),
            allowedPackages = allowedPackages(applicationContext),
        )
        if (!decision.allowed) return

        val extras = sbn.notification.extras
        val title = extras.getCharSequence(Notification.EXTRA_TITLE)
            ?.toString()?.trim()?.take(NotificationStore.MAX_TITLE_LENGTH) ?: ""
        val text = extras.getCharSequence(Notification.EXTRA_TEXT)
            ?.toString()?.trim()?.take(NotificationStore.MAX_TEXT_LENGTH) ?: ""
        if (title.isEmpty() && text.isEmpty()) return
        // OTPs / verification codes are never stored, even from an
        // opted-in app — same rule as the SMS receiver.
        if (NotificationPolicy.looksLikeOtp(title, text)) return

        NotificationStore(applicationContext).add(
            CapturedNotification(
                key = sbn.key,
                packageName = packageName,
                title = title,
                text = text,
                postedAtMillis = sbn.postTime,
            )
        )
    }

    override fun onNotificationRemoved(sbn: StatusBarNotification?) {
        if (sbn == null) return
        NotificationStore(applicationContext).markRemoved(sbn.key)
    }
}
