package com.peter.voiceassistant.dashboard

/**
 * The dashboard server's JSON payloads (PETER 4.0, Phase 5 — tracker 3H.64).
 *
 * Pure Kotlin (parsed with [JsonMini], no Android imports) so the
 * parsing is unit-testable on the JVM. Two endpoints, both served
 * by `peter/dashboard.py`:
 *
 * - `GET /status` — counts only (public, like `GET /`): memories,
 *   history, expenses, reminders, deadlines. A count that is
 *   missing or not a number is null ("not available yet"), never a
 *   guessed number.
 * - `GET /memories` — record contents (token-gated): id, category,
 *   text. The memory-management screen (tracker 3H.62) lists these
 *   read-only; edit/delete stay on the laptop / voice for now.
 *
 * A malformed or unexpected payload parses to null / an empty
 * list — the dashboard shows "not available yet", it never
 * crashes on a bad server reply.
 */
data class ServerStatus(
    /** Long-term memories on Peter, or null when unknown. */
    val memories: Int? = null,
    /** Recent commands kept, or null when unknown. */
    val history: Int? = null,
    /** Expenses this month, or null when unknown. */
    val expenses: Int? = null,
    /** Reminders today, or null when unknown. */
    val reminders: Int? = null,
    /** Upcoming deadlines, or null when unknown. */
    val deadlines: Int? = null,
    /** Expense total this month (₹), or null when unknown. */
    val monthTotal: Double? = null,
)

data class MemoryEntry(
    val id: Int?,
    val category: String?,
    val text: String?,
)

object StatusPayload {

    /** Parse a `GET /status` body, or null when it is not valid JSON. */
    fun parseStatus(body: String): ServerStatus? {
        val fields = JsonMini.parseObject(body) ?: return null
        fun count(name: String): Int? =
            (fields[name] as? JsonValue.Num)?.asInt()
        val total = (fields["month_total"] as? JsonValue.Num)?.asDouble()
        return ServerStatus(
            memories = count("memories"),
            history = count("history"),
            expenses = count("expenses"),
            reminders = count("reminders"),
            deadlines = count("deadlines"),
            monthTotal = total,
        )
    }

    /** Parse a `GET /memories` body into entries (empty list when bad). */
    fun parseMemories(body: String): List<MemoryEntry> {
        val fields = JsonMini.parseObject(body) ?: return emptyList()
        val items = (fields["memories"] as? JsonValue.Arr)?.items
            ?: return emptyList()
        return items.mapNotNull { item ->
            val entry = (item as? JsonValue.Obj)?.fields ?: return@mapNotNull null
            MemoryEntry(
                id = (entry["id"] as? JsonValue.Num)?.asInt(),
                category = (entry["category"] as? JsonValue.Str)?.value,
                text = (entry["text"] as? JsonValue.Str)?.value,
            )
        }
    }
}
