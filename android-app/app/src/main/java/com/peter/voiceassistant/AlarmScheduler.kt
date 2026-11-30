package com.peter.voiceassistant

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.os.Build
import java.util.Calendar

/**
 * Schedules Peter's alarms with AlarmManager (v3.7.0, B6).
 *
 * Exact alarms are what make a reminder fire on time under Doze:
 * [AlarmManager.setExactAndAllowWhileIdle]. On Android 12+ that needs
 * SCHEDULE_EXACT_ALARM, which the user can revoke in Settings — so
 * [schedule] checks [AlarmManager.canScheduleExactAlarms] first and,
 * when exact alarms are unavailable, falls back to the inexact
 * [AlarmManager.setAndAllowWhileIdle] and says so in the result.
 * A reminder that fires late is better than a crash, and the app
 * must never pretend an inexact alarm is exact.
 *
 * One-shot alarms fire once and are removed from the store by
 * [AlarmReceiver]. Recurring alarms are re-scheduled by the receiver
 * for their next day.
 */
object AlarmScheduler {

    /** Outcome of a schedule attempt — the UI shows this honestly. */
    enum class Result { EXACT, INEXACT_FALLBACK }

    const val EXTRA_ALARM_ID = "peter_alarm_id"
    const val EXTRA_ALARM_TEXT = "peter_alarm_text"

    fun alarmIntent(context: Context, alarm: PeterAlarm): PendingIntent {
        val intent = Intent(context, AlarmReceiver::class.java).apply {
            putExtra(EXTRA_ALARM_ID, alarm.id)
            putExtra(EXTRA_ALARM_TEXT, alarm.text)
        }
        return PendingIntent.getBroadcast(
            context, alarm.requestCode, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
    }

    fun canScheduleExact(context: Context): Boolean {
        val manager = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            manager.canScheduleExactAlarms()
        } else {
            true
        }
    }

    /**
     * Store the alarm and schedule it. Returns EXACT when an exact
     * alarm was set, INEXACT_FALLBACK when exact alarms are revoked
     * or unavailable (the alarm is still set, inexactly).
     */
    fun schedule(context: Context, alarm: PeterAlarm): Result {
        AlarmStore(context).add(alarm)
        val manager = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        val pending = alarmIntent(context, alarm)
        return if (canScheduleExact(context)) {
            manager.setExactAndAllowWhileIdle(
                AlarmManager.RTC_WAKEUP, alarm.triggerAtMillis, pending
            )
            Result.EXACT
        } else {
            manager.setAndAllowWhileIdle(
                AlarmManager.RTC_WAKEUP, alarm.triggerAtMillis, pending
            )
            Result.INEXACT_FALLBACK
        }
    }

    fun cancel(context: Context, alarm: PeterAlarm) {
        val manager = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        manager.cancel(alarmIntent(context, alarm))
        AlarmStore(context).remove(alarm.id)
    }

    /** Re-register every stored alarm (used after a reboot). */
    fun rescheduleAll(context: Context): Int {
        val store = AlarmStore(context)
        var count = 0
        val now = System.currentTimeMillis()
        for (alarm in store.all()) {
            if (alarm.recurringDays.isEmpty() && alarm.triggerAtMillis <= now) {
                // A one-shot alarm whose time passed while the phone
                // was off: drop it, do not fire it late out of nowhere.
                store.remove(alarm.id)
                continue
            }
            val next = if (alarm.recurringDays.isEmpty()) {
                alarm
            } else {
                alarm.copy(triggerAtMillis = nextOccurrence(alarm))
            }
            if (NudgeScheduler.isNudgeAlarm(next)) {
                // Routine nudge (v3.8.0): re-register through
                // NudgeScheduler so the firing keeps the nudge flag —
                // the plain alarm intent would fire it as a reminder.
                NudgeScheduler.schedule(context, next)
            } else {
                schedule(context, next)
            }
            count++
        }
        return count
    }

    /**
     * Next wall-clock time for a recurring alarm: the next day in
     * [alarm.recurringDays] at the alarm's time-of-day, strictly in
     * the future. Pure date arithmetic — no Android calls — so the
     * logic is testable without a device.
     */
    fun nextOccurrence(alarm: PeterAlarm, nowMillis: Long = System.currentTimeMillis()): Long {
        val base = Calendar.getInstance().apply { timeInMillis = alarm.triggerAtMillis }
        val hour = base.get(Calendar.HOUR_OF_DAY)
        val minute = base.get(Calendar.MINUTE)
        val now = Calendar.getInstance().apply { timeInMillis = nowMillis }
        for (offset in 0..7) {
            val candidate = (now.clone() as Calendar).apply {
                add(Calendar.DAY_OF_YEAR, offset)
                set(Calendar.HOUR_OF_DAY, hour)
                set(Calendar.MINUTE, minute)
                set(Calendar.SECOND, 0)
                set(Calendar.MILLISECOND, 0)
            }
            if (alarm.recurringDays.contains(candidate.get(Calendar.DAY_OF_WEEK)) &&
                candidate.timeInMillis > nowMillis
            ) {
                return candidate.timeInMillis
            }
        }
        // No matching day in the next week (cannot happen when the
        // set is non-empty): fall back to +24h at the same time.
        return base.apply { add(Calendar.DAY_OF_YEAR, 1) }.timeInMillis
    }
}
