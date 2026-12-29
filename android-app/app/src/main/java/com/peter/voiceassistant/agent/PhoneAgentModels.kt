package com.peter.voiceassistant.agent

import com.peter.voiceassistant.dashboard.JsonMini
import com.peter.voiceassistant.dashboard.JsonValue

/**
 * Pure-Kotlin models, JSON codec, prompt builder, parser, and offline
 * fallback planner for Peter's autonomous multi-step Android Phone Agent.
 * Zero Android or `org.json` imports so every rule runs natively on the JVM.
 */
private fun jsonEscape(value: String): String {
    val sb = StringBuilder(value.length + 16)
    sb.append('"')
    for (ch in value) {
        when (ch) {
            '"' -> sb.append("\\\"")
            '\\' -> sb.append("\\\\")
            '\b' -> sb.append("\\b")
            '\u000C' -> sb.append("\\f")
            '\n' -> sb.append("\\n")
            '\r' -> sb.append("\\r")
            '\t' -> sb.append("\\t")
            else -> {
                if (ch.code < 0x20) {
                    sb.append(String.format("\\u%04x", ch.code))
                } else {
                    sb.append(ch)
                }
            }
        }
    }
    sb.append('"')
    return sb.toString()
}

data class UiElementSummary(
    val id: String,
    val className: String?,
    val label: String?,
    val clickable: Boolean,
    val editable: Boolean,
    val isPassword: Boolean,
    val left: Int,
    val top: Int,
    val right: Int,
    val bottom: Int,
) {
    fun centerX(): Int = (left + right) / 2
    fun centerY(): Int = (top + bottom) / 2

    fun toPromptLine(screenWidth: Int, screenHeight: Int): String {
        val shortClass = className?.substringAfterLast('.') ?: "View"
        val lbl = label?.replace("\n", " ")?.take(80)
        val labelPart = if (lbl != null) "\"$lbl\"" else "(no label)"
        val flags = buildList {
            if (clickable) add("click")
            if (editable) add("edit")
            if (isPassword) add("PASSWORD")
        }.joinToString(",")
        val normBounds = if (screenWidth > 0 && screenHeight > 0) {
            val nx = ((centerX() * 1000) / screenWidth).coerceIn(0, 1000)
            val ny = ((centerY() * 1000) / screenHeight).coerceIn(0, 1000)
            "@($nx,$ny)"
        } else {
            "@[${left},${top},${right},${bottom}]"
        }
        return "[$id] $shortClass $labelPart [$flags] $normBounds"
    }

    fun toJsonString(): String = buildString {
        append('{')
        append("\"id\":").append(jsonEscape(id)).append(',')
        append("\"class_name\":").append(jsonEscape(className.orEmpty())).append(',')
        append("\"label\":").append(jsonEscape(label.orEmpty())).append(',')
        append("\"clickable\":").append(clickable).append(',')
        append("\"editable\":").append(editable).append(',')
        append("\"is_password\":").append(isPassword).append(',')
        append("\"bounds\":[").append(left).append(',').append(top)
            .append(',').append(right).append(',').append(bottom).append(']')
        append('}')
    }
}

data class ScreenContextSummary(
    val packageName: String,
    val available: Boolean,
    val isPaymentScreen: Boolean,
    val screenWidth: Int,
    val screenHeight: Int,
    val elements: List<UiElementSummary>,
) {
    fun toJsonString(): String = buildString {
        append('{')
        append("\"package_name\":").append(jsonEscape(packageName)).append(',')
        append("\"available\":").append(available).append(',')
        append("\"is_payment_screen\":").append(isPaymentScreen).append(',')
        append("\"screen_width\":").append(screenWidth).append(',')
        append("\"screen_height\":").append(screenHeight).append(',')
        append("\"elements\":[")
        elements.take(120).forEachIndexed { idx, el ->
            if (idx > 0) append(',')
            append(el.toJsonString())
        }
        append(']')
        append('}')
    }
}

data class AgentTurnMemory(
    val step: Int,
    val action: String,
    val targetSummary: String,
    val result: String,
    val ok: Boolean,
    val packageName: String,
)

enum class PlannedActionType {
    OPEN_APP,
    OPEN_URL,
    WEB_SEARCH,
    SHARE_FILE,
    CLICK_NODE,
    TAP_XY,
    TYPE_TEXT,
    SCROLL_DOWN,
    SCROLL_UP,
    SWIPE,
    BACK,
    HOME,
    WAIT,
    PAUSE_FOR_USER,
    ASK_CONFIRM,
    DONE,
    FAIL,
}

data class PlannedAgentAction(
    val action: PlannedActionType,
    val statusHi: String,
    val targetId: String? = null,
    val xNorm: Int? = null,
    val yNorm: Int? = null,
    val x2Norm: Int? = null,
    val y2Norm: Int? = null,
    val text: String? = null,
    val submit: Boolean = false,
    val app: String? = null,
    val url: String? = null,
    val waitMs: Long = 1200L,
    val confirmPromptHi: String? = null,
    val replyHi: String? = null,
)

