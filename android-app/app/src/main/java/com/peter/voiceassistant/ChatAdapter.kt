package com.peter.voiceassistant

import android.content.Context
import android.view.LayoutInflater
import android.view.View
import android.view.ViewGroup
import android.widget.BaseAdapter
import android.widget.TextView

data class ChatMessage(val fromUser: Boolean, val text: String)

/** One row per message: yours right-aligned, Peter's left-aligned. */
class ChatAdapter(
    context: Context,
    private val messages: MutableList<ChatMessage>
) : BaseAdapter() {

    private val inflater = LayoutInflater.from(context)

    override fun getCount(): Int = messages.size

    override fun getItem(position: Int): ChatMessage = messages[position]

    override fun getItemId(position: Int): Long = position.toLong()

    override fun getView(position: Int, convertView: View?, parent: ViewGroup): View {
        val view = convertView
            ?: inflater.inflate(R.layout.item_message, parent, false)
        val msg = messages[position]
        val text = view.findViewById<TextView>(R.id.messageText)
        text.text = if (msg.fromUser) "You: ${msg.text}" else "Peter: ${msg.text}"
        text.textAlignment = if (msg.fromUser) {
            View.TEXT_ALIGNMENT_TEXT_END
        } else {
            View.TEXT_ALIGNMENT_TEXT_START
        }
        return view
    }

    fun add(message: ChatMessage) {
        messages.add(message)
        notifyDataSetChanged()
    }
}
