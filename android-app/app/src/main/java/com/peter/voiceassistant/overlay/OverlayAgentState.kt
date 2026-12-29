package com.peter.voiceassistant.overlay

/**
 * Pure-Kotlin state and intent helpers for Peter's floating overlay
 * and continuous voice-agent loop (no Android framework imports so
 * every rule can be verified directly on the JVM).
 */
enum class AgentVisualState {
    IDLE,
    LISTENING,
    THINKING,
    ACTING,
    SPEAKING,
    WAITING_FOLLOWUP,
    CONFIRM_NEEDED,
    ERROR,
}

data class AgentStepEntry(
    val step: Int,
    val maxSteps: Int,
    val statusText: String,
    val ok: Boolean = true,
)

object ConversationSignals {

    private val STOP_WORDS = setOf(
        "bye",
        "goodbye",
        "good bye",
        "bye peter",
        "bye babis",
        "ok bye",
        "okay bye",
        "theek hai bye",
        "thik hai bye",
        "band karo",
        "band kar",
        "band kar do",
        "band kardo",
        "chup",
        "chup ho jao",
        "bas",
        "bas karo",
        "stop",
        "exit",
        "close",
        "hat jao",
        "sleep",
        "so jao",
    )

    private val AFFIRMATIVE_WORDS = setOf(
        "yes",
        "yeah",
        "yep",
        "ok",
        "okay",
        "sure",
        "confirm",
        "go ahead",
        "haan",
        "han",
        "ha",
        "haanji",
        "hanji",
        "kar do",
        "kardo",
        "bhej do",
        "bhejdo",
        "chala do",
        "theek hai",
        "thik hai",
        "bilkul",
    )

    private val NEGATIVE_WORDS = setOf(
        "no",
        "nope",
        "cancel",
        "stop",
        "abort",
        "dont",
        "don't",
        "nahi",
        "nahin",
        "na",
        "mat",
        "mat karo",
        "ruko",
        "rehne do",
        "chhodo",
        "chodo",
    )

    private val SCREEN_ACTION_KEYWORDS = listOf(
        "kholo",
        "khol",
        "open ",
        "launch ",
        "chrome",
        "google",
        "youtube",
        "whatsapp",
        "maps",
        "browser",
        "website",
        "site ",
        "search ",
        "dhundo",
        "dhundho",
        "dikhao",
        "dikha ",
        "dekhna",
        "dekho",
        "movie",
        "film",
        "video",
        "song",
        "gaana",
        "gana",
        "play ",
        "chala ",
        "chalao",
        "laga ",
        "lagao",
        "laga do",
        "lagado",
        "full screen",
        "full-screen",
        "fullscreen",
        "bada karo",
        "bada kar",
        "chhota karo",
        "exit full",
        "landscape",
        "portrait",
        "maximize",
        "rotate",
        "scroll",
        "neeche",
        "niche",
        "upar",
        "swipe",
        "click",
        "tap ",
        "dabao",
        "daba ",
        "type ",
        "likho",
        "likh ",
        "back",
        "peeche",
        "piche",
        "home screen",
        "go home",
        "screen ",
        "isko ",
        "ise ",
        "usko ",
        "bhejo",
        "message",
        "settings",
        "pause",
        "resume",
        "mute",
        "skip",
        "next",
        "close tab",
        "new tab",
    )

    private val LOCAL_SKILL_KEYWORDS = listOf(
        "time ",
        "kitne baje",
        "samay",
        "date",
        "aaj ki tarikh",
        "weather",
        "mausam",
        "temperature",
        "reminder",
        "yaad dila",
        "alarm",
        "timer",
        "kharcha",
        "expense",
        "mera naam",
        "my name",
        "about me",
        "routine",
        "deadline",
        "habit",
        "quiz",
        "pnr",
        "train",
        "battery",
        "diary",
        "notes me",
        "remember that",
    )

    fun normalize(text: String): String =
        text.trim()
            .lowercase()
            .replace(Regex("[^a-z0-9\\u0900-\\u097f\\s']"), " ")
            .replace(Regex("\\s+"), " ")
            .trim()

    fun shouldStopConversation(spoken: String): Boolean {
        val norm = normalize(spoken)
        if (norm.isEmpty()) return false
        if (norm in STOP_WORDS) return true
        val padded = " $norm "
        return padded.contains(" bye ") || padded.contains(" goodbye ")
    }

    fun isAffirmative(spoken: String): Boolean {
        val norm = normalize(spoken)
        if (norm.isEmpty()) return false
        if (norm in AFFIRMATIVE_WORDS) return true
        return norm.startsWith("haan ") || norm.startsWith("yes ") || norm.startsWith("ok ")
    }

    fun isNegative(spoken: String): Boolean {
        val norm = normalize(spoken)
        if (norm.isEmpty()) return false
        if (norm in NEGATIVE_WORDS) return true
        return norm.startsWith("nahi ") || norm.startsWith("no ") || norm.startsWith("mat ")
    }

    /**
     * True when [spoken] asks to operate the phone UI, apps, browser,
     * playback, navigation, or something visible on screen.
     */
    fun isScreenOrAppTask(spoken: String): Boolean {
        val norm = normalize(spoken)
        if (norm.isEmpty()) return false
        val padded = " $norm "
        if (SCREEN_ACTION_KEYWORDS.any { kw ->
                val trimmed = kw.trim()
                padded.contains(" $trimmed ") || norm.contains(kw)
            }
        ) {
            return true
        }
        return false
    }

    /**
     * True when [spoken] is clearly a local Peter skill (time, weather,
     * reminder, expense, memory) rather than a phone-screen control task.
     */
    fun isLocalSkillPriority(spoken: String): Boolean {
        val norm = normalize(spoken)
        if (norm.isEmpty()) return false
        if (isScreenOrAppTask(norm)) return false
        val padded = " $norm "
        return LOCAL_SKILL_KEYWORDS.any { kw ->
            val trimmed = kw.trim()
            padded.contains(" $trimmed ") || norm.contains(kw)
        }
    }

    fun formatStepPill(step: Int, maxSteps: Int, status: String): String {
        val clean = status.trim().ifEmpty { "Kaam kar raha hoon…" }
        return if (step > 0 && maxSteps > 0) {
            "Step $step/$maxSteps · $clean"
        } else {
            clean
        }
    }
}