object PhoneAgentProtocol {

    val DEFAULT_PERMITTED_PACKAGES = setOf(
        "com.whatsapp",
        "com.google.android.apps.maps",
        "com.google.android.youtube",
    )

    val BROWSER_PACKAGES = setOf(
        "com.android.chrome",
        "com.chrome.beta",
        "com.chrome.dev",
        "com.google.android.googlequicksearchbox",
        "com.sec.android.app.sbrowser",
        "org.mozilla.firefox",
        "com.brave.browser",
        "com.microsoft.emmx",
        "com.opera.browser",
        "com.duckduckgo.mobile.android",
        "com.UCMobile.intl",
    )

    val LAUNCHER_PACKAGES = setOf(
        "com.google.android.apps.nexuslauncher",
        "com.sec.android.app.launcher",
        "com.miui.home",
        "com.oppo.launcher",
        "com.android.launcher3",
        "com.oneplus.launcher",
    )

    val APP_ALIAS_PACKAGES = mapOf(
        "chrome" to "com.android.chrome",
        "browser" to "com.android.chrome",
        "google" to "com.google.android.googlequicksearchbox",
        "youtube" to "com.google.android.youtube",
        "yt" to "com.google.android.youtube",
        "whatsapp" to "com.whatsapp",
        "maps" to "com.google.android.apps.maps",
        "google maps" to "com.google.android.apps.maps",
        "settings" to "com.android.settings",
        "camera" to "com.android.camera2",
        "gmail" to "com.google.android.gm",
        "telegram" to "org.telegram.messenger",
        "spotify" to "com.spotify.music",
        "play store" to "com.android.vending",
        "hotstar" to "in.startv.hotstar",
        "jiohotstar" to "in.startv.hotstar",
        "netflix" to "com.netflix.mediaclient",
        "amazon" to "in.amazon.mShop.android.shopping",
        "flipkart" to "com.flipkart.android",
        "messages" to "com.google.android.apps.messaging",
        "dialer" to "com.google.android.dialer",
        "phone" to "com.google.android.dialer",
        "clock" to "com.google.android.deskclock",
        "calculator" to "com.google.android.calculator",
    )

    private val SENSITIVE_BANK_PACKAGE_HINTS = listOf(
        "phonepe",
        "paytm",
        "google.android.apps.nbu.paisa",
        "bhim",
        "npci",
        "sbi",
        "hdfc",
        "icici",
        "axis",
        "kotak",
        "cred",
        "razorpay",
        "authenticator",
        "keyguard",
    )

    fun isSensitiveApp(packageName: String?): Boolean {
        val pkg = packageName?.lowercase().orEmpty()
        if (pkg.isEmpty()) return false
        return SENSITIVE_BANK_PACKAGE_HINTS.any { pkg.contains(it) }
    }

    fun isPackageAllowed(
        packageName: String?,
        allowUnrestricted: Boolean,
        permittedPackages: Set<String> = DEFAULT_PERMITTED_PACKAGES,
    ): Boolean {
        val pkg = packageName?.trim().orEmpty()
        if (pkg.isEmpty()) return false
        if (isSensitiveApp(pkg)) return false
        if (allowUnrestricted) return true
        return pkg in permittedPackages || pkg in BROWSER_PACKAGES || pkg in LAUNCHER_PACKAGES
    }

    fun resolveAppPackage(appNameOrPackage: String?): String? {
        val raw = appNameOrPackage?.trim()?.lowercase().orEmpty()
        if (raw.isEmpty()) return null
        if (raw.contains('.') && !raw.contains(' ')) return raw
        APP_ALIAS_PACKAGES[raw]?.let { return it }
        return APP_ALIAS_PACKAGES.entries.firstOrNull { raw.contains(it.key) }?.value
    }

    fun isPointInsidePasswordBounds(
        xPx: Float,
        yPx: Float,
        elements: List<UiElementSummary>,
    ): Boolean {
        return elements.any { el ->
            el.isPassword &&
                xPx >= el.left && xPx <= el.right &&
                yPx >= el.top && yPx <= el.bottom
        }
    }

    fun isPointInsideRect(
        xNorm: Int,
        yNorm: Int,
        rectNorm: IntArray?,
    ): Boolean {
        if (rectNorm == null || rectNorm.size != 4) return false
        return xNorm in rectNorm[0]..rectNorm[2] && yNorm in rectNorm[1]..rectNorm[3]
    }

