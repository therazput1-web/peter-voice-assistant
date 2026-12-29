package com.peter.voiceassistant.overlay

import com.peter.voiceassistant.agent.AgentTurnMemory
import com.peter.voiceassistant.agent.PhoneAgentProtocol
import com.peter.voiceassistant.agent.PlannedActionType
import com.peter.voiceassistant.agent.ScreenContextSummary
import com.peter.voiceassistant.agent.UiElementSummary

/**
 * Standalone JVM test runner for Overlay + PhoneAgent pure-Kotlin logic.
 */
fun main() {
    var passed = 0
    var failed = 0
    fun check(name: String, cond: Boolean, detail: String = "") {
        if (cond) {
            passed++
        } else {
            failed++
            println("  [FAIL] $name $detail")
        }
    }

    check("stop words", ConversationSignals.shouldStopConversation("ok bye"))
    check("band karo", ConversationSignals.shouldStopConversation("band karo"))
    check("screen task", ConversationSignals.isScreenOrAppTask("Ramayan movie laga do"))
    check("fullscreen task", ConversationSignals.isScreenOrAppTask("isko full screen kar do"))
    check("local skill", ConversationSignals.isLocalSkillPriority("aaj ka mausam kaisa hai"))
    check("sensitive app blocked", !PhoneAgentProtocol.isPackageAllowed("com.phonepe.app", true))
    check("chrome allowed", PhoneAgentProtocol.isPackageAllowed("com.android.chrome", false))

    val parsed = PhoneAgentProtocol.parseActionJson(
        """{"candidates":[{"content":{"parts":[{"text":"{\"action\":\"TAP_XY\",\"x\":920,\"y\":810}"}]}}]}""",
    )
    check("gemini parse", parsed.action == PlannedActionType.TAP_XY && parsed.xNorm == 920)

    val screen = ScreenContextSummary(
        "com.android.chrome", true, false, 1080, 2400,
        listOf(UiElementSummary("0/1", "Button", "Full screen", true, false, false, 900, 1800, 1020, 1920)),
    )
    val offline = PhoneAgentProtocol.offlineFallbackPlan("full screen kar do", screen, emptyList<AgentTurnMemory>())
    check("offline fullscreen", offline.action == PlannedActionType.CLICK_NODE && offline.targetId == "0/1")
    check(
        "wake prefix strip",
        PhoneAgentProtocol.stripWakeWordPrefix("Hey Peter, isko full screen kar do") == "isko full screen kar do",
    )
    check(
        "download and share task",
        ConversationSignals.isScreenOrAppTask("mera Aadhaar card download kar do aur PAN card bhi") &&
            ConversationSignals.isScreenOrAppTask("ye dono document Adarsh ko WhatsApp par bhej do"),
    )
    check(
        "resume signal",
        ConversationSignals.isResumeSignal("ho gaya") && !ConversationSignals.isResumeSignal("nahi"),
    )
    check(
        "mascot badge clock",
        ConversationSignals.inferActivityBadge(
            AgentVisualState.THINKING,
            "Slow app. Tea break?",
        ) == MascotActivityBadge.CLOCK,
    )
    val captchaScreen = ScreenContextSummary(
        "com.android.chrome", true, false, 1080, 2400,
        listOf(UiElementSummary("0/1", "EditText", "Enter Captcha", true, true, false, 0, 200, 900, 320)),
    )
    check(
        "captcha pauses for user",
        PhoneAgentProtocol.offlineFallbackPlan("download aadhar", captchaScreen, emptyList()).action ==
            PlannedActionType.PAUSE_FOR_USER,
    )
    val pdfScreen = ScreenContextSummary(
        "com.android.chrome", true, false, 1080, 2400,
        listOf(UiElementSummary("0/1", "TextView", "File downloaded FO000807193548.pdf", false, false, false, 0, 100, 900, 200)),
    )
    check(
        "artifact detection",
        PhoneAgentProtocol.detectDownloadedArtifact(pdfScreen) == "FO000807193548.pdf",
    )
    val dnsScreen = ScreenContextSummary(
        "com.android.chrome", true, false, 1080, 2400,
        listOf(UiElementSummary("0/1", "TextView", "This site can't be reached", false, false, false, 0, 100, 900, 200)),
    )
    val dnsHint = PhoneAgentProtocol.detectScreenAdOrError(dnsScreen)
    check(
        "dns error advises direct navigation",
        dnsHint != null && dnsHint.contains("WEB_SEARCH") && dnsHint.contains("OPEN_URL"),
    )

    println("OverlayAndPhoneAgentJvmTest: $passed passed, $failed failed")
    if (failed > 0) throw RuntimeException("$failed checks failed")
}
