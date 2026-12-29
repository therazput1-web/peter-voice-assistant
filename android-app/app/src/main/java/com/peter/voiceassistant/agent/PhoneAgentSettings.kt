package com.peter.voiceassistant.agent

import android.content.Context
import android.provider.Settings
import com.peter.voiceassistant.accessibility.AccessibilityActionType
import com.peter.voiceassistant.accessibility.PeterAccessibilityService
import org.json.JSONArray
import org.json.JSONObject

/**
 * Local-only settings and live chat-sync bridge for Peter's floating
 * overlay and autonomous phone agent. Everything stays in private
 * SharedPreferences (`MODE_PRIVATE`); API keys are never logged.
 */
object PhoneAgentSettings {

    private const val PREFS = "peter_phone_agent"
    private const val KEY_GEMINI_API_KEY = "gemini_api_key"
    private const val KEY_GEMINI_MODEL = "gemini_model"
    private const val KEY_OVERLAY_ON_WAKE = "overlay_on_wake"
    private const val KEY_UNRESTRICTED_APPS = "allow_unrestricted_apps"
    private const val KEY_USE_SCREENSHOTS = "use_vision_screenshots"
    private const val KEY_CONTINUOUS_FOLLOWUP = "continuous_followup"
    private const val KEY_PERSONA_NAME = "persona_name"
    private const val KEY_RECENT_TURNS = "recent_overlay_turns"

    const val DEFAULT_MODEL = "gemini-2.5-flash"
    const val DEFAULT_PERSONA = "Peter"
    private const val MAX_STORED_TURNS = 20

    private fun prefs(context: Context) =
        context.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)

    fun canDrawOverlay(context: Context): Boolean =
        Settings.canDrawOverlays(context)

    fun getGeminiApiKey(context: Context): String =
        prefs(context).getString(KEY_GEMINI_API_KEY, "")?.trim().orEmpty()

    fun setGeminiApiKey(context: Context, key: String) {
        prefs(context).edit().putString(KEY_GEMINI_API_KEY, key.trim()).apply()
    }

    fun getGeminiModel(context: Context): String =
        prefs(context).getString(KEY_GEMINI_MODEL, DEFAULT_MODEL)
            ?.trim()?.ifEmpty { DEFAULT_MODEL } ?: DEFAULT_MODEL

    fun setGeminiModel(context: Context, model: String) {
        prefs(context).edit()
            .putString(KEY_GEMINI_MODEL, model.trim().ifEmpty { DEFAULT_MODEL })
            .apply()
    }

    fun isOverlayOnWakeEnabled(context: Context): Boolean =
        prefs(context).getBoolean(KEY_OVERLAY_ON_WAKE, true)

    fun setOverlayOnWakeEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_OVERLAY_ON_WAKE, enabled).apply()
    }

    fun isUnrestrictedAppsEnabled(context: Context): Boolean =
        prefs(context).getBoolean(KEY_UNRESTRICTED_APPS, false)

    fun setUnrestrictedAppsEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_UNRESTRICTED_APPS, enabled).apply()
    }

    fun isVisionScreenshotsEnabled(context: Context): Boolean =
        prefs(context).getBoolean(KEY_USE_SCREENSHOTS, true)

    fun setVisionScreenshotsEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_USE_SCREENSHOTS, enabled).apply()
    }

    fun isContinuousFollowUpEnabled(context: Context): Boolean =
        prefs(context).getBoolean(KEY_CONTINUOUS_FOLLOWUP, true)

    fun setContinuousFollowUpEnabled(context: Context, enabled: Boolean) {
        prefs(context).edit().putBoolean(KEY_CONTINUOUS_FOLLOWUP, enabled).apply()
    }

    fun getPersonaName(context: Context): String =
        prefs(context).getString(KEY_PERSONA_NAME, DEFAULT_PERSONA)
            ?.trim()?.ifEmpty { DEFAULT_PERSONA } ?: DEFAULT_PERSONA

    fun setPersonaName(context: Context, name: String) {
        prefs(context).edit()
            .putString(KEY_PERSONA_NAME, name.trim().ifEmpty { DEFAULT_PERSONA })
            .apply()
    }

    /**
     * Convenience helper for user-triggered one-tap opt-in in PhoneAgentSettingsActivity.
     * Grants the action toggles required for autonomous phone/browser navigation.
     */
    fun enableRecommendedAccessibilityActions(context: Context) {
        PeterAccessibilityService.setEnabledActions(
            context,
            AccessibilityActionType.values().toSet(),
        )
    }

    fun appendOverlayTurn(context: Context, fromUser: Boolean, text: String) {
        val clean = text.trim()
        if (clean.isEmpty()) return
        val raw = prefs(context).getString(KEY_RECENT_TURNS, "[]") ?: "[]"
        val arr = try {
            JSONArray(raw)
        } catch (_: Exception) {
            JSONArray()
        }
        arr.put(
            JSONObject().apply {
                put("user", fromUser)
                put("text", clean)
                put("ts", System.currentTimeMillis())
            },
        )
        while (arr.length() > MAX_STORED_TURNS) arr.remove(0)
        prefs(context).edit().putString(KEY_RECENT_TURNS, arr.toString()).apply()
    }

    fun consumeOverlayTurns(context: Context): List<Pair<Boolean, String>> {
        val raw = prefs(context).getString(KEY_RECENT_TURNS, "[]") ?: "[]"
        prefs(context).edit().remove(KEY_RECENT_TURNS).apply()
        val arr = try {
            JSONArray(raw)
        } catch (_: Exception) {
            return emptyList()
        }
        val out = mutableListOf<Pair<Boolean, String>>()
        for (i in 0 until arr.length()) {
            val obj = arr.optJSONObject(i) ?: continue
            val txt = obj.optString("text", "")
            if (txt.isNotEmpty()) {
                out.add(obj.optBoolean("user", false) to txt)
            }
        }
        return out
    }
}
