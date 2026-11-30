package com.peter.voiceassistant

import java.util.Calendar

/**
 * JVM tests for RoutinePatterns (pure Kotlin, no Android classes).
 *
 * Run: scripts/run_kotlin_tests.sh
 * The fixtures mirror peter/routine.py: format_patterns writes
 * "command — Weekdays, 7 am (5 times)" lines joined by "; ", and
 * the English reply wraps them in "Here is what I have learned
 * about your routine: ...". 30 Nov 2026 is a Monday (verified with
 * `date -d 2026-11-30`), 1 Dec 2026 a Tuesday.
 */
fun main() {
    var passed = 0
    var failed = 0
    fun check(name: String, cond: Boolean, detail: String = "") {
        if (cond) {
            passed++
            println("  [PASS] $name")
        } else {
            failed++
            println("  [FAIL] $name $detail")
        }
    }
    fun millis(year: Int, month: Int, day: Int, hour: Int, minute: Int): Long =
        Calendar.getInstance().apply {
            set(year, month, day, hour, minute, 0)
            set(Calendar.MILLISECOND, 0)
        }.timeInMillis
    fun cal(millis: Long): Calendar =
        Calendar.getInstance().apply { timeInMillis = millis }

    // -- parseReply: the English reply Peter actually sends ----------
    val english =
        "Here is what I have learned about your routine: " +
            "weather in — Mondays, 7 am (5 times); " +
            "news — weekdays, 9 pm (3 times)."
    // "weekdays" is not a real weekday name — the parser must skip it,
    // not invent a pattern.
    val parsed = RoutinePatterns.parseReply(english)
    check("parseReply finds the real pattern", parsed.size == 1, "got $parsed")
    check(
        "parseReply weekday/hour/command/count",
        parsed.firstOrNull() == RoutinePattern(Calendar.MONDAY, 7, "weather in", 5),
        "got ${parsed.firstOrNull()}"
    )

    // Hindi template, same pattern lines (format_patterns is fixed).
    val hindi =
        "आपकी रूटीन के बारे में मैंने यह सीखा है: " +
            "weather in — Mondays, 7 am (5 times)।"
    val parsedHindi = RoutinePatterns.parseReply(hindi)
    check(
        "parseReply works under the Hindi template",
        parsedHindi == parsed, "got $parsedHindi"
    )

    // Two patterns may share a slot — both must survive parsing.
    val sameSlot = RoutinePatterns.parseReply(
        "Here is what I have learned about your routine: " +
            "weather in — Mondays, 7 am (5 times); " +
            "news — Mondays, 7 am (3 times)."
    )
    check(
        "same-slot patterns both parse",
        sameSlot.map { it.command } == listOf("news", "weather in"),
        "got $sameSlot"
    )

    // 12 am / 12 pm edges.
    val edges = RoutinePatterns.parseReply(
        "midnight check — Tuesdays, 12 am (2 times); " +
            "lunch check — Tuesdays, 12 pm (4 times)"
    )
    check(
        "12 am is hour 0, 12 pm is hour 12",
        edges.map { it.hour } == listOf(0, 12), "got ${edges.map { it.hour }}"
    )

    // No patterns: the routine_none reply, and an empty reply.
    check(
        "parseReply is empty when Peter has no patterns",
        RoutinePatterns.parseReply(
            "I have not learned anything about your routine yet. " +
                "Say 'learn my routine' to turn it on."
        ).isEmpty()
    )
    check("parseReply is empty on an empty reply", RoutinePatterns.parseReply("").isEmpty())
    check(
        "parseReply ignores a broken fragment",
        RoutinePatterns.parseReply("weather in — Mondays, seven am (5 times)").isEmpty()
    )

    // -- nextTriggerMillis --------------------------------------------
    val monday0730 = millis(2026, Calendar.NOVEMBER, 30, 6, 30)
    val monday7 = RoutinePattern(Calendar.MONDAY, 7, "weather in", 5)
    val t1 = cal(RoutinePatterns.nextTriggerMillis(monday7, monday0730))
    check(
        "same-day slot fires today at 06:55 (5 min lead)",
        t1.get(Calendar.DAY_OF_MONTH) == 30 && t1.get(Calendar.HOUR_OF_DAY) == 6 &&
            t1.get(Calendar.MINUTE) == 55,
        "got ${t1.time}"
    )
    val monday6 = RoutinePattern(Calendar.MONDAY, 6, "weather in", 5)
    val t2 = cal(RoutinePatterns.nextTriggerMillis(monday6, monday0730))
    check(
        "passed slot fires next week, not in the past",
        t2.get(Calendar.DAY_OF_MONTH) == 7 && t2.get(Calendar.MONTH) == Calendar.DECEMBER &&
            t2.get(Calendar.HOUR_OF_DAY) == 5 && t2.get(Calendar.MINUTE) == 55,
        "got ${t2.time}"
    )
    val tuesday7 = RoutinePattern(Calendar.TUESDAY, 7, "news", 3)
    val t3 = cal(RoutinePatterns.nextTriggerMillis(tuesday7, monday0730))
    check(
        "tomorrow's slot fires tomorrow at 06:55",
        t3.get(Calendar.DAY_OF_MONTH) == 1 && t3.get(Calendar.MONTH) == Calendar.DECEMBER &&
            t3.get(Calendar.HOUR_OF_DAY) == 6 && t3.get(Calendar.MINUTE) == 55,
        "got ${t3.time}"
    )
    val midnight = RoutinePattern(Calendar.TUESDAY, 0, "midnight check", 2)
    val t4 = cal(RoutinePatterns.nextTriggerMillis(midnight, monday0730))
    check(
        "midnight pattern fires 23:55 the night before (lead crosses midnight)",
        t4.get(Calendar.DAY_OF_MONTH) == 30 && t4.get(Calendar.HOUR_OF_DAY) == 23 &&
            t4.get(Calendar.MINUTE) == 55,
        "got ${t4.time}"
    )

    // -- alarmId: deterministic, distinct per pattern ------------------
    // Two patterns may share a weekday+hour slot ("weather in" and
    // "news", both Mondays 7 am) — the id is the list index, so they
    // must never overwrite each other.
    val idA = RoutinePatterns.alarmId(0)
    val idB = RoutinePatterns.alarmId(1)
    val idC = RoutinePatterns.alarmId(2)
    check("alarmId is deterministic", RoutinePatterns.alarmId(0) == idA)
    check("alarmId differs per index", idA != idB && idA != idC && idB != idC)
    check("alarmId is recognised as a nudge id", RoutinePatterns.isNudgeAlarmId(idA))
    check(
        "a reminder id is not a nudge id",
        !RoutinePatterns.isNudgeAlarmId(System.currentTimeMillis())
    )
    check(
        "same-slot patterns get different ids",
        RoutinePatterns.alarmId(0) != RoutinePatterns.alarmId(1)
    )

    // -- nudgeText ------------------------------------------------------
    check(
        "nudgeText names the command",
        RoutinePatterns.nudgeText(monday7).contains("weather in"),
        RoutinePatterns.nudgeText(monday7)
    )

    println("RoutinePatternTest: $passed passed, $failed failed")
    if (failed > 0) throw RuntimeException("$failed checks failed")
}
