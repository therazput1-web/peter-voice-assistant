package com.peter.voiceassistant

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/**
 * One alarm/reminder Peter must fire even when the app is closed
 * (v3.7.0, B6). Stored in SharedPreferences as JSON so the
 * BOOT_COMPLETED receiver can re-register every alarm after a reboot
 * without Peter (Termux) running.
 *
 * Times are wall-clock epoch milliseconds (AlarmManager RTC_WAKEUP).
 * [recurringDays] is empty for a one-shot alarm; otherwise the set of
 * [java.util.Calendar] day-of-week values (MONDAY..SUNDAY) it repeats
 * on. [requestCode] is the AlarmManager PendingIntent id and is
 * stable per alarm so cancelling re-registers cleanly.
 */
data class PeterAlarm(
    val id: Long,
    val triggerAtMillis: Long,
    val text: String,
    val recurringDays: Set<Int> = emptySet(),
    val requestCode: Int = (id % Int.MAX_VALUE).toInt()
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("id", id)
        put("triggerAtMillis", triggerAtMillis)
        put("text", text)
        put("recurringDays", JSONArray(recurringDays.toList()))
        put("requestCode", requestCode)
    }

    companion object {
        fun fromJson(obj: JSONObject): PeterAlarm? {
            return try {
                val days = mutableSetOf<Int>()
                val arr = obj.optJSONArray("recurringDays")
                if (arr != null) {
                    for (i in 0 until arr.length()) days.add(arr.getInt(i))
                }
                PeterAlarm(
                    id = obj.getLong("id"),
                    triggerAtMillis = obj.getLong("triggerAtMillis"),
                    text = obj.getString("text"),
                    recurringDays = days,
                    requestCode = obj.optInt(
                        "requestCode",
                        (obj.getLong("id") % Int.MAX_VALUE).toInt()
                    )
                )
            } catch (_: Exception) {
                null
            }
        }
    }
}

/**
 * Persistence for [PeterAlarm]s. The store itself is dumb on purpose:
 * scheduling lives in [AlarmScheduler], firing in [AlarmReceiver],
 * re-registration in [BootReceiver]. Nothing here touches the clock.
 */
class AlarmStore(context: Context) {
    private val prefs: SharedPreferences =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun all(): List<PeterAlarm> {
        val raw = prefs.getString(KEY_ALARMS, "[]") ?: "[]"
        val out = mutableListOf<PeterAlarm>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                PeterAlarm.fromJson(arr.getJSONObject(i))?.let { out.add(it) }
            }
        } catch (_: Exception) {
            // A corrupt store reads as empty; scheduling re-creates it.
        }
        return out.sortedBy { it.triggerAtMillis }
    }

    fun add(alarm: PeterAlarm) {
        val alarms = all().toMutableList()
        alarms.removeAll { it.id == alarm.id }
        alarms.add(alarm)
        save(alarms)
    }

    fun remove(id: Long) {
        save(all().filter { it.id != id })
    }

    fun clear() {
        prefs.edit().remove(KEY_ALARMS).apply()
    }

    private fun save(alarms: List<PeterAlarm>) {
        val arr = JSONArray()
        alarms.forEach { arr.put(it.toJson()) }
        prefs.edit().putString(KEY_ALARMS, arr.toString()).apply()
    }

    companion object {
        const val PREFS = "peter_alarms"
        const val KEY_ALARMS = "alarms_json"
    }
}
