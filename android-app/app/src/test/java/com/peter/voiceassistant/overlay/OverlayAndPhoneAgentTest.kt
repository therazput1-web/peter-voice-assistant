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
        assertTrue(
            ConversationSignals.isScreenOrAppTask(
                "ek kaam karo mera Aadhaar card download kar do aur PAN card bhi",
            ),
        )
        assertTrue(
            ConversationSignals.isScreenOrAppTask(
                "ab ek kaam karo ye dono document Adarsh ko bhej do WhatsApp par",
            ),
        )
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

        val dnsScreen = adScreen.copy(
            elements = listOf(
                UiElementSummary("0/1", "TextView", "This site can't be reached", false, false, false, 0, 100, 900, 200),
                UiElementSummary("0/2", "TextView", "DNS_PROBE_FINISHED_NXDOMAIN", false, false, false, 0, 220, 900, 300),
            ),
        )
        val dnsHint = PhoneAgentProtocol.detectScreenAdOrError(dnsScreen)
        assertNotNull(dnsHint)
        assertTrue(dnsHint!!.contains("WEB_SEARCH") && dnsHint.contains("OPEN_URL"))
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

    @Test
    fun `resume signals and contextual mascot badges work accurately`() {
        assertTrue(ConversationSignals.isResumeSignal("ho gaya"))
        assertTrue(ConversationSignals.isResumeSignal("continue"))
        assertTrue(ConversationSignals.isResumeSignal("done kar diya"))
        assertFalse(ConversationSignals.isResumeSignal("nahi"))

        assertEquals(
            MascotActivityBadge.HEADPHONES,
            ConversationSignals.inferActivityBadge(AgentVisualState.LISTENING, "Boliye…"),
        )
        assertEquals(
            MascotActivityBadge.SHIELD_PAUSE,
            ConversationSignals.inferActivityBadge(AgentVisualState.WAITING_USER, "आपकी बारी"),
        )
        assertEquals(
            MascotActivityBadge.CLOCK,
            ConversationSignals.inferActivityBadge(
                AgentVisualState.THINKING,
                "बस लोड होने का इंतज़ार है…",
                "com.android.chrome",
            ),
        )
        assertEquals(
            MascotActivityBadge.CHAT,
            ConversationSignals.inferActivityBadge(
                AgentVisualState.ACTING,
                "Adarsh को PDF भेज रहा हूँ",
                "com.whatsapp",
            ),
        )
        assertEquals(
            MascotActivityBadge.LAPTOP,
            ConversationSignals.inferActivityBadge(
                AgentVisualState.ACTING,
                "फॉर्म भर रहा हूँ",
                "com.android.chrome",
            ),
        )
        assertEquals(
            MascotActivityBadge.CHECKMARK,
            ConversationSignals.inferActivityBadge(AgentVisualState.SPEAKING, "Done"),
        )
    }

    @Test
    fun `captcha and otp portals trigger safe PAUSE_FOR_USER while payments stay strictly blocked`() {
        val captchaScreen = ScreenContextSummary(
            packageName = "com.android.chrome",
            available = true,
            isPaymentScreen = false,
            screenWidth = 1080,
            screenHeight = 2400,
            elements = listOf(
                UiElementSummary("0/1", "EditText", "Enter Aadhaar Number", true, true, false, 0, 200, 900, 320),
                UiElementSummary("0/2", "EditText", "Enter Captcha", true, true, false, 0, 400, 900, 520),
            ),
        )
        assertFalse(PhoneAgentProtocol.isStrictPaymentScreen(captchaScreen))
        assertNotNull(PhoneAgentProtocol.detectCaptchaOrHumanGate(captchaScreen))
        val captchaPlan = PhoneAgentProtocol.offlineFallbackPlan(
            "mera aadhar card download kar do",
            captchaScreen,
            emptyList(),
        )
        assertEquals(PlannedActionType.PAUSE_FOR_USER, captchaPlan.action)

        val otpScreen = captchaScreen.copy(
            elements = listOf(
                UiElementSummary("0/1", "TextView", "OTP Validation", false, false, false, 0, 100, 900, 200),
                UiElementSummary("0/2", "EditText", "Enter the OTP", true, true, false, 0, 300, 900, 420),
            ),
        )
        assertFalse(PhoneAgentProtocol.isStrictPaymentScreen(otpScreen))
        assertNotNull(PhoneAgentProtocol.detectOtpScreen(otpScreen))
        assertEquals(
            PlannedActionType.PAUSE_FOR_USER,
            PhoneAgentProtocol.offlineFallbackPlan("download pan", otpScreen, emptyList()).action,
        )

        val paymentScreen = captchaScreen.copy(
            elements = listOf(
                UiElementSummary("0/1", "Button", "Proceed to Pay ₹499 via UPI", true, false, false, 0, 600, 900, 720),
            ),
        )
        assertTrue(PhoneAgentProtocol.isStrictPaymentScreen(paymentScreen))
    }

    @Test
    fun `detects loading screens, downloaded files, and parses SHARE_FILE with session artifacts`() {
        val loadingScreen = ScreenContextSummary(
            packageName = "com.android.chrome",
            available = true,
            isPaymentScreen = false,
            screenWidth = 1080,
            screenHeight = 2400,
            elements = listOf(
                UiElementSummary("0/0", "android.widget.ProgressBar", "Loading", false, false, false, 400, 800, 680, 1080),
            ),
        )
        assertTrue(PhoneAgentProtocol.detectLoadingScreen(loadingScreen))
        assertEquals("Slow app. Tea break?", PhoneAgentProtocol.pickWaitingStatusHi(2))
        val waitPlan = PhoneAgentProtocol.offlineFallbackPlan("download pan", loadingScreen, emptyList())
        assertEquals(PlannedActionType.WAIT, waitPlan.action)

        val downloadedScreen = loadingScreen.copy(
            elements = listOf(
                UiElementSummary("0/1", "TextView", "File downloaded", false, false, false, 0, 50, 800, 150),
                UiElementSummary("0/2", "TextView", "FO000807193548.pdf", false, false, false, 0, 160, 800, 240),
            ),
        )
        assertEquals("FO000807193548.pdf", PhoneAgentProtocol.detectDownloadedArtifact(downloadedScreen))

        val aadhaarDoneScreen = loadingScreen.copy(
            elements = listOf(
                UiElementSummary("0/1", "TextView", "Your eAadhaar has been successfully downloaded", false, false, false, 0, 200, 900, 320),
            ),
        )
        assertEquals("eAadhaar PDF", PhoneAgentProtocol.detectDownloadedArtifact(aadhaarDoneScreen))

        val shareJson = """{"action":"SHARE_FILE","status_hi":"Adarsh को PDF भेज रहा हूँ","app":"whatsapp","text":"FO000807193548.pdf"}"""
        val parsedShare = PhoneAgentProtocol.parseActionJson(shareJson)
        assertEquals(PlannedActionType.SHARE_FILE, parsedShare.action)
        assertEquals("whatsapp", parsedShare.app)
        assertEquals("FO000807193548.pdf", parsedShare.text)

        val prompt = PhoneAgentProtocol.buildGeminiPrompt(
            goal = "ye dono document Adarsh ko bhej do",
            conversationHistory = emptyList(),
            screen = downloadedScreen,
            stepHistory = emptyList(),
            overlayBoundsNorm = null,
            stuckHint = null,
            sessionArtifacts = listOf("eAadhaar PDF", "FO000807193548.pdf"),
        )
        assertTrue(prompt.contains("eAadhaar PDF"))
        assertTrue(prompt.contains("FO000807193548.pdf"))
        assertTrue(prompt.contains("PAUSE_FOR_USER"))
        assertTrue(prompt.contains("SHARE_FILE"))

        val backendReq = PhoneAgentProtocol.buildBackendRequestJson(
            goal = "send both pdfs",
            conversationHistory = emptyList(),
            screen = downloadedScreen,
            stepHistory = emptyList(),
            screenshotJpegBase64 = null,
            stuckHint = null,
            sessionArtifacts = listOf("eAadhaar PDF"),
        )
        assertNotNull(JsonMini.parseObject(backendReq))
        assertTrue(backendReq.contains("session_artifacts"))
    }
}
