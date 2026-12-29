package com.peter.voiceassistant

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build

/**
 * Notification channels + builders for Peter APK v2 (v3.7.0, B6).
 *
 * Three channels, one per kind of thing Peter tells you about when
 * the app is not open:
 * - reminders: alarms and reminders that fire on time (high importance)
 * - nudges: proactive nudges from the timetable / deadlines (default)
 * - battery: low-battery alerts (default)
 *
 * The foreground-service "Peter is listening" notification is built
 * here too, so the channel set lives in one place. Posting a
 * notification needs POST_NOTIFICATIONS on Android 13+ — callers
 * must check the permission first; these helpers do not request it.
 * (On Android 12 and below the permission does not exist and posting
 * just works.)
 */
object PeterNotifications {

    const val CHANNEL_REMINDERS = "peter_reminders"
    const val CHANNEL_NUDGES = "peter_nudges"
    const val CHANNEL_BATTERY = "peter_battery"
    const val CHANNEL_LISTENING = "peter_listening"

    const val NOTIF_REMINDER_BASE = 1000
    const val NOTIF_NUDGE = 2000
    const val NOTIF_BATTERY_LOW = 3000
    const val NOTIF_LISTENING = 4000
    const val NOTIF_OVERLAY = 4001
    const val NOTIF_SMS_REVIEW = 5000

    /** Create all channels. Safe to call on every app start. */
    fun createChannels(context: Context) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O) return
        val manager =
            context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        val channels = listOf(
            NotificationChannel(
                CHANNEL_REMINDERS,
                "Reminders and alarms",
                NotificationManager.IMPORTANCE_HIGH
            ).apply {
                description = "Alarms and reminders Peter fires on time, even when the app is closed."
            },
            NotificationChannel(
                CHANNEL_NUDGES,
                "Nudges",
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply {
                description = "Proactive nudges about classes, deadlines and your routine."
            },
            NotificationChannel(
                CHANNEL_BATTERY,
                "Battery alerts",
                NotificationManager.IMPORTANCE_DEFAULT
            ).apply {
                description = "Low-battery alerts, and when Peter stops listening to save battery."
            },
            NotificationChannel(
                CHANNEL_LISTENING,
                "Listening",
                NotificationManager.IMPORTANCE_LOW
            ).apply {
                description = "Shows while Peter is listening for \"Hey Peter\"."
                // A persistent low-importance channel: visible, not noisy.
                setShowBadge(false)
            }
        )
        channels.forEach { manager.createNotificationChannel(it) }
    }

    private fun openAppIntent(context: Context): PendingIntent {
        val intent = Intent(context, MainActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
        }
        return PendingIntent.getActivity(
            context, 0, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
    }

    fun reminderNotification(
        context: Context, title: String, text: String
    ): Notification {
        return Notification.Builder(context, CHANNEL_REMINDERS)
            .setContentTitle(title)
            .setContentText(text)
            .setSmallIcon(android.R.drawable.ic_lock_idle_alarm)
            .setContentIntent(openAppIntent(context))
            .setAutoCancel(true)
            .build()
    }

    fun nudgeNotification(context: Context, text: String): Notification {
        return Notification.Builder(context, CHANNEL_NUDGES)
            .setContentTitle("Peter")
            .setContentText(text)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentIntent(openAppIntent(context))
            .setAutoCancel(true)
            .build()
    }

    fun lowBatteryNotification(context: Context, percent: Int): Notification {
        // ACTION_BATTERY_LOW fires around 15% (system-defined); the
        // text says what Peter did, not a threshold the broadcast
        // does not use — the old wording named one wrongly. When the
        // level could not be read (-1) the title says so by omitting
        // the number instead of printing "-1%".
        val title = if (percent >= 0) "Battery low — $percent%" else "Battery low"
        return Notification.Builder(context, CHANNEL_BATTERY)
            .setContentTitle(title)
            .setContentText(
                "Peter stopped listening for \"Hey Peter\" to save battery. " +
                    "Turn it on again from the app when the phone is charging."
            )
            .setSmallIcon(android.R.drawable.ic_dialog_alert)
            .setContentIntent(openAppIntent(context))
            .setAutoCancel(true)
            .build()
    }

    /** The persistent foreground-service notification. */
    fun listeningNotification(context: Context, detail: String): Notification {
        return Notification.Builder(context, CHANNEL_LISTENING)
            .setContentTitle("Peter is listening")
            .setContentText(detail)
            .setSmallIcon(android.R.drawable.ic_btn_speak_now)
            .setContentIntent(openAppIntent(context))
            .setOngoing(true)
            .build()
    }

    fun postReminder(context: Context, id: Int, title: String, text: String) {
        val manager =
            context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.notify(NOTIF_REMINDER_BASE + id, reminderNotification(context, title, text))
    }

    fun postNudge(context: Context, text: String) {
        val manager =
            context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.notify(NOTIF_NUDGE, nudgeNotification(context, text))
    }

    fun postLowBattery(context: Context, percent: Int) {
        val manager =
            context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.notify(NOTIF_BATTERY_LOW, lowBatteryNotification(context, percent))
    }

    /** Clear a stale low-battery notice once the phone is fine again. */
    fun cancelLowBattery(context: Context) {
        val manager =
            context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.cancel(NOTIF_BATTERY_LOW)
    }

    /** A bank SMS arrived and is waiting for review (never auto-saved). */
    fun postSmsReview(context: Context, summary: String) {
        val intent = Intent(context, SmsReviewActivity::class.java).apply {
            flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
        }
        val pending = PendingIntent.getActivity(
            context, 1, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
        val notification = Notification.Builder(context, CHANNEL_REMINDERS)
            .setContentTitle("Expense to review")
            .setContentText(summary)
            .setSmallIcon(android.R.drawable.ic_dialog_info)
            .setContentIntent(pending)
            .setAutoCancel(true)
            .build()
        val manager =
            context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager
        manager.notify(NOTIF_SMS_REVIEW, notification)
    }
}