    fun stripWakeWordPrefix(spoken: String, assistantName: String = "Peter"): String {
        val cleaned = spoken.trim()
        val extra = assistantName.trim().takeIf { it.isNotEmpty() }?.let { Regex.escape(it) }
        val names = listOfNotNull("peter", "babis", "bhavish", "bhavishya", extra)
            .distinct()
            .joinToString("|")
        val stripped = cleaned.replace(
            Regex("^(?i)(?:hey\\s+|ok\\s+|okay\\s+)?(?:$names)[,.:\\s]+"),
            "",
        ).trim()
        return stripped.ifEmpty { cleaned }
    }

    private val STRICT_PAYMENT_HINTS = listOf(
        "payment",
        "upi",
        "cvv",
        "confirm payment",
        "proceed to pay",
        "pay now",
        "pay ₹",
        "pay rs",
        "card number",
        "debit card",
        "credit card",
        "net banking",
        "netbanking",
        "wallet",
        "expiry",
        "enter pin",
        "upi pin",
        "verify payment",
        "checkout",
    )

    private val CAPTCHA_HINTS = listOf(
        "enter captcha",
        "captcha",
        "verify you are human",
        "i'm not a robot",
        "not a robot",
        "recaptcha",
        "hcaptcha",
        "enter the characters",
        "enter security code",
    )

    private val OTP_HINTS = listOf(
        "enter otp",
        "enter the otp",
        "otp validation",
        "verify otp",
        "resend otp",
        "otp expires",
        "one time password",
        "send otp",
    )

    private val LOADING_HINTS = listOf(
        "loading",
        "please wait",
        "fetching",
        "processing",
        "redirecting",
        "generating",
    )

    private val WAITING_STATUS_CYCLE = listOf(
        "थोड़ा load हो रहा है…",
        "बस लोड होने का इंतज़ार है…",
        "Slow app. Tea break?",
        "Taking a bit longer…",
        "अभी भी इसी पर लगा हूँ…",
    )

    private val FILE_NAME_REGEX =
        Regex("(?i)([A-Za-z0-9._-]{3,80}\\.(?:pdf|png|jpg|jpeg|docx|xlsx|csv|zip))")

    /**
     * True when the screen belongs to a banking/UPI app or explicitly shows
     * financial checkout/payment elements (hard security stop — never tap).
     */
    fun isStrictPaymentScreen(screen: ScreenContextSummary): Boolean {
        if (isSensitiveApp(screen.packageName)) return true
        val joined = screen.elements
            .mapNotNull { it.label?.lowercase() }
            .joinToString(" | ")
        if (joined.isEmpty()) return false
        return STRICT_PAYMENT_HINTS.any { joined.contains(it) }
    }

    /**
     * Detects a CAPTCHA / anti-bot verification gate. Peter never solves or
     * bypasses CAPTCHAs; instead it pauses cleanly for the user to complete it.
     */
    fun detectCaptchaOrHumanGate(screen: ScreenContextSummary): String? {
        val joined = screen.elements
            .mapNotNull { it.label?.lowercase() }
            .joinToString(" | ")
        if (joined.isEmpty()) return null
        val matched = CAPTCHA_HINTS.firstOrNull { joined.contains(it) } ?: return null
        return "स्क्रीन पर Captcha ($matched) दिख रहा है — सुरक्षा के लिए इसे खुद भरें, फिर 'हो गया' बोलें या Continue दबाएं।"
    }

    /**
     * Detects an OTP verification step on a non-payment portal. Peter never
     * reads SMS OTPs or types into OTP fields; it pauses for the user and resumes.
     */
    fun detectOtpScreen(screen: ScreenContextSummary): String? {
        val joined = screen.elements
            .mapNotNull { it.label?.lowercase() }
            .joinToString(" | ")
        if (joined.isEmpty()) return null
        val matched = OTP_HINTS.firstOrNull { joined.contains(it) } ?: return null
        return "स्क्रीन पर OTP स्टेप ($matched) है — सुरक्षा के लिए इसे खुद पूरा करें, फिर 'हो गया' बोलें या Continue दबाएं।"
    }

    /**
     * True when a portal/app is visibly loading with very few actionable buttons.
     */
    fun detectLoadingScreen(screen: ScreenContextSummary): Boolean {
        val hasProgress = screen.elements.any {
            it.className?.endsWith("ProgressBar") == true
        }
        val labels = screen.elements.mapNotNull { it.label?.trim()?.lowercase() }
        val hasLoadingText = labels.any { lbl ->
            LOADING_HINTS.any { hint -> lbl == hint || lbl.contains(hint) }
        }
        if (!hasProgress && !hasLoadingText) return false
        val realClickables = screen.elements.count { el ->
            el.clickable && !el.label.isNullOrBlank() &&
                el.label.lowercase() !in setOf("home", "back", "more options", "switch or close tabs")
        }
        return realClickables <= 4
    }

    fun pickWaitingStatusHi(waitStreak: Int): String {
        val idx = waitStreak.coerceAtLeast(0).coerceAtMost(WAITING_STATUS_CYCLE.lastIndex)
        return WAITING_STATUS_CYCLE[idx]
    }

