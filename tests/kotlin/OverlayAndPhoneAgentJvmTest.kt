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

    println("OverlayAndPhoneAgentJvmTest: $passed passed, $failed failed")
    if (failed > 0) throw RuntimeException("$failed checks failed")
}
