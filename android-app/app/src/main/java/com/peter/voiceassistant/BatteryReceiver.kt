package com.peter.voiceassistant

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.os.BatteryManager

/**
 * Low-battery alerts (v3.7.0, B6/B9).
 *
 * ACTION_BATTERY_LOW fires around 15% (system-defined). When it
 * fires, Peter posts a low-battery notification and — because
 * always-on listening is the biggest battery cost — stops the
 * wake-word service if it is running. The user can turn listening
 * back on; Peter never restarts it by himself.
 *
 * [batteryPercent] is also used by MainActivity for the one-off
 * 20%/10% wording in the notification text.
 */
class BatteryReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BATTERY_LOW) return
        // Plugged in already: low battery is not a problem — keep
        // listening, and do not nag about a charger that is connected.
        if (isCharging(context)) return
        val percent = batteryPercent(context)
        PeterNotifications.createChannels(context)
        PeterNotifications.postLowBattery(context, percent)
        // Listening costs battery; stop it and say so in the notice.
        PeterListeningService.stop(context)
    }

    companion object {
        fun batteryPercent(context: Context): Int {
            val battery = context.registerReceiver(
                null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)
            ) ?: return -1
            val level = battery.getIntExtra(BatteryManager.EXTRA_LEVEL, -1)
            val scale = battery.getIntExtra(BatteryManager.EXTRA_SCALE, 100)
            if (level < 0 || scale <= 0) return -1
            return (level * 100 / scale)
        }

        fun isCharging(context: Context): Boolean {
            val battery = context.registerReceiver(
                null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)
            ) ?: return false
            val status = battery.getIntExtra(BatteryManager.EXTRA_STATUS, -1)
            return status == BatteryManager.BATTERY_STATUS_CHARGING ||
                status == BatteryManager.BATTERY_STATUS_FULL
        }
    }
}