    /**
     * Extracts a newly downloaded document name or completion descriptor from
     * Chrome/app banners so follow-up commands ("ye dono document bhej do")
     * know exactly which files were just saved.
     */
    fun detectDownloadedArtifact(screen: ScreenContextSummary): String? {
        val labels = screen.elements.mapNotNull { it.label?.trim()?.takeIf { s -> s.isNotEmpty() } }
        if (labels.isEmpty()) return null
        val joinedLow = labels.joinToString(" | ").lowercase()
        val hasDownloadSignal = joinedLow.contains("file downloaded") ||
            joinedLow.contains("successfully downloaded") ||
            joinedLow.contains("download complete") ||
            joinedLow.contains("downloaded to") ||
            joinedLow.contains("download file again")
        for (lbl in labels) {
            val match = FILE_NAME_REGEX.find(lbl)
            if (match != null && (hasDownloadSignal || lbl.lowercase().contains(".pdf"))) {
                return match.groupValues[1]
            }
        }
        if (!hasDownloadSignal) return null
        return when {
            joinedLow.contains("eaadhaar") || joinedLow.contains("aadhaar") -> "eAadhaar PDF"
            joinedLow.contains("e-pan") || joinedLow.contains("epan") || joinedLow.contains("pan") -> "e-PAN PDF"
            else -> "Downloaded document"
        }
    }

    fun detectScreenAdOrError(screen: ScreenContextSummary): String? {
        val joined = screen.elements
            .mapNotNull { it.label?.lowercase() }
            .joinToString(" | ")
        if (joined.isEmpty()) return null
        val dnsErrorHints = listOf(
            "this site can't be reached",
            "dns_probe_",
            "err_name_not_resolved",
            "err_connection_",
            "webpage not available",
        )
        dnsErrorHints.firstOrNull { joined.contains(it) }?.let { matched ->
            return "Chrome is showing a network/DNS error page (matched '$matched'). Do NOT press BACK if this may exit Chrome — use WEB_SEARCH or OPEN_URL directly to navigate to the right site."
        }
        val adRedirectHints = listOf(
            "7-day trial",
            "use vpn to watch",
            "toggle-vpn",
        )
        val matchedAd = adRedirectHints.firstOrNull { joined.contains(it) } ?: return null
        return "Screen appears to be an ad redirect or popup page (matched '$matchedAd'). Use BACK immediately to return to the previous page."
    }

    fun detectStuckOrRedirect(
        previousPackage: String?,
        currentPackage: String?,
        history: List<AgentTurnMemory>,
    ): String? {
        if (history.size >= 2) {
            val last = history[history.size - 1]
            val prev = history[history.size - 2]
            if (last.action == prev.action &&
                last.targetSummary == prev.targetSummary &&
                last.packageName == prev.packageName
            ) {
                return "Last two identical actions (${last.action} on ${last.targetSummary}) did not change the screen. Try a different element, TAP_XY coordinates from the screenshot, SCROLL_DOWN, or BACK."
            }
        }
        val curr = currentPackage.orEmpty()
        if (previousPackage != null &&
            previousPackage in BROWSER_PACKAGES &&
            curr.isNotEmpty() &&
            curr !in BROWSER_PACKAGES &&
            curr == "com.android.vending"
        ) {
            return "A browser click redirected to Play Store ($curr) — likely a popup ad. Execute BACK immediately to return to the browser."
        }
        val recentFailures = history.takeLast(3).count { !it.ok }
        if (recentFailures >= 3) {
            return "Three recent steps failed. Prefer TAP_XY from the visible screenshot, BACK if stuck on a popup/error page, or WEB_SEARCH."
        }
        return null
    }

