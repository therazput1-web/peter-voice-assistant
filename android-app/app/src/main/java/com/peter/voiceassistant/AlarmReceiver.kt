package com.peter.voiceassistant

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * Fires when an AlarmManager alarm goes off (v3.7.0, B6).
 *
 * The job is small on purpose: post the reminder notification and
 * maintain the store. One-shot alarms are removed; recurring alarms
 * are re-scheduled for their next day. No TTS here — a receiver has
 * no UI, and speaking from the background would surprise the user;
 * the notification opens Peter when tapped.
 */
class AlarmReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val id = intent.getLongExtra(AlarmScheduler.EXTRA_ALARM_ID, -1L)
        val text = intent.getStringExtra(AlarmScheduler.EXTRA_ALARM_TEXT)
            ?: "Reminder"
        PeterNotifications.createChannels(context)
        if (intent.getBooleanExtra(NudgeScheduler.EXTRA_NUDGE, false)) {
            // Routine nudge (v3.8.0, APK v3): same alarm machinery,
            // but a nudge on the nudges channel — not a reminder —
            // and re-scheduled through NudgeScheduler so the next
            // firing keeps the nudge flag.
            PeterNotifications.postNudge(context, text)
            val store = AlarmStore(context)
            val alarm = store.all().firstOrNull { it.id == id }
            if (alarm != null) NudgeScheduler.rescheduleAfterFire(context, alarm)
            return
        }
        PeterNotifications.postReminder(
            context, id.toInt(), "Peter reminder", text
        )
        val store = AlarmStore(context)
        val alarm = store.all().firstOrNull { it.id == id }
        if (alarm == null) return
        if (alarm.recurringDays.isEmpty()) {
            store.remove(id)
        } else {
            AlarmScheduler.schedule(
                context,
                alarm.copy(triggerAtMillis = AlarmScheduler.nextOccurrence(alarm))
            )
        }
    }
}
