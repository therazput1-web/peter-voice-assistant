package com.peter.voiceassistant

import android.app.AlarmManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent

/**
 * Schedules routine-nudge alarms with AlarmManager (v3.8.0, APK v3).
 *
 * One alarm per learned pattern: a weekly recurring PeterAlarm that
 * fires 5 minutes before the pattern hour, posts a nudge on the
 * nudges channel, and re-schedules itself for next week. The alarms
 * ride the existing AlarmReceiver — no new receiver, no manifest
 * change — distinguished by the [EXTRA_NUDGE] flag on the intent.
 * (PendingIntent identity ignores extras, so cancelling through
 * AlarmScheduler's plain intent still matches; the flag only tells
 * the receiver which notification to post.)
 *
 * Nudges are deliberately INEXACT (setAndAllowWhileIdle): a routine
 * nudge is "around 7 am", not a timer — it must not need the exact
 * alarm permission, and a few minutes' drift under Doze is fine.
 * They survive a reboot because they live in AlarmStore and
 * BootReceiver re-registers every stored alarm (see
 * AlarmScheduler.rescheduleAll, which routes nudge alarms back
 * here so the flag is not lost).
 */
object NudgeScheduler {

    /** Intent extra marking an AlarmReceiver firing as a nudge. */
    const val EXTRA_NUDGE = "peter_nudge"

    fun isNudgeAlarm(alarm: PeterAlarm): Boolean =
        RoutinePatterns.isNudgeAlarmId(alarm.id)

    /** The weekly alarm for one pattern, firing 5 min before its hour. */
    fun alarmFor(
        pattern: RoutinePattern,
        index: Int,
        nowMillis: Long = System.currentTimeMillis()
    ): PeterAlarm = PeterAlarm(
        id = RoutinePatterns.alarmId(index),
        triggerAtMillis = RoutinePatterns.nextTriggerMillis(pattern, nowMillis),
        text = RoutinePatterns.nudgeText(pattern),
        recurringDays = setOf(pattern.weekday)
    )

    fun nudgeIntent(context: Context, alarm: PeterAlarm): PendingIntent {
        val intent = Intent(context, AlarmReceiver::class.java).apply {
            putExtra(AlarmScheduler.EXTRA_ALARM_ID, alarm.id)
            putExtra(AlarmScheduler.EXTRA_ALARM_TEXT, alarm.text)
            putExtra(EXTRA_NUDGE, true)
        }
        return PendingIntent.getBroadcast(
            context, alarm.requestCode, intent,
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE
        )
    }

    /** Store the alarm and set it (inexact — nudges are "around" time). */
    fun schedule(context: Context, alarm: PeterAlarm) {
        AlarmStore(context).add(alarm)
        val manager = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        manager.setAndAllowWhileIdle(
            AlarmManager.RTC_WAKEUP, alarm.triggerAtMillis,
            nudgeIntent(context, alarm)
        )
    }

    fun cancel(context: Context, alarm: PeterAlarm) {
        val manager = context.getSystemService(Context.ALARM_SERVICE) as AlarmManager
        manager.cancel(nudgeIntent(context, alarm))
        AlarmStore(context).remove(alarm.id)
    }

    /** After a nudge fires, schedule its next weekly occurrence. */
    fun rescheduleAfterFire(context: Context, alarm: PeterAlarm) {
        schedule(
            context,
            alarm.copy(triggerAtMillis = AlarmScheduler.nextOccurrence(alarm))
        )
    }

    /**
     * Replace the scheduled nudges with the freshly synced patterns
     * and remember the new set. Returns how many nudges are now
     * scheduled. New alarms are scheduled BEFORE the stale ones are
     * cancelled, so a sync interrupted halfway leaves the new
     * nudges in place instead of leaving the user with none.
     */
    fun sync(
        context: Context,
        patterns: List<RoutinePattern>,
        nowMillis: Long = System.currentTimeMillis()
    ): Int {
        val store = NudgeStore(context)
        val old = store.load()
        for ((index, pattern) in patterns.withIndex()) {
            schedule(context, alarmFor(pattern, index, nowMillis))
        }
        // Stale tail: old patterns beyond the new list's length.
        // (Indices below the new length were overwritten in place
        // by the schedules above — same deterministic id.)
        for (index in patterns.size until old.size) {
            cancel(context, alarmFor(old[index], index, nowMillis))
        }
        store.save(patterns)
        return patterns.size
    }
}