    fun buildGeminiPrompt(
        goal: String,
        conversationHistory: List<String>,
        screen: ScreenContextSummary,
        stepHistory: List<AgentTurnMemory>,
        overlayBoundsNorm: IntArray?,
        stuckHint: String?,
        assistantName: String = "Peter",
        sessionArtifacts: List<String> = emptyList(),
    ): String {
        val sb = StringBuilder()
        sb.appendLine("You are $assistantName, an autonomous, helpful, safe Android phone voice agent speaking natural Hindi/Hinglish.")
        sb.appendLine("User's current goal: \"$goal\"")
        if (conversationHistory.isNotEmpty()) {
            sb.appendLine("Recent conversation context:")
            conversationHistory.takeLast(6).forEach { sb.appendLine("- $it") }
        }
        if (sessionArtifacts.isNotEmpty()) {
            sb.appendLine("Recently downloaded/saved files in this session:")
            sessionArtifacts.takeLast(6).forEach { sb.appendLine("- $it") }
        }
        sb.appendLine()
        sb.appendLine("Current phone screen state:")
        sb.appendLine("- Foreground package: ${screen.packageName.ifEmpty { "unknown" }}")
        sb.appendLine("- Screen available: ${screen.available} (${screen.screenWidth}x${screen.screenHeight}px)")
        sb.appendLine("- Payment/sensitive screen detected: ${screen.isPaymentScreen}")
        if (overlayBoundsNorm != null && overlayBoundsNorm.size == 4) {
            sb.appendLine("- AVOID tapping inside Peter's floating overlay area: norm box [${overlayBoundsNorm[0]}, ${overlayBoundsNorm[1]}, ${overlayBoundsNorm[2]}, ${overlayBoundsNorm[3]}] (0..1000).")
        }
        sb.appendLine()
        sb.appendLine("Visible UI elements (coordinates normalized 0..1000 as @(x,y)):")
        if (screen.elements.isEmpty()) {
            sb.appendLine("(No accessibility nodes exposed — rely on the screenshot if present, or OPEN_APP / WEB_SEARCH / BACK / TAP_XY.)")
        } else {
            screen.elements.take(85).forEach { el ->
                sb.appendLine(el.toPromptLine(screen.screenWidth, screen.screenHeight))
            }
        }
        if (stepHistory.isNotEmpty()) {
            sb.appendLine()
            sb.appendLine("Recent steps already taken:")
            stepHistory.takeLast(8).forEach { h ->
                sb.appendLine("- Step ${h.step} [${h.packageName}] ${h.action} (${h.targetSummary}) -> ${if (h.ok) "OK" else "FAIL"}: ${h.result}")
            }
        }
        if (!stuckHint.isNullOrBlank()) {
            sb.appendLine()
            sb.appendLine("IMPORTANT RECOVERY HINT: $stuckHint")
        }
        sb.appendLine()
        sb.appendLine("Rules:")
        sb.appendLine("1. Choose ONE next best action toward completing the goal quickly and cleanly.")
        sb.appendLine("2. MULTI-TASK GOALS: If the user asked for 2+ things (e.g., download Document A AND Document B, or send 2 files on WhatsApp), complete EVERY part sequentially before returning DONE.")
        sb.appendLine("3. POPUP / ERROR RECOVERY: If an ad popup or VPN/promo redirect appears in the browser, use BACK to escape it. If Chrome shows 'This site can't be reached' / DNS error on an old tab, use WEB_SEARCH or OPEN_URL directly instead of BACK. If Chrome asks 'Download file again?', click 'Download again'.")
        sb.appendLine("4. LOADING PATIENCE: If a web portal shows a Loading/Please wait spinner, return WAIT (wait_ms: 2000) with a friendly status_hi like \"बस लोड होने का इंतज़ार है…\" instead of misclicking.")
        sb.appendLine("5. FULL SCREEN & VIDEO CONTROLS: For 'full screen' on any video player (YouTube, Chrome, OTT), if controls are hidden, TAP_XY @(500,260) to reveal controls, then CLICK_NODE or TAP_XY on the fullscreen/expand icon.")
        sb.appendLine("6. DIRECT NAVIGATION & WEB FORMS: Use WEB_SEARCH, OPEN_URL, or OPEN_APP directly when starting a new search/app. For Chrome/WebView HTML form inputs without an editable target_id, TAP_XY the field first and then call TYPE_TEXT (it types into the focused input with clipboard-paste fallback).")
        sb.appendLine("7. SAFETY & HUMAN HAND-OFF: NEVER solve or click through a CAPTCHA / 'verify you are human', NEVER type passwords, OTPs, or payment details. If you encounter a CAPTCHA, OTP prompt, or login/password gate on a non-payment portal, immediately return PAUSE_FOR_USER with a polite Hindi confirm_prompt_hi so the user can complete it manually and tap Continue.")
        sb.appendLine("8. WHATSAPP & DOCUMENT SHARING: Before sending external WhatsApp messages/documents, ask ASK_CONFIRM once. After approval, try SHARE_FILE (app:\"com.whatsapp\", text:\"<doc/filename>\") or open WhatsApp -> search contact -> tap contact -> tap Attach (paperclip) -> Document -> pick the recent PDF -> tap Send, repeating for each requested file.")
        sb.appendLine("9. Keep status_hi short (<= 55 chars) in natural Hindi/Hinglish for the live pill, e.g. \"Chrome खोल रहा हूँ\", \"फॉर्म भर रहा हूँ\", \"Adarsh को PDF भेज रहा हूँ\".")
        sb.appendLine("10. When ALL parts of the goal are visibly achieved on screen, return DONE with a clear, friendly Hindi/Hinglish reply_hi.")
        sb.appendLine()
        sb.appendLine("Respond ONLY with valid JSON matching this schema:")
        sb.appendLine("""{"action":"OPEN_APP|OPEN_URL|WEB_SEARCH|SHARE_FILE|CLICK_NODE|TAP_XY|TYPE_TEXT|SCROLL_DOWN|SCROLL_UP|SWIPE|BACK|HOME|WAIT|PAUSE_FOR_USER|ASK_CONFIRM|DONE|FAIL","status_hi":"...","target_id":"...","x":500,"y":500,"x2":500,"y2":200,"text":"...","submit":true,"app":"chrome","url":"https://...","wait_ms":1200,"confirm_prompt_hi":"...","reply_hi":"..."}""")
        return sb.toString()
    }

