package com.peter.voiceassistant.agent

import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.net.Uri
import android.os.Build
import android.util.Base64
import android.util.DisplayMetrics
import android.view.WindowManager
import com.peter.voiceassistant.PeterClient
import com.peter.voiceassistant.accessibility.AccessibilityActionType
import com.peter.voiceassistant.accessibility.PeterAccessibilityService
import com.peter.voiceassistant.overlay.AgentStepEntry
import com.peter.voiceassistant.overlay.AgentVisualState
import java.io.ByteArrayOutputStream
import java.net.URLEncoder
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Autonomous multi-step Android screen & browser agent loop.
 *
 * Bridges [PeterAccessibilityService] (live node tree, API 30+ screenshots,
 * clicks, gesture taps, swipes, typing, back/home) with Gemini Vision (direct
 * API key) or Peter's local `/phone-agent/plan` endpoint, falling back to
 * deterministic offline rules for simple actions.
 */
class PhoneAgentRunner(
    private val context: Context,
    private val serverUrl: String,
    private val dashboardToken: String?,
    private val callbacks: Callbacks,
) {
    interface Callbacks {
        fun onStateChanged(
            state: AgentVisualState,
            statusPill: String,
            step: Int,
            maxSteps: Int,
        )

        fun onOverlayCaptureVisibility(hidden: Boolean)
        fun onOverlayBoundsNorm(): IntArray?
        fun onNeedConfirmation(promptHi: String, decision: (Boolean) -> Unit)
        fun onFinished(replyHi: String, steps: List<AgentStepEntry>, success: Boolean)
    }

    companion object {
        const val MAX_STEPS = 20
        private const val STEP_SETTLE_MS = 750L
    }

    private val cancelled = AtomicBoolean(false)

    fun cancel() {
        cancelled.set(true)
    }

    fun run(rawGoal: String, conversationHistory: List<String>) {
        val goal = PhoneAgentProtocol.stripWakeWordPrefix(rawGoal)
        cancelled.set(false)
        val service = PeterAccessibilityService.instance
        if (service == null || !PeterAccessibilityService.isEnabled(context)) {
            callbacks.onFinished(
                "Phone control ke liye Settings -> Accessibility -> Peter on karo, " +
                    "aur Accessibility settings me actions tick karo.",
                emptyList(),
                false,
            )
            return
        }

        val stepLog = mutableListOf<AgentStepEntry>()
        val memory = mutableListOf<AgentTurnMemory>()
        var previousPackage: String? = null
        val (screenW, screenH) = screenDimensions()

        for (step in 1..MAX_STEPS) {
            if (cancelled.get()) {
                callbacks.onFinished("Theek hai, maine kaam rok diya hai.", stepLog, false)
                return
            }

            callbacks.onStateChanged(
                AgentVisualState.THINKING,
                "स्क्रीन देख रहा हूँ…",
                step,
                MAX_STEPS,
            )

            val rawSnapshot = service.describeScreen()
            val screen = toScreenSummary(rawSnapshot, screenW, screenH)

            if (rawSnapshot.looksLikePaymentScreen) {
                callbacks.onFinished(
                    "Ye payment ya sensitive screen lag rahi hai — security ke liye main yahan kuch tap nahi karunga.",
                    stepLog,
                    false,
                )
                return
            }

            if (PhoneAgentProtocol.isSensitiveApp(screen.packageName)) {
                callbacks.onFinished(
                    "Security ke liye banking/payment app (${screen.packageName}) par autonomous control band hai.",
                    stepLog,
                    false,
                )
                return
            }

            val allowUnrestricted = PhoneAgentSettings.isUnrestrictedAppsEnabled(context)
            val currentPkgAllowed = PhoneAgentProtocol.isPackageAllowed(
                screen.packageName,
                allowUnrestricted = allowUnrestricted,
            )

            val screenshotB64 = captureCompressedScreenshot(service, rawSnapshot.looksLikePaymentScreen)
            if (cancelled.get()) {
                callbacks.onFinished("Theek hai, maine kaam rok diya hai.", stepLog, false)
                return
            }

            val stuckHint = buildString {
                PhoneAgentProtocol.detectScreenAdOrError(screen)?.let { append(it) }
                PhoneAgentProtocol.detectStuckOrRedirect(previousPackage, screen.packageName, memory)
                    ?.let {
                        if (isNotEmpty()) append(" ")
                        append(it)
                    }
                if (!currentPkgAllowed && screen.packageName.isNotEmpty() &&
                    screen.packageName != context.packageName
                ) {
                    if (isNotEmpty()) append(" ")
                    append(
                        "Current app (${screen.packageName}) is not in browser/permitted allowlist — " +
                            "either OPEN_APP/WEB_SEARCH to a permitted/browser app, BACK out, or ask user to enable Unrestricted App Mode.",
                    )
                }
            }.ifBlank { null }

            val plan = requestNextPlan(
                goal = goal,
                conversationHistory = conversationHistory,
                screen = screen,
                memory = memory,
                screenshotB64 = screenshotB64,
                stuckHint = stuckHint,
            )

            if (cancelled.get()) {
                callbacks.onFinished("Theek hai, maine kaam rok diya hai.", stepLog, false)
                return
            }

            when (plan.action) {
                PlannedActionType.DONE -> {
                    val reply = plan.replyHi?.takeIf { it.isNotBlank() }
                        ?: "Maine aapka kaam poora kar diya hai."
                    stepLog.add(AgentStepEntry(step, MAX_STEPS, plan.statusHi, true))
                    callbacks.onFinished(reply, stepLog, true)
                    return
                }
                PlannedActionType.FAIL -> {
                    val reply = plan.replyHi?.takeIf { it.isNotBlank() }
                        ?: "Sorry, ye kaam screen par complete nahi ho paya."
                    stepLog.add(AgentStepEntry(step, MAX_STEPS, plan.statusHi, false))
                    callbacks.onFinished(reply, stepLog, false)
                    return
                }
                PlannedActionType.ASK_CONFIRM -> {
                    val prompt = plan.confirmPromptHi?.takeIf { it.isNotBlank() }
                        ?: "Kya main ye action aage badhaoon?"
                    val approved = awaitUserConfirmation(prompt)
                    if (!approved) {
                        stepLog.add(AgentStepEntry(step, MAX_STEPS, "User ne mana kiya", false))
                        callbacks.onFinished("Theek hai, maine cancel kar diya.", stepLog, false)
                        return
                    }
                    memory.add(
                        AgentTurnMemory(
                            step, "ASK_CONFIRM", prompt, "User approved", true, screen.packageName,
                        ),
                    )
                    continue
                }
                else -> {
                    callbacks.onStateChanged(AgentVisualState.ACTING, plan.statusHi, step, MAX_STEPS)
                    val execResult = executePlanStep(
                        service = service,
                        plan = plan,
                        screen = screen,
                        allowUnrestricted = allowUnrestricted,
                        screenW = screenW,
                        screenH = screenH,
                    )
                    stepLog.add(AgentStepEntry(step, MAX_STEPS, plan.statusHi, execResult.first))
                    memory.add(
                        AgentTurnMemory(
                            step = step,
                            action = plan.action.name,
                            targetSummary = summarizeTarget(plan),
                            result = execResult.second,
                            ok = execResult.first,
                            packageName = screen.packageName,
                        ),
                    )
                    previousPackage = screen.packageName

                    // If an offline deterministic single-shot action already finished cleanly:
                    if (!hasRemotePlanner() && execResult.first && plan.replyHi != null) {
                        callbacks.onFinished(plan.replyHi, stepLog, true)
                        return
                    }
                    sleepInterruptible(if (plan.action == PlannedActionType.WAIT) plan.waitMs else STEP_SETTLE_MS)
                }
            }
        }

        callbacks.onFinished(
            "Maine $MAX_STEPS steps tak try kiya — aage kya karna hai batao.",
            stepLog,
            false,
        )
    }

    private fun hasRemotePlanner(): Boolean {
        if (PhoneAgentSettings.getGeminiApiKey(context).isNotEmpty()) return true
        return serverUrl.isNotBlank() && !dashboardToken.isNullOrBlank()
    }

    private fun requestNextPlan(
        goal: String,
        conversationHistory: List<String>,
        screen: ScreenContextSummary,
        memory: List<AgentTurnMemory>,
        screenshotB64: String?,
        stuckHint: String?,
    ): PlannedAgentAction {
        val geminiKey = PhoneAgentSettings.getGeminiApiKey(context)
        if (geminiKey.isNotEmpty()) {
            val prompt = PhoneAgentProtocol.buildGeminiPrompt(
                goal = goal,
                conversationHistory = conversationHistory,
                screen = screen,
                stepHistory = memory,
                overlayBoundsNorm = callbacks.onOverlayBoundsNorm(),
                stuckHint = stuckHint,
                assistantName = PhoneAgentSettings.getPersonaName(context),
            )
            val reqJson = PhoneAgentProtocol.buildGeminiRequestJson(prompt, screenshotB64)
            val resp = GeminiVisionClient.generatePlan(
                apiKey = geminiKey,
                model = PhoneAgentSettings.getGeminiModel(context),
                requestJson = reqJson,
            )
            if (resp.ok) {
                return PhoneAgentProtocol.parseActionJson(resp.body)
            }
        }

        // Fall back to Termux / Laptop Peter backend (/phone-agent/plan) if connected
        if (serverUrl.isNotBlank()) {
            val backendReq = PhoneAgentProtocol.buildBackendRequestJson(
                goal = goal,
                conversationHistory = conversationHistory,
                screen = screen,
                stepHistory = memory,
                screenshotJpegBase64 = screenshotB64,
                stuckHint = stuckHint,
            )
            val backendResp = PeterClient(serverUrl, dashboardToken).planPhoneStep(backendReq)
            if (!backendResp.isNullOrBlank()) {
                return PhoneAgentProtocol.parseActionJson(backendResp)
            }
        }

        // Deterministic offline fallback
        return PhoneAgentProtocol.offlineFallbackPlan(goal, screen, memory)
    }

    private fun executePlanStep(
        service: PeterAccessibilityService,
        plan: PlannedAgentAction,
        screen: ScreenContextSummary,
        allowUnrestricted: Boolean,
        screenW: Int,
        screenH: Int,
    ): Pair<Boolean, String> {
        val inOwnApp = screen.packageName == context.packageName
        val pkgAllowed = PhoneAgentProtocol.isPackageAllowed(screen.packageName, allowUnrestricted)

        return when (plan.action) {
            PlannedActionType.OPEN_APP -> {
                val pkg = PhoneAgentProtocol.resolveAppPackage(plan.app ?: plan.text)
                    ?: findInstalledAppPackage(plan.app ?: plan.text)
                if (pkg == null) {
                    false to "App not found: ${plan.app ?: plan.text}"
                } else if (!PhoneAgentProtocol.isPackageAllowed(pkg, allowUnrestricted)) {
                    false to "Refused: $pkg requires Unrestricted App Mode in settings"
                } else {
                    launchPackage(pkg)
                }
            }
            PlannedActionType.OPEN_URL -> {
                val url = plan.url?.trim().orEmpty()
                if (!url.startsWith("https://") && !url.startsWith("http://")) {
                    false to "Only http/https URLs are allowed"
                } else {
                    openBrowserUrl(url)
                }
            }
            PlannedActionType.WEB_SEARCH -> {
                val q = (plan.text ?: plan.url).orEmpty().trim()
                if (q.isEmpty()) {
                    false to "Empty search query"
                } else {
                    val encoded = URLEncoder.encode(q, "UTF-8")
                    openBrowserUrl("https://www.google.com/search?q=$encoded")
                }
            }
            PlannedActionType.BACK -> toExecPair(
                service.performAction(
                    PeterAccessibilityService.ActionRequest(
                        AccessibilityActionType.GLOBAL_BACK, null, null,
                    ),
                ),
            )
            PlannedActionType.HOME -> toExecPair(
                service.performAction(
                    PeterAccessibilityService.ActionRequest(
                        AccessibilityActionType.GLOBAL_HOME, null, null,
                    ),
                ),
            )
            PlannedActionType.WAIT -> true to "Waited ${plan.waitMs}ms"
            PlannedActionType.CLICK_NODE,
            PlannedActionType.TAP_XY,
            PlannedActionType.TYPE_TEXT,
            PlannedActionType.SCROLL_DOWN,
            PlannedActionType.SCROLL_UP,
            PlannedActionType.SWIPE -> {
                if (!inOwnApp && !pkgAllowed && screen.packageName.isNotEmpty()) {
                    return false to "Refused in ${screen.packageName}: enable Unrestricted App Mode or open a browser/permitted app"
                }
                when (plan.action) {
                    PlannedActionType.CLICK_NODE -> {
                        val id = plan.targetId
                        if (id.isNullOrBlank()) {
                            false to "Missing target_id"
                        } else {
                            toExecPair(
                                service.performAction(
                                    PeterAccessibilityService.ActionRequest(
                                        AccessibilityActionType.CLICK, id, null,
                                    ),
                                ),
                            )
                        }
                    }
                    PlannedActionType.TAP_XY -> {
                        val xn = plan.xNorm ?: return false to "Missing x"
                        val yn = plan.yNorm ?: return false to "Missing y"
                        if (PhoneAgentProtocol.isPointInsideRect(xn, yn, callbacks.onOverlayBoundsNorm())) {
                            return false to "Skipped tapping Peter's own overlay bubble"
                        }
                        val xPx = (xn / 1000f) * screenW
                        val yPx = (yn / 1000f) * screenH
                        if (PhoneAgentProtocol.isPointInsidePasswordBounds(xPx, yPx, screen.elements)) {
                            return false to "Refused: point is inside a password field"
                        }
                        toExecPair(service.tapAt(xPx, yPx))
                    }
                    PlannedActionType.TYPE_TEXT -> {
                        val id = plan.targetId
                            ?: screen.elements.firstOrNull { it.editable && !it.isPassword }?.id
                            ?: return false to "No editable field found"
                        val txt = plan.text ?: return false to "Missing text"
                        toExecPair(
                            service.performAction(
                                PeterAccessibilityService.ActionRequest(
                                    AccessibilityActionType.TYPE_TEXT,
                                    id,
                                    txt,
                                    submitEnter = plan.submit,
                                ),
                            ),
                        )
                    }
                    PlannedActionType.SCROLL_DOWN -> toExecPair(
                        service.scrollScreen(true, screenW, screenH),
                    )
                    PlannedActionType.SCROLL_UP -> toExecPair(
                        service.scrollScreen(false, screenW, screenH),
                    )
                    PlannedActionType.SWIPE -> {
                        val x1 = ((plan.xNorm ?: 500) / 1000f) * screenW
                        val y1 = ((plan.yNorm ?: 700) / 1000f) * screenH
                        val x2 = ((plan.x2Norm ?: 500) / 1000f) * screenW
                        val y2 = ((plan.y2Norm ?: 300) / 1000f) * screenH
                        toExecPair(service.swipe(x1, y1, x2, y2))
                    }
                    else -> false to "Unsupported step"
                }
            }
            PlannedActionType.ASK_CONFIRM,
            PlannedActionType.DONE,
            PlannedActionType.FAIL -> true to "Handled"
        }
    }

    private fun toExecPair(result: PeterAccessibilityService.ActionResult): Pair<Boolean, String> =
        when (result) {
            is PeterAccessibilityService.ActionResult.Done -> true to result.detail
            is PeterAccessibilityService.ActionResult.Refused -> false to result.reason
            is PeterAccessibilityService.ActionResult.Failed -> false to result.reason
        }

    private fun launchPackage(packageName: String): Pair<Boolean, String> {
        val launch = context.packageManager.getLaunchIntentForPackage(packageName)
            ?: return false to "App $packageName is not installed"
        return try {
            launch.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            context.startActivity(launch)
            true to "Launched $packageName"
        } catch (e: Exception) {
            false to (e.message ?: "Could not open $packageName")
        }
    }

    private fun openBrowserUrl(url: String): Pair<Boolean, String> {
        return try {
            val baseIntent = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
            }
            val chromeAvailable = context.packageManager
                .getLaunchIntentForPackage("com.android.chrome") != null
            if (chromeAvailable) {
                baseIntent.setPackage("com.android.chrome")
            }
            context.startActivity(baseIntent)
            true to "Opened $url"
        } catch (_: Exception) {
            try {
                val fallback = Intent(Intent.ACTION_VIEW, Uri.parse(url)).apply {
                    addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
                }
                context.startActivity(fallback)
                true to "Opened $url"
            } catch (e: Exception) {
                false to (e.message ?: "Could not open browser")
            }
        }
    }

    private fun findInstalledAppPackage(query: String?): String? {
        val q = query?.trim()?.lowercase().orEmpty()
        if (q.isEmpty()) return null
        val pm = context.packageManager
        val mainIntent = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = pm.queryIntentActivities(mainIntent, 0)
        return apps.firstOrNull { info ->
            val label = info.loadLabel(pm)?.toString()?.lowercase().orEmpty()
            label == q || label.contains(q)
        }?.activityInfo?.packageName
    }

    private fun captureCompressedScreenshot(
        service: PeterAccessibilityService,
        isPaymentScreen: Boolean,
    ): String? {
        if (isPaymentScreen) return null
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) return null
        if (!PhoneAgentSettings.isVisionScreenshotsEnabled(context)) return null
        if (AccessibilityActionType.SCREENSHOT !in PeterAccessibilityService.enabledActions(context)) {
            return null
        }
        val latch = CountDownLatch(1)
        var bitmapResult: Bitmap? = null
        callbacks.onOverlayCaptureVisibility(true)
        sleepInterruptible(90L)
        try {
            service.requestScreenshot(
                object : PeterAccessibilityService.ScreenshotListener {
                    override fun onScreenshot(bitmap: Bitmap?) {
                        bitmapResult = bitmap
                        latch.countDown()
                    }

                    override fun onScreenshotFailed(reason: String) {
                        latch.countDown()
                    }
                },
            )
            latch.await(2500L, TimeUnit.MILLISECONDS)
        } finally {
            callbacks.onOverlayCaptureVisibility(false)
        }
        val bmp = bitmapResult ?: return null
        return try {
            val maxEdge = 768
            val scale = minOf(
                1f,
                maxEdge.toFloat() / maxOf(bmp.width, bmp.height).coerceAtLeast(1),
            )
            val scaled = if (scale < 0.99f) {
                Bitmap.createScaledBitmap(
                    bmp,
                    (bmp.width * scale).toInt().coerceAtLeast(1),
                    (bmp.height * scale).toInt().coerceAtLeast(1),
                    true,
                )
            } else {
                bmp
            }
            val out = ByteArrayOutputStream()
            scaled.compress(Bitmap.CompressFormat.JPEG, 72, out)
            if (scaled !== bmp) scaled.recycle()
            Base64.encodeToString(out.toByteArray(), Base64.NO_WRAP)
        } catch (_: Exception) {
            null
        } finally {
            bmp.recycle()
        }
    }

    private fun awaitUserConfirmation(promptHi: String): Boolean {
        val latch = CountDownLatch(1)
        var approved = false
        callbacks.onNeedConfirmation(promptHi) { yes ->
            approved = yes
            latch.countDown()
        }
        while (!cancelled.get()) {
            if (latch.await(300L, TimeUnit.MILLISECONDS)) break
        }
        return approved && !cancelled.get()
    }

    private fun toScreenSummary(
        snapshot: PeterAccessibilityService.ScreenSnapshot,
        screenW: Int,
        screenH: Int,
    ): ScreenContextSummary {
        val elements = snapshot.elements.map { el ->
            UiElementSummary(
                id = el.id,
                className = el.className,
                label = el.label,
                clickable = el.isClickable,
                editable = el.isEditable,
                isPassword = el.isPasswordField,
                left = el.bounds.left,
                top = el.bounds.top,
                right = el.bounds.right,
                bottom = el.bounds.bottom,
            )
        }
        return ScreenContextSummary(
            packageName = snapshot.packageName.orEmpty(),
            available = snapshot.available,
            isPaymentScreen = snapshot.looksLikePaymentScreen,
            screenWidth = screenW,
            screenHeight = screenH,
            elements = elements,
        )
    }

    @Suppress("DEPRECATION")
    private fun screenDimensions(): Pair<Int, Int> {
        val wm = context.getSystemService(Context.WINDOW_SERVICE) as WindowManager
        return if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            val b = wm.currentWindowMetrics.bounds
            b.width() to b.height()
        } else {
            val m = DisplayMetrics()
            wm.defaultDisplay.getRealMetrics(m)
            m.widthPixels to m.heightPixels
        }
    }

    private fun summarizeTarget(plan: PlannedAgentAction): String = when {
        plan.app != null -> plan.app
        plan.url != null -> plan.url
        plan.targetId != null -> "node:${plan.targetId}"
        plan.xNorm != null && plan.yNorm != null -> "@(${plan.xNorm},${plan.yNorm})"
        plan.text != null -> plan.text.take(30)
        else -> plan.action.name
    }

    private fun sleepInterruptible(ms: Long) {
        val end = System.currentTimeMillis() + ms
        while (!cancelled.get() && System.currentTimeMillis() < end) {
            try {
                Thread.sleep(minOf(100L, end - System.currentTimeMillis()).coerceAtLeast(10L))
            } catch (_: InterruptedException) {
                return
            }
        }
    }
}
