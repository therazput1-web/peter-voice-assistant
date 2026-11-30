package com.peter.voiceassistant

import android.content.Context
import android.content.SharedPreferences
import org.json.JSONArray
import org.json.JSONObject

/**
 * The pending-expenses store (v3.7.0, B6/B8).
 *
 * Bank SMS that parse go here and ONLY here — never straight into
 * `expenses.json`, never auto-saved. The review screen shows them;
 * Approve sends the expense to Peter (or keeps it as approved if
 * Peter is not running); Reject deletes it. The store holds the
 * parsed fields only — never the full SMS body, never an OTP.
 */
class PendingExpenseStore(context: Context) {
    private val prefs: SharedPreferences =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun all(): List<SmsExpenseParser.PendingExpense> {
        val raw = prefs.getString(KEY_PENDING, "[]") ?: "[]"
        val out = mutableListOf<SmsExpenseParser.PendingExpense>()
        try {
            val arr = JSONArray(raw)
            for (i in 0 until arr.length()) {
                val obj = arr.getJSONObject(i)
                out.add(
                    SmsExpenseParser.PendingExpense(
                        pending = true,
                        type = obj.getString("type"),
                        amount = obj.getDouble("amount"),
                        merchant = obj.optString("merchant").takeIf { it.isNotEmpty() },
                        accountLast4 = obj.optString("accountLast4").takeIf { it.isNotEmpty() },
                        category = obj.getString("category"),
                        sender = obj.getString("sender"),
                        date = obj.getLong("date")
                    )
                )
            }
        } catch (_: Exception) {
            // A corrupt store reads as empty.
        }
        return out.sortedByDescending { it.date }
    }

    fun add(expense: SmsExpenseParser.PendingExpense) {
        val items = all().toMutableList()
        // Same amount + merchant + minute: the same SMS arriving twice.
        val duplicate = items.any {
            it.amount == expense.amount &&
                it.merchant == expense.merchant &&
                kotlin.math.abs(it.date - expense.date) < 60_000
        }
        if (!duplicate) items.add(expense)
        save(items)
    }

    fun remove(expense: SmsExpenseParser.PendingExpense) {
        save(all().filterNot {
            it.amount == expense.amount &&
                it.merchant == expense.merchant &&
                it.date == expense.date
        })
    }

    fun clear() {
        prefs.edit().remove(KEY_PENDING).apply()
    }

    private fun save(items: List<SmsExpenseParser.PendingExpense>) {
        val arr = JSONArray()
        items.forEach {
            arr.put(JSONObject().apply {
                put("type", it.type)
                put("amount", it.amount)
                put("merchant", it.merchant ?: "")
                put("accountLast4", it.accountLast4 ?: "")
                put("category", it.category)
                put("sender", it.sender)
                put("date", it.date)
            })
        }
        prefs.edit().putString(KEY_PENDING, arr.toString()).apply()
    }

    companion object {
        const val PREFS = "peter_pending_expenses"
        const val KEY_PENDING = "pending_json"
    }
}
