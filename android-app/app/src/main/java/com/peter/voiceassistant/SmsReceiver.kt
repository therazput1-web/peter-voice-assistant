package com.peter.voiceassistant

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.provider.Telephony
import android.util.Log

/**
 * Receives incoming SMS and feeds bank alerts to the expense review
 * screen (v3.7.0, B6/B8).
 *
 * The receiver itself is deliberately boring: it hands each message
 * to [SmsExpenseParser] and only stores the parsed fields when the
 * parser accepts the message. OTPs and personal messages are
 * dropped by the parser before anything is stored or shown — the
 * receiver never logs a body, never shows a body, and never sends
 * anything anywhere. Nothing is auto-saved: a parsed expense waits
 * in [PendingExpenseStore] until the user approves it on the review
 * screen.
 *
 * Needs RECEIVE_SMS (runtime permission, asked when the user opens
 * the review screen — not at install). Without the permission the
 * receiver simply never fires.
 */
class SmsReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Telephony.Sms.Intents.SMS_RECEIVED_ACTION) return
        val messages = Telephony.Sms.Intents.getMessagesFromIntent(intent)
        val store = PendingExpenseStore(context)
        var added = 0
        for (message in messages) {
            val sender = message.originatingAddress ?: continue
            val body = message.messageBody ?: continue
            // The parser decides: OTPs and personal senders are
            // rejected here, before anything is stored or logged.
            val parsed = SmsExpenseParser.parseSms(sender, body, message.timestampMillis)
                ?: continue
            store.add(parsed)
            added++
        }
        if (added > 0) {
            PeterNotifications.createChannels(context)
            val summary = if (added == 1) {
                "1 bank expense is waiting for your approval."
            } else {
                "$added bank expenses are waiting for your approval."
            }
            PeterNotifications.postSmsReview(context, summary)
            Log.i("PeterSms", "Stored $added pending expense(s) for review.")
        }
    }
}