    fun buildGeminiRequestJson(
        prompt: String,
        screenshotJpegBase64: String? = null,
    ): String = buildString {
        append("{\"contents\":[{\"parts\":[")
        append("{\"text\":").append(jsonEscape(prompt)).append('}')
        if (!screenshotJpegBase64.isNullOrBlank()) {
            append(",{\"inline_data\":{\"mime_type\":\"image/jpeg\",\"data\":")
            append(jsonEscape(screenshotJpegBase64.trim()))
            append("}}")
        }
        append("]}],\"generationConfig\":{\"temperature\":0.2,\"maxOutputTokens\":512,\"responseMimeType\":\"application/json\"}}")
    }

    fun buildGeminiChatRequestJson(prompt: String): String = buildString {
        append("{\"contents\":[{\"parts\":[")
        append("{\"text\":").append(jsonEscape(prompt)).append('}')
        append("]}],\"generationConfig\":{\"temperature\":0.4,\"maxOutputTokens\":300}}")
    }

    fun buildBackendRequestJson(
        goal: String,
        conversationHistory: List<String>,
        screen: ScreenContextSummary,
        stepHistory: List<AgentTurnMemory>,
        screenshotJpegBase64: String?,
        stuckHint: String?,
        sessionArtifacts: List<String> = emptyList(),
    ): String = buildString {
        append('{')
        append("\"goal\":").append(jsonEscape(goal)).append(',')
        append("\"conversation_history\":[")
        conversationHistory.takeLast(6).forEachIndexed { idx, s ->
            if (idx > 0) append(',')
            append(jsonEscape(s))
        }
        append("],")
        if (sessionArtifacts.isNotEmpty()) {
            append("\"session_artifacts\":[")
            sessionArtifacts.takeLast(6).forEachIndexed { idx, a ->
                if (idx > 0) append(',')
                append(jsonEscape(a))
            }
            append("],")
        }
        append("\"screen\":").append(screen.toJsonString()).append(',')
        append("\"step_history\":[")
        stepHistory.takeLast(6).forEachIndexed { idx, h ->
            if (idx > 0) append(',')
            append('{')
            append("\"step\":").append(h.step).append(',')
            append("\"action\":").append(jsonEscape(h.action)).append(',')
            append("\"target\":").append(jsonEscape(h.targetSummary)).append(',')
            append("\"result\":").append(jsonEscape(h.result)).append(',')
            append("\"ok\":").append(h.ok).append(',')
            append("\"package_name\":").append(jsonEscape(h.packageName))
            append('}')
        }
        append(']')
        if (!screenshotJpegBase64.isNullOrBlank()) {
            append(",\"screenshot_b64\":").append(jsonEscape(screenshotJpegBase64.trim()))
        }
        if (!stuckHint.isNullOrBlank()) {
            append(",\"stuck_hint\":").append(jsonEscape(stuckHint))
        }
        append('}')
    }

    fun parseActionJson(rawBody: String): PlannedAgentAction {
        val obj = extractActionObject(rawBody)
            ?: return PlannedAgentAction(
                action = PlannedActionType.FAIL,
                statusHi = "समझने में दिक्कत आई",
                replyHi = "Sorry, स्क्रीन का अगला स्टेप समझ नहीं आया।",
            )

        val actionRaw = obj.str("action")?.trim()?.uppercase().orEmpty()
        val action = PlannedActionType.values().firstOrNull { it.name == actionRaw }
            ?: PlannedActionType.FAIL
        val statusHi = obj.str("status_hi")?.trim()
            ?.takeIf { it.isNotEmpty() }
            ?.take(80)
            ?: defaultStatusFor(action)

        return PlannedAgentAction(
            action = action,
            statusHi = statusHi,
            targetId = obj.str("target_id")?.trim()?.ifEmpty { null },
            xNorm = obj.numInt("x")?.coerceIn(0, 1000),
            yNorm = obj.numInt("y")?.coerceIn(0, 1000),
            x2Norm = obj.numInt("x2")?.coerceIn(0, 1000),
            y2Norm = obj.numInt("y2")?.coerceIn(0, 1000),
            text = obj.str("text")?.ifEmpty { null },
            submit = obj.bool("submit") ?: false,
            app = obj.str("app")?.trim()?.ifEmpty { null },
            url = obj.str("url")?.trim()?.ifEmpty { null },
            waitMs = (obj.numInt("wait_ms")?.toLong() ?: 1200L).coerceIn(300L, 5000L),
            confirmPromptHi = obj.str("confirm_prompt_hi")?.trim()?.ifEmpty { null },
            replyHi = obj.str("reply_hi")?.trim()?.ifEmpty { null },
        )
    }

