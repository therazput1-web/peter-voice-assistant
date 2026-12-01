package com.peter.voiceassistant.notifications

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/**
 * One notification Peter was allowed to read (PETER 4.1, P5 —
 * tracker 111). Only the app, a short title and a short text are
 * kept — never the full notification, never an attachment, never
 * a one-time code (the policy drops those before they reach
 * here). [removed] is set when Android reports the notification
 * dismissed, so the store mirrors what is still showing.
 */
data class CapturedNotification(
    val key: String,
    val packageName: String,
    val title: String,
    val text: String,
    val postedAtMillis: Long,
    val removed: Boolean = false,
) {
    fun toJson(): JSONObject = JSONObject().apply {
        put("key", key)
        put("packageName", packageName)
        put("title", title)
        put("text", text)
        put("postedAtMillis", postedAtMillis)
        put("removed", removed)
    }

    companion object {
        fun fromJson(obj: JSONObject): CapturedNotification? {
            return try {
                CapturedNotification(
                    key = obj.getString("key"),
                    packageName = obj.getString("packageName"),
                    title = obj.getString("title"),
                    text = obj.getString("text"),
                    postedAtMillis = obj.getLong("postedAtMillis"),
                    removed = obj.optBoolean("removed", false),
                )
            } catch (_: Exception) {
                null
            }
        }
    }
}

/**
 * Persistence for [CapturedNotification]s. The store itself is
 * dumb on purpose — the same rule as [com.peter.voiceassistant.AlarmStore]:
 * capture lives in the listener, gating in [NotificationPolicy],
 * storage here. SharedPreferences JSON, capped at [MAX_ENTRIES];
 * the oldest entries are dropped first, so the store can never
 * grow without bound on a chatty phone. A corrupt store reads as
 * empty.
 *
 * This is Peter's LOCAL store on the phone. Nothing here leaves
 * the device; the cross-device notification sync (tracker 123)
 * is a separate, explicitly-paired channel.
 */
class NotificationStore(context: Context) {
    private val prefs: SharedPreferences =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun all(): List<CapturedNotification> {
        val raw = prefs.getString(KEY_NOTIFICATIONS, "[]") ?: "[]"
        val out = mutableListOf<CapturedNotification>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                CapturedNotification.fromJson(arr.getJSONObject(i))?.let { out.add(it) }
            }
        } catch (_: Exception) {
            // A corrupt store reads as empty.
        }
        return out.sortedByDescending { it.postedAtMillis }
    }

    fun add(entry: CapturedNotification) {
        val entries = all().toMutableList()
        entries.removeAll { it.key == entry.key }
        entries.add(entry)
        save(entries)
    }

    fun markRemoved(key: String) {
        val entries = all().map {
            if (it.key == key) it.copy(removed = true) else it
        }
        save(entries)
    }

    fun clear() {
        prefs.edit().remove(KEY_NOTIFICATIONS).apply()
    }

    private fun save(entries: List<CapturedNotification>) {
        val kept = entries.sortedByDescending { it.postedAtMillis }.take(MAX_ENTRIES)
        val arr = JSONArray()
        kept.forEach { arr.put(it.toJson()) }
        prefs.edit().putString(KEY_NOTIFICATIONS, arr.toString()).apply()
    }

    companion object {
        const val PREFS = "peter_notifications"
        const val KEY_NOTIFICATIONS = "notifications_json"

        /** Titles longer than this are truncated before storing. */
        const val MAX_TITLE_LENGTH = 120

        /** Bodies longer than this are truncated before storing. */
        const val MAX_TEXT_LENGTH = 300

        /** Oldest entries are dropped past this many. */
        const val MAX_ENTRIES = 100
    }
}
