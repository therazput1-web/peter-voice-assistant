package com.peter.voiceassistant.dashboard

import android.app.Activity
import android.content.Context
import android.os.Bundle
import android.widget.Button
import android.widget.TextView
import com.peter.voiceassistant.PeterClient
import com.peter.voiceassistant.R

/**
 * Memory-management screen (PETER 4.0, Phase 5 — tracker 3H.62).
 *
 * Read-only list of Peter's memories, fetched from the dashboard
 * server's token-gated `GET /memories` endpoint. The token is read
 * from the same `peter_prefs` keys MainActivity saves it under;
 * the token value is never displayed. Edit / delete stay where
 * they already exist (laptop CLI `python main.py memory ...` and
 * the voice command "delete everything you know about me") —
 * this screen deliberately offers no delete, so there is no
 * second, less-tested destructive path.
 *
 * States, all honest: not connected / token missing (401) /
 * empty / list. A failed fetch says so; it never shows stale or
 * guessed memories.
 */
class MemoryActivity : Activity() {

    private lateinit var listText: TextView
    private lateinit var noteText: TextView

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContentView(R.layout.activity_memory)

        listText = findViewById(R.id.memoryListText)
        noteText = findViewById(R.id.memoryNoteText)

        findViewById<Button>(R.id.memoryRefreshButton)
            .setOnClickListener { refresh() }
        findViewById<Button>(R.id.memoryBackButton)
            .setOnClickListener { finish() }

        refresh()
    }

    /** Fetch off the main thread: GET /memories is network I/O. */
    private fun refresh() {
        listText.text = "Loading…"
        noteText.text = ""
        Thread {
            val prefs = getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val serverUrl = prefs.getString(KEY_SERVER, DEFAULT_SERVER)
                ?: DEFAULT_SERVER
            val token = prefs.getString(KEY_TOKEN, "").orEmpty()
            val entries = PeterClient(serverUrl, token.ifBlank { null })
                .getMemories()
            val (list, note) = if (entries == null) {
                if (token.isBlank()) {
                    "No memories to show." to
                        "No dashboard token is saved in this app — " +
                        "save it on the main screen first (Peter prints " +
                        "it once when the dashboard starts). Without it " +
                        "the server refuses with 401."
                } else {
                    "No memories to show." to
                        "Peter did not answer, or refused the request. " +
                        "Start Peter with --dashboard and check the " +
                        "server address on the main screen."
                }
            } else if (entries.isEmpty()) {
                "No memories stored yet." to
                    "Peter remembers nothing yet. Say \"remember that …\" " +
                    "to store your first memory."
            } else {
                entries.joinToString("\n") { entry ->
                    val id = entry.id?.toString() ?: "?"
                    val category = entry.category ?: "general"
                    val text = entry.text ?: ""
                    "[$id] ($category) $text"
                } to "Read-only: to edit or delete a memory, use " +
                    "`python main.py memory ...` on the laptop, or say " +
                    "\"delete everything you know about me\" (asks twice)."
            }
            runOnUiThread {
                if (isFinishing || isDestroyed) return@runOnUiThread
                listText.text = list
                noteText.text = note
            }
        }.start()
    }

    companion object {
        /** Same preference file / keys as MainActivity (peter_prefs). */
        private const val PREFS = "peter_prefs"
        private const val KEY_SERVER = "server_url"
        private const val KEY_TOKEN = "dashboard_token"
        private const val DEFAULT_SERVER = "http://127.0.0.1:8765"
    }
}