    private fun extractActionObject(rawBody: String): Map<String, JsonValue>? {
        val trimmed = rawBody.trim()
        if (trimmed.isEmpty()) return null

        val topObj = JsonMini.parseObject(trimmed)
        if (topObj != null) {
            if (topObj.containsKey("action")) return topObj
            val nestedPlan = (topObj["plan"] as? JsonValue.Obj)?.fields
            if (nestedPlan != null) return nestedPlan

            val candidateText = (((topObj["candidates"] as? JsonValue.Arr)
                ?.items?.firstOrNull() as? JsonValue.Obj)
                ?.fields?.get("content") as? JsonValue.Obj)
                ?.fields?.let { content ->
                    ((content["parts"] as? JsonValue.Arr)?.items?.firstOrNull() as? JsonValue.Obj)
                        ?.fields?.str("text")
                }
            if (!candidateText.isNullOrBlank()) {
                val stripped = stripMarkdownFences(candidateText)
                JsonMini.parseObject(stripped)?.let { return it }
            }
        }

        val stripped = stripMarkdownFences(trimmed)
        val firstBrace = stripped.indexOf('{')
        val lastBrace = stripped.lastIndexOf('}')
        if (firstBrace < 0 || lastBrace <= firstBrace) return null
        return JsonMini.parseObject(stripped.substring(firstBrace, lastBrace + 1))
    }

    private fun stripMarkdownFences(text: String): String =
        text.trim()
            .removePrefix("```json")
            .removePrefix("```")
            .removeSuffix("```")
            .trim()

    private fun Map<String, JsonValue>.str(key: String): String? =
        (this[key] as? JsonValue.Str)?.value

    private fun Map<String, JsonValue>.numInt(key: String): Int? =
        (this[key] as? JsonValue.Num)?.let { it.asInt() ?: it.asDouble()?.toInt() }

    private fun Map<String, JsonValue>.bool(key: String): Boolean? =
        (this[key] as? JsonValue.Bool)?.value

    private fun defaultStatusFor(action: PlannedActionType): String = when (action) {
        PlannedActionType.OPEN_APP -> "ऐप खोल रहा हूँ…"
        PlannedActionType.OPEN_URL -> "पेज खोल रहा हूँ…"
        PlannedActionType.WEB_SEARCH -> "Google पर search कर रहा हूँ…"
        PlannedActionType.SHARE_FILE -> "फ़ाइल भेज रहा हूँ…"
        PlannedActionType.CLICK_NODE, PlannedActionType.TAP_XY -> "टैप कर रहा हूँ…"
        PlannedActionType.TYPE_TEXT -> "लिख रहा हूँ…"
        PlannedActionType.SCROLL_DOWN -> "नीचे स्क्रॉल कर रहा हूँ…"
        PlannedActionType.SCROLL_UP -> "ऊपर स्क्रॉल कर रहा हूँ…"
        PlannedActionType.SWIPE -> "स्वाइप कर रहा हूँ…"
        PlannedActionType.BACK -> "पीछे जा रहा हूँ…"
        PlannedActionType.HOME -> "होम स्क्रीन पर जा रहा हूँ…"
        PlannedActionType.WAIT -> "थोड़ा load हो रहा है…"
        PlannedActionType.PAUSE_FOR_USER -> "आपका इनपुट चाहिए…"
        PlannedActionType.ASK_CONFIRM -> "आपकी permission चाहिए…"
        PlannedActionType.DONE -> "हो गया!"
        PlannedActionType.FAIL -> "नहीं हो पाया"
    }

