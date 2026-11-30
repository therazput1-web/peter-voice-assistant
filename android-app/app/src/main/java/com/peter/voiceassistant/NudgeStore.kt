package com.peter.voiceassistant

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/**
 * Persistence for the routine patterns the APK synced from Peter
 * (v3.8.0, APK v3). The patterns live in SharedPreferences as JSON
 * so the app knows, without Peter running, which nudge alarms it
 * scheduled — sync replaces them instead of stacking duplicates.
 *
 * A corrupt store reads as empty, same rule as AlarmStore: syncing
 * re-creates it. The patterns are only the intent + hour + weekday
 * Peter already learned on-device ("weather in — Mondays, 7 am");
 * no command arguments, no message content, nothing the user did
 * not ask Peter to do.
 */
class NudgeStore(context: Context) {
    private val prefs: SharedPreferences =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun load(): List<RoutinePattern> {
        val raw = prefs.getString(KEY_PATTERNS, "[]") ?: "[]"
        val out = mutableListOf<RoutinePattern>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                val pattern = RoutinePattern(
                    weekday = obj.getInt("weekday"),
                    hour = obj.getInt("hour"),
                    command = obj.getString("command"),
                    count = obj.getInt("count")
                )
                // A hand-edited or corrupt store must never schedule
                // nonsense: only real weekday/hour slots load.
                if (pattern.weekday in 1..7 && pattern.hour in 0..23 &&
                    pattern.command.isNotBlank() && pattern.count >= 1
                ) {
                    out.add(pattern)
                }
            }
        } catch (_: Exception) {
            // Corrupt store reads as empty; sync re-creates it.
            return emptyList()
        }
        return out
    }

    fun save(patterns: List<RoutinePattern>) {
        val arr = JSONArray()
        for (pattern in patterns) {
            arr.put(
                JSONObject().apply {
                    put("weekday", pattern.weekday)
                    put("hour", pattern.hour)
                    put("command", pattern.command)
                    put("count", pattern.count)
                }
            )
        }
        prefs.edit().putString(KEY_PATTERNS, arr.toString()).apply()
    }

    fun clear() {
        prefs.edit().remove(KEY_PATTERNS).apply()
    }

    companion object {
        const val PREFS = "peter_nudges"
        const val KEY_PATTERNS = "patterns_json"
    }
}
