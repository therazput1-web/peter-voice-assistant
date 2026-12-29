package com.peter.voiceassistant.overlay

import com.peter.voiceassistant.agent.AgentTurnMemory
import com.peter.voiceassistant.agent.PhoneAgentProtocol
import com.peter.voiceassistant.agent.PlannedActionType
import com.peter.voiceassistant.agent.ScreenContextSummary
import com.peter.voiceassistant.agent.UiElementSummary
import com.peter.voiceassistant.dashboard.JsonMini
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertTrue
import org.junit.Test

class OverlayAndPhoneAgentTest {

    @Test
    fun `conversation stop words recognised in Hinglish and English`() {
        assertTrue(ConversationSignals.shouldStopConversation("bye"))
        assertTrue(ConversationSignals.shouldStopConversation("Ok bye peter"))
        assertTrue(ConversationSignals.shouldStopConversation("band karo"))
        assertTrue(ConversationSignals.shouldStopConversation("bas karo"))
        assertFalse(ConversationSignals.shouldStopConversation("Ramayan movie laga do"))
    }

    @Test
    fun `screen tasks and local skills route accurately`() {
        assertTrue(ConversationSignals.isScreenOrAppTask("yaar Ramayan movie dekhna hai jaldi laga do"))
        assertTrue(ConversationSignals.isScreenOrAppTask("ek kaam karo isko full screen kar do"))
        assertTrue(ConversationSignals.isScreenOrAppTask("landscape karo ya bada karo"))
        assertTrue(ConversationSignals.isScreenOrAppTask("Chrome kholo aur search karo"))
        assertFalse(ConversationSignals.isScreenOrAppTask("aaj ka mausam kaisa hai"))
        assertTrue(ConversationSignals.isLocalSkillPriority("aaj ka mausam kaisa hai"))
        assertFalse(ConversationSignals.isLocalSkillPriority("YouTube par video play karo"))
    }

    @Test
    fun `sensitive banking apps are always blocked even when unrestricted`() {
        assertTrue(PhoneAgentProtocol.isSensitiveApp("com.phonepe.app"))
        assertTrue(PhoneAgentProtocol.isSensitiveApp("net.one97.paytm"))
        assertFalse(PhoneAgentProtocol.isPackageAllowed("com.phonepe.app", allowUnrestricted = true))
        assertTrue(PhoneAgentProtocol.isPackageAllowed("com.android.chrome", allowUnrestricted = false))
        assertFalse(PhoneAgentProtocol.isPackageAllowed("com.example.random", allowUnrestricted = false))
        assertTrue(PhoneAgentProtocol.isPackageAllowed("com.example.random", allowUnrestricted = true))
    }

    @Test
    fun `password bounds guard blocks coordinate taps inside password inputs`() {
        val elements = listOf(
            UiElementSummary("0/0", "EditText", null, true, true, true, 100, 300, 900, 420),
            UiElementSummary("0/1", "Button", "Search", true, false, false, 100, 500, 900, 620),
        )
        assertTrue(PhoneAgentProtocol.isPointInsidePasswordBounds(500f, 360f, elements))
        assertFalse(PhoneAgentProtocol.isPointInsidePasswordBounds(500f, 560f, elements))
    }

    @Test
    fun `parses Gemini envelope with markdown fenced JSON and clamps coords`() {
        val raw = """
            {
              "candidates": [{
                "content": {
                  "parts": [{
                    "text": "```json\n{\"action\":\"TAP_XY\",\"status_hi\":\"फुल स्क्रीन कर रहा हूँ\",\"x\":1250,\"y\":820}\n```"
                  }]
                }
              }]
            }
        """.trimIndent()
        val parsed = PhoneAgentProtocol.parseActionJson(raw)
        assertEquals(PlannedActionType.TAP_XY, parsed.action)
        assertEquals(1000, parsed.xNorm)
        assertEquals(820, parsed.yNorm)
        assertEquals("फुल स्क्रीन कर रहा हूँ", parsed.statusHi)
    }