    fun offlineFallbackPlan(
        goal: String,
        screen: ScreenContextSummary,
        history: List<AgentTurnMemory>,
    ): PlannedAgentAction {
        val low = goal.trim().lowercase()
        detectCaptchaOrHumanGate(screen)?.let { prompt ->
            return PlannedAgentAction(
                action = PlannedActionType.PAUSE_FOR_USER,
                statusHi = "Captcha खुद भरें",
                confirmPromptHi = prompt,
            )
        }
        detectOtpScreen(screen)?.let { prompt ->
            return PlannedAgentAction(
                action = PlannedActionType.PAUSE_FOR_USER,
                statusHi = "OTP खुद डालें",
                confirmPromptHi = prompt,
            )
        }
        if (detectLoadingScreen(screen)) {
            val waitCount = history.takeLastWhile { it.action == "WAIT" }.size
            return PlannedAgentAction(
                action = PlannedActionType.WAIT,
                statusHi = pickWaitingStatusHi(waitCount),
                waitMs = 2000L,
            )
        }
        if (history.isNotEmpty() &&
            history.last().ok &&
            history.last().action != "WAIT" &&
            history.last().targetSummary != "@(500,260)"
        ) {
            return PlannedAgentAction(
                action = PlannedActionType.DONE,
                statusHi = "हो गया",
                replyHi = "मैंने आपका काम कर दिया है (${history.last().targetSummary})।",
            )
        }
        if (low.contains("download")) {
            val dlBtn = screen.elements.firstOrNull { el ->
                el.clickable && !el.isPassword &&
                    el.label?.lowercase()?.let {
                        it == "download again" || it == "download" || it.contains("download pdf")
                    } == true
            }
            if (dlBtn != null) {
                return PlannedAgentAction(
                    action = PlannedActionType.CLICK_NODE,
                    statusHi = "डाउनलोड शुरू कर रहा हूँ…",
                    targetId = dlBtn.id,
                )
            }
        }
        if (low.contains("back") || low.contains("peeche") || low.contains("piche")) {
            return PlannedAgentAction(PlannedActionType.BACK, "पीछे जा रहा हूँ…")
        }
        if (low.contains("home")) {
            return PlannedAgentAction(PlannedActionType.HOME, "होम स्क्रीन पर जा रहा हूँ…")
        }
        if (low.contains("scroll up") || low.contains("upar")) {
            return PlannedAgentAction(PlannedActionType.SCROLL_UP, "ऊपर स्क्रॉल कर रहा हूँ…")
        }
        if (low.contains("scroll") || low.contains("neeche") || low.contains("niche")) {
            return PlannedAgentAction(PlannedActionType.SCROLL_DOWN, "नीचे स्क्रॉल कर रहा हूँ…")
        }
        if (low.contains("full screen") ||
            low.contains("fullscreen") ||
            low.contains("full-screen") ||
            low.contains("bada kar") ||
            low.contains("maximize")
        ) {
            val fs = screen.elements.firstOrNull { el ->
                val l = el.label?.lowercase().orEmpty()
                !el.isPassword && (
                    l.contains("full screen") ||
                        l.contains("fullscreen") ||
                        l.contains("full_screen") ||
                        l.contains("enter full") ||
                        l.contains("maximize") ||
                        l.contains("expand")
                    )
            }
            if (fs != null) {
                return PlannedAgentAction(
                    action = PlannedActionType.CLICK_NODE,
                    statusHi = "फुल स्क्रीन कर रहा हूँ…",
                    targetId = fs.id,
                    replyHi = "मैंने वीडियो को फुल स्क्रीन कर दिया है।",
                )
            }
            val isMediaOrBrowser = screen.packageName in BROWSER_PACKAGES ||
                screen.packageName == "com.google.android.youtube" ||
                screen.packageName.contains("player") ||
                screen.packageName.contains("hotstar")
            if (isMediaOrBrowser && history.none { it.targetSummary == "@(500,260)" }) {
                return PlannedAgentAction(
                    action = PlannedActionType.TAP_XY,
                    statusHi = "प्लेयर कंट्रोल खोल रहा हूँ…",
                    xNorm = 500,
                    yNorm = 260,
                )
            }
        }
        for ((alias, pkg) in APP_ALIAS_PACKAGES) {
            if ((low.contains("open $alias") || low.contains("$alias kholo") || low.contains("$alias khol")) &&
                screen.packageName != pkg
            ) {
                return PlannedAgentAction(
                    action = PlannedActionType.OPEN_APP,
                    statusHi = "$alias खोल रहा हूँ…",
                    app = pkg,
                )
            }
        }
        if (low.contains("search ") || low.contains("google par") || low.contains("dhund")) {
            val cleaned = goal.replace(Regex("(?i)^(search|google par|dhundo|dhundho)\\s*"), "").trim()
            if (cleaned.isNotEmpty()) {
                return PlannedAgentAction(
                    action = PlannedActionType.WEB_SEARCH,
                    statusHi = "Google पर '$cleaned' search कर रहा हूँ…",
                    text = cleaned,
                )
            }
        }
        val words = low.split(Regex("\\s+")).filter { it.length > 2 }
        val matched = screen.elements.firstOrNull { el ->
            el.clickable && !el.isPassword && el.label != null &&
                words.any { w -> el.label.lowercase().contains(w) }
        }
        if (matched != null) {
            return PlannedAgentAction(
                action = PlannedActionType.CLICK_NODE,
                statusHi = "'${matched.label}' खोल रहा हूँ…",
                targetId = matched.id,
            )
        }
        return PlannedAgentAction(
            action = PlannedActionType.FAIL,
            statusHi = "AI key या backend चाहिए",
            replyHi = "इस मल्टी-स्टेप काम के लिए Phone Agent Settings में Gemini API key डालें या Termux Peter (--dashboard) चालू करें।",
        )
    }
}
