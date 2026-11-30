package com.peter.voiceassistant

import android.Manifest
import android.app.Activity
import android.content.pm.PackageManager
import android.os.Bundle
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.BaseAdapter
import android.widget.Button
import android.widget.ListView
import android.widget.TextView
import android.widget.Toast
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/**
 * Bank-SMS expense review screen (v3.7.0, B6/B8).
 *
 * Every parsed expense waits here as *pending*. Approve sends it to
 * Peter as a normal expense command ("kharcha <amount> <merchant>")
 * over the authenticated dashboard — Peter's own expense skill then
 * records it in `expenses.json`. If Peter is not running, the
 * approval is kept as "approved, waiting for Peter" in the store
 * note... no: it stays pending and the app says Peter is not
 * running, so nothing is silently lost. Reject deletes it.
 *
 * The screen asks for RECEIVE_SMS the first time it opens (with a
 * plain-language reason). Without the permission the list simply
 * stays empty — the app never reads SMS it was not allowed to read.
 */
class SmsReviewActivity : Activity() {

    companion object {
        private const val REQ_SMS = 2
    }

    private lateinit var store: PendingExpenseStore
    private lateinit var adapter: PendingAdapter
    private lateinit var emptyText: TextView
    private var items: MutableList<SmsExpenseParser.PendingExpense> = mutableListOf()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_sms_review)
        store = PendingExpenseStore(this)
        emptyText = findViewById(R.id.emptyText)
        val list = findViewById<ListView>(R.id.pendingList)
        adapter = PendingAdapter()
        list.adapter = adapter
        findViewById<Button>(R.id.backButton).setOnClickListener { finish() }
        if (checkSelfPermission(Manifest.permission.RECEIVE_SMS)
            != PackageManager.PERMISSION_GRANTED
        ) {
            requestPermissions(arrayOf(Manifest.permission.RECEIVE_SMS), REQ_SMS)
        }
        refresh()
    }

    override fun onResume() {
        super.onResume()
        refresh()
    }

    override fun onRequestPermissionsResult(
        requestCode: Int, permissions: Array<out String>, grantResults: IntArray
    ) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults)
        if (requestCode == REQ_SMS &&
            grantResults.firstOrNull() != PackageManager.PERMISSION_GRANTED
        ) {
            Toast.makeText(
                this,
                "SMS permission ke bina bank kharche yahan nahi dikhenge",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    private fun refresh() {
        items = store.all().toMutableList()
        adapter.notifyDataSetChanged()
        emptyText.visibility = if (items.isEmpty()) View.VISIBLE else View.GONE
    }

    private fun approve(expense: SmsExpenseParser.PendingExpense) {
        val prefs = getSharedPreferences("peter_prefs", MODE_PRIVATE)
        val url = prefs.getString("server_url", "http://127.0.0.1:8765")
            ?: "http://127.0.0.1:8765"
        val token = prefs.getString("dashboard_token", "")?.takeIf { it.isNotBlank() }
        val command = buildString {
            append("kharcha ${expense.amount.toInt()} ")
            append(expense.merchant ?: expense.category)
        }
        Thread {
            val client = PeterClient(url, token)
            val reply = client.sendCommand(command)
            runOnUiThread {
                if (reply != null) {
                    store.remove(expense)
                    refresh()
                    Toast.makeText(this, "Expense added: $reply", Toast.LENGTH_SHORT).show()
                } else {
                    Toast.makeText(
                        this,
                        "Peter is not running — the expense stays pending. " +
                            "Start Peter with --dashboard and approve again.",
                        Toast.LENGTH_LONG
                    ).show()
                }
            }
        }.start()
    }

    private fun reject(expense: SmsExpenseParser.PendingExpense) {
        store.remove(expense)
        refresh()
        Toast.makeText(this, "Rejected — not saved.", Toast.LENGTH_SHORT).show()
    }

    private inner class PendingAdapter : BaseAdapter() {
        private val inflater = LayoutInflater.from(this@SmsReviewActivity)
        private val dateFormat = SimpleDateFormat("d MMM, h:mm a", Locale.getDefault())

        override fun getCount(): Int = items.size
        override fun getItem(position: Int) = items[position]
        override fun getItemId(position: Int): Long = position.toLong()

        override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
            val view = convertView
                ?: inflater.inflate(R.layout.item_pending_expense, parent, false)
            val expense = items[position]
            val amount = "₹${expense.amount.toInt()}"
            val merchant = expense.merchant ?: "Unknown"
            val account = expense.accountLast4?.let { " • A/c …$it" } ?: ""
            val whenText = dateFormat.format(Date(expense.date))
            view.findViewById<TextView>(R.id.expenseText).text =
                "$amount ${expense.type} — $merchant\n" +
                    "${expense.category}$account • ${expense.sender} • $whenText"
            view.findViewById<Button>(R.id.approveButton).setOnClickListener {
                approve(expense)
            }
            view.findViewById<Button>(R.id.rejectButton).setOnClickListener {
                reject(expense)
            }
            return view
        }
    }
}
