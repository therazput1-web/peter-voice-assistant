package com.peter.voiceassistant

import android.content.Context
import android.os.PowerManager

/**
 * The "Hey Peter" opt-in (v3.7.0, B6; study §7 question 2).
 *
 * The user has NOT decided whether they want always-on listening — so
 * the default is OFF, and turning it on is a visible choice in the
 * app, not a silent default. The setting lives in SharedPreferences
 * (not in the server settings): it is a property of this app on this
 * phone, and it never leaves the device.
 *
 * Battery saver overrides the toggle: when Android's battery saver
 * is on, listening stops itself ([shouldListen] is false) and the
 * service will not restart until battery saver is off and the user
 * turns listening on again. A low battery does the same (v3.8.0):
 * the low-battery receiver stops the service, and [shouldListen]
 * refuses to start it again while the battery is still low and the
 * phone is not charging — otherwise the user could undo the battery
 * protection with one tap and no warning.
 */
object WakeWordSettings {
    private const val PREFS = "peter_wakeword"
    private const val KEY_ENABLED = "wake_word_enabled"

    /** Below this percent (and not charging) the battery counts as low. */
    const val LOW_BATTERY_PERCENT = 15

    /** OFF by default — the user has not decided yet. */
    fun isEnabled(context: Context): Boolean =
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .getBoolean(KEY_ENABLED, false)

    fun setEnabled(context: Context, enabled: Boolean) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            .edit().putBoolean(KEY_ENABLED, enabled).apply()
    }

    fun isBatterySaverOn(context: Context): Boolean {
        val power = context.getSystemService(Context.POWER_SERVICE) as PowerManager
        return power.isPowerSaveMode
    }

    /**
     * True when the battery is low and the phone is not charging.
     * An unknown level (-1, no battery broadcast yet) counts as
     * NOT low — the app must not refuse to listen over a reading
     * it never got.
     */
    fun isBatteryLow(context: Context): Boolean {
        if (BatteryReceiver.isCharging(context)) return false
        val percent = BatteryReceiver.batteryPercent(context)
        return percent in 0 until LOW_BATTERY_PERCENT
    }

    /** Listen only when the user opted in AND battery saver is off AND the battery is not low. */
    fun shouldListen(context: Context): Boolean =
        isEnabled(context) && !isBatterySaverOn(context) && !isBatteryLow(context)
}
