package com.peter.voiceassistant

import android.content.Context
import android.os.PowerManager

/**
 * The "Hey Peter" opt-in (v3.7.0, B6; study §7 question 2).
 *
 * Alex has NOT decided whether he wants always-on listening — so
 * the default is OFF, and turning it on is a visible choice in the
 * app, not a silent default. The setting lives in SharedPreferences
 * (not in the server settings): it is a property of this app on this
 * phone, and it never leaves the device.
 *
 * Battery saver overrides the toggle: when Android's battery saver
 * is on, listening stops itself ([shouldListen] is false) and the
 * service will not restart until battery saver is off and the user
 * turns listening on again.
 */
object WakeWordSettings {
    private const val PREFS = "peter_wakeword"
    private const val KEY_ENABLED = "wake_word_enabled"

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

    /** Listen only when the user opted in AND battery saver is off. */
    fun shouldListen(context: Context): Boolean =
        isEnabled(context) && !isBatterySaverOn(context)
}
