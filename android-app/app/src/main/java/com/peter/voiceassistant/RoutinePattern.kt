package com.peter.voiceassistant

import java.util.Calendar

/**
 * One routine pattern Peter learned on-device (v3.8.0, APK v3).
 *
 * Peter's Python side (peter/routine.py) counts which commands run
 * per hour-of-day and day-of-week and stores the top patterns in
 * routine_patterns.json — opt-in only ("learn my routine"). The APK
 * cannot read that file (it lives in Termux's home, outside this
 * app's sandbox), so it asks Peter for the patterns over the
 * dashboard instead: POST /command with
 * "what have you learned about my routine?" — the exact trigger of
 * the existing show_routine skill. Peter answers with the
 * format_patterns text, e.g.:
 *   "Here is what I have learned about your routine: weather in —
 *   Mondays, 7 am (5 times); news — Tuesdays, 9 pm (3 times)."
 * (The weekday/hour/count part is the same in every language —
 * format_patterns is language-independent — so this parser works
 * whatever language Peter answers in.)
 *
 * [parseReply] turns that text back into patterns; [nextTriggerMillis]
 * is the next time to nudge for a pattern (5 minutes before the
 * pattern hour, so the nudge arrives before the user would ask).
 * Everything here is pure date arithmetic — no Android classes —
 * so it is unit-tested on the JVM (tests/kotlin/RoutinePatternTest.kt).
 *
 * Nothing is invented: when Peter has no patterns the reply says so
 * ("routine_none") and parseReply returns an empty list — the app
 * then schedules nothing and says so, instead of guessing a routine.
 */
data class RoutinePattern(
    /** java.util.Calendar day-of-week (MONDAY..SUNDAY). */
    val weekday: Int,
    /** Hour of day, 0-23. */
    val hour: Int,
    /** The repeated intent, first two words ("weather in"). */
    val command: String,
    /** How many times Peter saw it in that slot. */
    val count: Int
)

object RoutinePatterns {

    /** The dashboard command that asks Peter for his patterns. */
    const val SYNC_COMMAND = "what have you learned about my routine?"

    /** Nudge this many minutes before the pattern hour. */
    const val NUDGE_LEAD_MINUTES = 5

    /** Base for deterministic nudge alarm ids (see [alarmId]). */
    const val NUDGE_ID_BASE = 9_000_000L

    private val WEEKDAYS = mapOf(
        "Monday" to Calendar.MONDAY,
        "Tuesday" to Calendar.TUESDAY,
        "Wednesday" to Calendar.WEDNESDAY,
        "Thursday" to Calendar.THURSDAY,
        "Friday" to Calendar.FRIDAY,
        "Saturday" to Calendar.SATURDAY,
        "Sunday" to Calendar.SUNDAY
    )

    /**
     * One "command — Weekdays, 7 am (5 times)" fragment from
     * format_patterns. The em-dash and the weekday/hour/count shape
     * are fixed by peter/routine.py; the surrounding sentence varies
     * by language and is ignored. The command group excludes ':' so
     * the reply's intro ("...about your routine: weather in — ...")
     * cannot be swallowed into the command, and excludes ';'/'—'
     * so one fragment cannot bleed into the next.
     */
    private val PATTERN_RE = Regex(
        "([^—:;]+?)\\s+—\\s+(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)s," +
            "\\s+(\\d{1,2})\\s*(am|pm)\\s*\\((\\d+)\\s+times\\)"
    )

    /** Parse Peter's reply into patterns; [] when he has none. */
    fun parseReply(reply: String): List<RoutinePattern> {
        val best = mutableMapOf<Triple<Int, Int, String>, RoutinePattern>()
        for (match in PATTERN_RE.findAll(reply)) {
            val command = match.groupValues[1].trim()
            val weekday = WEEKDAYS[match.groupValues[2]] ?: continue
            val hour12 = match.groupValues[3].toIntOrNull() ?: continue
            if (hour12 !in 1..12 || command.isEmpty()) continue
            val hour = when (match.groupValues[4]) {
                "am" -> if (hour12 == 12) 0 else hour12
                else -> if (hour12 == 12) 12 else hour12 + 12
            }
            val count = match.groupValues[5].toIntOrNull() ?: continue
            if (count < 1) continue
            val key = Triple(weekday, hour, command)
            val prev = best[key]
            if (prev == null || count > prev.count) {
                best[key] = RoutinePattern(weekday, hour, command, count)
            }
        }
        return best.values.sortedWith(
            compareBy({ it.weekday }, { it.hour }, { it.command })
        )
    }

    /**
     * Next nudge time for a pattern: the next (weekday, hour) slot,
     * minus [NUDGE_LEAD_MINUTES], strictly in the future. When
     * today's slot already passed, next week — never "now" and never
     * the past.
     */
    fun nextTriggerMillis(
        pattern: RoutinePattern,
        nowMillis: Long = System.currentTimeMillis()
    ): Long {
        val now = Calendar.getInstance().apply { timeInMillis = nowMillis }
        val daysAhead =
            (pattern.weekday - now.get(Calendar.DAY_OF_WEEK) + 7) % 7
        val candidate = (now.clone() as Calendar).apply {
            add(Calendar.DAY_OF_YEAR, daysAhead)
            set(Calendar.HOUR_OF_DAY, pattern.hour)
            set(Calendar.MINUTE, 0)
            set(Calendar.SECOND, 0)
            set(Calendar.MILLISECOND, 0)
            add(Calendar.MINUTE, -NUDGE_LEAD_MINUTES)
        }
        if (candidate.timeInMillis <= nowMillis) {
            candidate.add(Calendar.DAY_OF_YEAR, 7)
        }
        return candidate.timeInMillis
    }

    /**
     * Deterministic alarm id for a pattern: the same pattern list
     * always gives the same pattern the same id, so re-syncing
     * replaces the old alarm instead of stacking duplicates
     * (AlarmStore.add replaces by id, and PendingIntent
     * FLAG_UPDATE_CURRENT replaces the alarm). The id is the
     * pattern's index in the (sorted) synced list — NOT
     * weekday/hour, because two patterns can share a slot
     * ("weather in" and "news", both Mondays 7 am) and must not
     * overwrite each other.
     */
    fun alarmId(index: Int): Long = NUDGE_ID_BASE + index

    /** True when an alarm id belongs to a routine nudge. */
    fun isNudgeAlarmId(id: Long): Boolean =
        id in NUDGE_ID_BASE until NUDGE_ID_BASE + 10_000L

    /** The notification text for a pattern's nudge. */
    fun nudgeText(pattern: RoutinePattern): String =
        "You usually ask Peter about '${pattern.command}' around now — " +
            "tap to ask him."
}