    @Test
    fun `parses backend plan envelope cleanly`() {
        val raw = """{"plan":{"action":"DONE","status_hi":"हो गया","reply_hi":"वीडियो चल गया है।"}}"""
        val parsed = PhoneAgentProtocol.parseActionJson(raw)
        assertEquals(PlannedActionType.DONE, parsed.action)
        assertEquals("वीडियो चल गया है।", parsed.replyHi)
    }

    @Test
    fun `request json builders produce valid parseable JSON with escaping`() {
        val screen = ScreenContextSummary(
            packageName = "com.android.chrome",
            available = true,
            isPaymentScreen = false,
            screenWidth = 1080,
            screenHeight = 2400,
            elements = listOf(
                UiElementSummary("0/1", "Button", "Play \"Ramayan\"", true, false, false, 10, 20, 300, 120),
            ),
        )
        val req = PhoneAgentProtocol.buildGeminiRequestJson("Line 1\nLine \"2\"", "AAAA")
        assertNotNull(JsonMini.parseObject(req))
        val backendReq = PhoneAgentProtocol.buildBackendRequestJson(
            goal = "play movie",
            conversationHistory = listOf("User: hi"),
            screen = screen,
            stepHistory = listOf(AgentTurnMemory(1, "WEB_SEARCH", "Ramayan", "Opened", true, "com.android.chrome")),
            screenshotJpegBase64 = "BBBB",
            stuckHint = null,
        )
        assertNotNull(JsonMini.parseObject(backendReq))
    }

    @Test
    fun `detects play store popup redirect from browser`() {
        val hint = PhoneAgentProtocol.detectStuckOrRedirect(
            previousPackage = "com.android.chrome",
            currentPackage = "com.android.vending",
            history = emptyList(),
        )
        assertNotNull(hint)
        assertTrue(hint!!.contains("BACK"))
    }

    @Test
    fun `strips wake word prefix and detects browser error or vpn ad pages`() {
        assertEquals(
            "ek kaam karo isko full screen kar do",
            PhoneAgentProtocol.stripWakeWordPrefix("Hey Peter, ek kaam karo isko full screen kar do"),
        )
        assertEquals(
            "Ramayan movie laga do",
            PhoneAgentProtocol.stripWakeWordPrefix("Hey Babis Ramayan movie laga do"),
        )
        val adScreen = ScreenContextSummary(
            packageName = "com.android.chrome",
            available = true,
            isPaymentScreen = false,
            screenWidth = 1080,
            screenHeight = 2400,
            elements = listOf(
                UiElementSummary("0/1", "TextView", "Use VPN to Watch Blocked Sports Live", false, false, false, 0, 0, 500, 100),
                UiElementSummary("0/2", "Button", "7-day Trial", true, false, false, 0, 200, 500, 300),
            ),
        )
        val adHint = PhoneAgentProtocol.detectScreenAdOrError(adScreen)
        assertNotNull(adHint)
        assertTrue(adHint!!.contains("BACK"))
    }

    @Test
    fun `fullscreen wakes hidden video controls first then clicks revealed button`() {
        val hiddenScreen = ScreenContextSummary(
            packageName = "com.android.chrome",
            available = true,
            isPaymentScreen = false,
            screenWidth = 1080,
            screenHeight = 2400,
            elements = emptyList(),
        )
        val step1 = PhoneAgentProtocol.offlineFallbackPlan(
            "isko full screen kar do",
            hiddenScreen,
            emptyList(),
        )
        assertEquals(PlannedActionType.TAP_XY, step1.action)
        assertEquals(500, step1.xNorm)
        assertEquals(260, step1.yNorm)

        val revealedScreen = hiddenScreen.copy(
            elements = listOf(
                UiElementSummary("0/4", "ImageButton", "fullscreen_button", true, false, false, 900, 500, 1020, 620),
            ),
        )
        val step2 = PhoneAgentProtocol.offlineFallbackPlan(
            "isko full screen kar do",
            revealedScreen,
            listOf(AgentTurnMemory(1, "TAP_XY", "@(500,260)", "Tapped", true, "com.android.chrome")),
        )
        assertEquals(PlannedActionType.CLICK_NODE, step2.action)
        assertEquals("0/4", step2.targetId)
    }
}
