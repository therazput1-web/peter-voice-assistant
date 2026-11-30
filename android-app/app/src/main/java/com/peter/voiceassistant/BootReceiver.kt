package com.peter.voiceassistant

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent

/**
 * BOOT_COMPLETED receiver (v3.7.0, B6): alarms do not survive a
 * reboot on their own, so after the phone restarts this re-registers
 * every stored alarm with AlarmManager. One-shot alarms whose time
 * passed while the phone was off are dropped, not fired late.
 * Nothing here starts Peter or the listening service — the user
 * turns listening on himself.
 */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        AlarmScheduler.rescheduleAll(context)
    }
}
