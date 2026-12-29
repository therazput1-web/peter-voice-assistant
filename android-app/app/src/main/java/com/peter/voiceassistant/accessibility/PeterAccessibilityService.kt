package com.peter.voiceassistant.accessibility

import android.accessibilityservice.AccessibilityService
import android.accessibilityservice.AccessibilityServiceInfo
import android.accessibilityservice.GestureDescription
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Path
import android.graphics.Rect
import android.os.Build
import android.os.Bundle
import android.provider.Settings
import android.view.Display
import android.view.accessibility.AccessibilityEvent
import android.view.accessibility.AccessibilityNodeInfo
import org.json.JSONArray
import org.json.JSONObject
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * Peter's Accessibility Service — groundwork for PETER 4.0 Phase 5
 * (tracker 1D.1: Accessibility Service app control; 3D.21–3D.28:
 * the laptop↔phone control channel this service is the phone-side
 * end of). Declared in AndroidManifest.xml + res/xml/
 * accessibility_service_config.xml; the user enables it in
 * Settings → Accessibility → Peter, and can revoke it at any time.
 *
 * What it does (when enabled AND the user has opted in to each
 * action type — everything starts OFF):
 * - [describeScreen]: walk the active window's node tree into a
 *   [ScreenSnapshot] of visible, actionable elements. Password-field
 *   text is NEVER included; editable fields contribute only their
 *   hint/label, never their content.
 * - [performAction]: click / scroll / type-into-focused-field /
 *   global back / home, each gated by [AccessibilityPolicy.decide]
 *   and written to the action log either way (allowed or refused).
 * - [requestScreenshot] (API 30+): one Accessibility screenshot,
 *   delivered as a software [Bitmap]; refused on payment screens.
 *
 * What it NEVER does:
 * - Act on password fields or payment screens (except GLOBAL_BACK,
 *   which only leaves the screen).
 * - Read secure / FLAG_SECURE windows: Android gives this service a
 *   null root for them, and [describeScreen] reports that honestly
 *   as "unavailable" instead of working around it.
 * - Bypass any app protection, read OTPs / PINs, or perform a
 *   payment, purchase, or "confirm" step. There is deliberately no
 *   code path for those.
 * - Send anything off-device: snapshots, logs and screenshots stay
 *   on the phone. The Phase 5 laptop↔phone sync (3D.21–3D.28) is a
 *   separate, encrypted, explicitly-paired channel — not built here.
 *
 * Honest limits (also in docs/android/accessibility-design.md):
 * - NOT verified on a real phone. The APK has never run on a real
 *   device; Gradle does not build in this VM. This code is reviewed
 *   and (where possible) compile-checked, not device-tested.
 * - Node trees go stale fast; every action re-walks the tree from
 *   the live root instead of trusting a cached node.
 * - Latency is real: a describe → decide → act round trip is
 *   typically hundreds of milliseconds, more on a busy screen.
 */
@Suppress("DEPRECATION") // recycle()/obtain() are deprecated in API 34 but still
// the correct explicit cleanup on the minSdk 26–33 devices Peter supports.
class PeterAccessibilityService : AccessibilityService() {

    /** One element of the active window, as Peter's agent loop sees it. */
    data class ScreenElement(
        /** Path from the root, e.g. "0/2/1" — the stable handle for actions. */
        val id: String,
        val className: String?,
        /** UI label: button text / content description / hint. Never field content. */
        val label: String?,
        val isClickable: Boolean,
        val isEditable: Boolean,
        val isPasswordField: Boolean,
        val bounds: Rect,
    )

    data class ScreenSnapshot(
        val packageName: String?,
        /** False when Android gave us no root (secure window, no active window). */
        val available: Boolean,
        val elements: List<ScreenElement>,
        /** True when any visible label matched the payment heuristic. */
        val looksLikePaymentScreen: Boolean,
    )

    /** Request from Peter's agent loop. */
    data class ActionRequest(
        val action: AccessibilityActionType,
        /** ScreenElement.id from the latest snapshot; null for global actions. */
        val targetId: String?,
        /** Text to type; only used for TYPE_TEXT, never logged. */
        val text: String?,
        /** Submit / IME Enter after TYPE_TEXT when supported. */
        val submitEnter: Boolean = false,
    )

    sealed class ActionResult {
        data class Done(val detail: String) : ActionResult()
        data class Refused(val reason: String) : ActionResult()
        data class Failed(val reason: String) : ActionResult()
    }

    interface ScreenshotListener {
        fun onScreenshot(bitmap: Bitmap?)
        fun onScreenshotFailed(reason: String)
    }

    companion object {
        const val PREFS = "peter_accessibility"
        const val KEY_ENABLED_ACTIONS = "enabled_actions"
        const val KEY_ACTION_LOG = "action_log_json"
        const val MAX_LOG_ENTRIES = 200
        const val MAX_SNAPSHOT_NODES = 300
        const val MAX_SNAPSHOT_DEPTH = 28
        const val MAX_LABEL_LENGTH = 200
        /** Special targetId instructing TYPE_TEXT to target the live focused input field. */
        const val FOCUSED_INPUT_ID = "__focused__"

        /** Live running instance inside the app process, or null when disabled. */
        @Volatile
        var instance: PeterAccessibilityService? = null
            private set

        /** True when the user has this service switched on in system Settings. */
        fun isEnabled(context: Context): Boolean {
            val enabled = Settings.Secure.getString(
                context.contentResolver,
                Settings.Secure.ENABLED_ACCESSIBILITY_SERVICES,
            ) ?: return false
            return enabled.split(":").any {
                it.endsWith("/.accessibility.PeterAccessibilityService") ||
                    it.endsWith("/com.peter.voiceassistant.accessibility.PeterAccessibilityService")
            }
        }

        /** The action types the user has explicitly opted in to (empty by default). */
        fun enabledActions(context: Context): Set<AccessibilityActionType> {
            val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            return prefs.getStringSet(KEY_ENABLED_ACTIONS, emptySet())
                ?.mapNotNull { runCatching { AccessibilityActionType.valueOf(it) }.getOrNull() }
                ?.toSet() ?: emptySet()
        }

        fun setEnabledActions(context: Context, actions: Set<AccessibilityActionType>) {
            context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                .putStringSet(KEY_ENABLED_ACTIONS, actions.map { it.name }.toSet())
                .apply()
        }
    }

    @Volatile
    private var connected = false

    @Volatile
    private var currentPackage: String? = null

    override fun onServiceConnected() {
        super.onServiceConnected()
        connected = true
        instance = this
        serviceInfo = serviceInfo.apply {
            // Keep the event types declared in accessibility_service_config.xml;
            // re-assert only the flags here so a stale system copy cannot widen us.
            flags = AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS or
                AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS
            notificationTimeout = 100
        }
        logAction("SERVICE_CONNECTED", null, true, "Service connected")
    }

    override fun onAccessibilityEvent(event: AccessibilityEvent?) {
        // We only track which app is in front. The node tree is always
        // re-read from the live root when an action is requested —
        // nodes handed out in events go stale and must not be cached.
        currentPackage = event?.packageName?.toString()
    }

    override fun onInterrupt() {
        connected = false
        instance = null
        logAction("SERVICE_INTERRUPTED", null, false, "Service interrupted by the system")
    }

    override fun onUnbind(intent: Intent?): Boolean {
        connected = false
        instance = null
        logAction("SERVICE_DISCONNECTED", null, true, "Service disconnected")
        return super.onUnbind(intent)
    }

    override fun onDestroy() {
        connected = false
        if (instance === this) instance = null
        super.onDestroy()
    }

    /** Walk the active window into a snapshot. Never throws. */
    fun describeScreen(): ScreenSnapshot {
        val root = rootInActiveWindow
        if (root == null) {
            // Includes FLAG_SECURE windows: Android hands us no root
            // for them. Report it; never try to work around it.
            return ScreenSnapshot(currentPackage, available = false, emptyList(), false)
        }
        val elements = mutableListOf<ScreenElement>()
        var paymentLike = false
        val pkg = root.packageName?.toString() ?: currentPackage
        try {
            walkNode(root, "", 0, elements) { label ->
                if (AccessibilityPolicy.looksLikePayment(label)) paymentLike = true
            }
        } finally {
            root.recycle()
        }
        return ScreenSnapshot(
            packageName = pkg,
            available = true,
            elements = elements,
            looksLikePaymentScreen = paymentLike,
        )
    }

    /**
     * The only way to act on the screen. Every request goes through
     * [AccessibilityPolicy.decide] first; the decision (allowed or
     * refused) is always written to the action log.
     */
    fun performAction(request: ActionRequest): ActionResult {
        val enabled = enabledActions(applicationContext)
        val snapshot = describeScreen()
        val targetNode: AccessibilityNodeInfo?
        val target: ActionTarget

        if (request.action == AccessibilityActionType.GLOBAL_BACK ||
            request.action == AccessibilityActionType.GLOBAL_HOME
        ) {
            targetNode = null
            target = ActionTarget(
                packageName = snapshot.packageName ?: currentPackage ?: "unknown",
                className = null,
                isPasswordField = false,
                isEditable = false,
                label = null,
                isPaymentScreen = snapshot.looksLikePaymentScreen,
            )
        } else {
            if (request.targetId == null) {
                return refuse(request, "No target element id for ${request.action}")
            }
            val root = rootInActiveWindow
                ?: return refuse(request, "No active window — screen unavailable")
            try {
                targetNode = if (request.targetId == FOCUSED_INPUT_ID) {
                    val focused = root.findFocus(AccessibilityNodeInfo.FOCUS_INPUT)
                    if (focused === root) AccessibilityNodeInfo.obtain(focused) else focused
                } else {
                    resolveNodeByPath(root, request.targetId)
                }
            } finally {
                root.recycle()
            }
            if (targetNode == null) {
                val msg = if (request.targetId == FOCUSED_INPUT_ID) {
                    "No focused input field on screen"
                } else {
                    "Target element ${request.targetId} no longer on screen"
                }
                return refuse(request, msg)
            }
            val element = elementOf(targetNode, request.targetId)
            target = ActionTarget(
                packageName = snapshot.packageName ?: currentPackage ?: "unknown",
                className = element.className,
                isPasswordField = element.isPasswordField,
                isEditable = element.isEditable,
                label = element.label,
                isPaymentScreen = snapshot.looksLikePaymentScreen,
            )
        }

        val decision = AccessibilityPolicy.decide(request.action, target, enabled, connected)
        logAction(
            action = request.action.name,
            targetId = request.targetId,
            allowed = decision.allowed,
            reason = decision.reason,
        )
        if (!decision.allowed) {
            targetNode?.recycle()
            return ActionResult.Refused(decision.reason)
        }

        return try {
            when (request.action) {
            AccessibilityActionType.CLICK -> {
                val ok = clickNodeOrAncestorOrTap(targetNode)
                resultOf(ok, "Click performed", "Click failed on target")
            }
            AccessibilityActionType.SCROLL_FORWARD -> {
                val ok = targetNode?.performAction(
                    AccessibilityNodeInfo.ACTION_SCROLL_FORWARD,
                ) ?: false
                resultOf(ok, "Scrolled forward", "Scroll forward failed on target")
            }
            AccessibilityActionType.SCROLL_BACKWARD -> {
                val ok = targetNode?.performAction(
                    AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD,
                ) ?: false
                resultOf(ok, "Scrolled backward", "Scroll backward failed on target")
            }
            AccessibilityActionType.TYPE_TEXT -> {
                val text = request.text
                if (text.isNullOrEmpty()) {
                    ActionResult.Failed("TYPE_TEXT with empty text")
                } else {
                    targetNode?.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
                    targetNode?.performAction(AccessibilityNodeInfo.ACTION_CLICK)
                    val args = Bundle().apply {
                        putCharSequence(
                            AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,
                            text,
                        )
                    }
                    var ok = targetNode?.performAction(
                        AccessibilityNodeInfo.ACTION_SET_TEXT, args,
                    ) ?: false
                    if (!ok && targetNode != null) {
                        ok = pasteTextIntoNode(targetNode, text)
                    }
                    if (ok && request.submitEnter && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                        targetNode?.performAction(
                            AccessibilityNodeInfo.AccessibilityAction.ACTION_IME_ENTER.id,
                        )
                    }
                    // The typed text is never logged.
                    resultOf(ok, "Text entered", "Typing failed on target")
                }
            }
            AccessibilityActionType.GLOBAL_BACK -> {
                val ok = performGlobalAction(GLOBAL_ACTION_BACK)
                resultOf(ok, "Went back", "Global back failed")
            }
            AccessibilityActionType.GLOBAL_HOME -> {
                val ok = performGlobalAction(GLOBAL_ACTION_HOME)
                resultOf(ok, "Went home", "Global home failed")
            }
            AccessibilityActionType.SCREENSHOT -> {
                // Screenshots go through requestScreenshot(), not here.
                ActionResult.Failed("Use requestScreenshot() for screenshots")
            }
            }
        } finally {
            targetNode?.recycle()
        }
    }

    /**
     * Policy-gated tap at screen coordinates (pixels). Used for video players,
     * WebView buttons, or custom icons that lack an Accessibility node id.
     * Refuses password fields and payment screens through [AccessibilityPolicy].
     */
    fun tapAt(xPx: Float, yPx: Float): ActionResult {
        val enabled = enabledActions(applicationContext)
        val snapshot = describeScreen()
        val hitsPassword = snapshot.elements.any { el ->
            el.isPasswordField && el.bounds.contains(xPx.toInt(), yPx.toInt())
        }
        val target = ActionTarget(
            packageName = snapshot.packageName ?: currentPackage ?: "unknown",
            className = "gesture.tap",
            isPasswordField = hitsPassword,
            isEditable = false,
            label = null,
            isPaymentScreen = snapshot.looksLikePaymentScreen,
        )
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.CLICK, target, enabled, connected,
        )
        logAction("TAP_XY", "${xPx.toInt()},${yPx.toInt()}", decision.allowed, decision.reason)
        if (!decision.allowed) return ActionResult.Refused(decision.reason)
        val ok = dispatchTapPx(xPx, yPx)
        return resultOf(ok, "Tapped screen position", "Tap gesture failed")
    }

    /**
     * Policy-gated swipe gesture (pixels). Gated by SCROLL_FORWARD or SCROLL_BACKWARD
     * and refused on payment screens.
     */
    fun swipe(
        startX: Float,
        startY: Float,
        endX: Float,
        endY: Float,
        durationMs: Long = 350L,
    ): ActionResult {
        val actionType = if (endY < startY || endX < startX) {
            AccessibilityActionType.SCROLL_FORWARD
        } else {
            AccessibilityActionType.SCROLL_BACKWARD
        }
        val enabled = enabledActions(applicationContext)
        val snapshot = describeScreen()
        val target = ActionTarget(
            packageName = snapshot.packageName ?: currentPackage ?: "unknown",
            className = "gesture.swipe",
            isPasswordField = false,
            isEditable = false,
            label = null,
            isPaymentScreen = snapshot.looksLikePaymentScreen,
        )
        val decision = AccessibilityPolicy.decide(actionType, target, enabled, connected)
        logAction(
            "SWIPE",
            "${startX.toInt()},${startY.toInt()}->${endX.toInt()},${endY.toInt()}",
            decision.allowed,
            decision.reason,
        )
        if (!decision.allowed) return ActionResult.Refused(decision.reason)
        val ok = dispatchSwipePx(startX, startY, endX, endY, durationMs)
        return resultOf(ok, "Swiped screen", "Swipe gesture failed")
    }

    /**
     * Scroll the active screen forward (down) or backward (up). Uses a scrollable
     * accessibility container if available, falling back to a smooth gesture swipe.
     */
    fun scrollScreen(forward: Boolean, screenWidth: Int, screenHeight: Int): ActionResult {
        val actionType = if (forward) {
            AccessibilityActionType.SCROLL_FORWARD
        } else {
            AccessibilityActionType.SCROLL_BACKWARD
        }
        val enabled = enabledActions(applicationContext)
        val snapshot = describeScreen()
        val target = ActionTarget(
            packageName = snapshot.packageName ?: currentPackage ?: "unknown",
            className = "scrollable",
            isPasswordField = false,
            isEditable = false,
            label = null,
            isPaymentScreen = snapshot.looksLikePaymentScreen,
        )
        val decision = AccessibilityPolicy.decide(actionType, target, enabled, connected)
        logAction(actionType.name, "screen", decision.allowed, decision.reason)
        if (!decision.allowed) return ActionResult.Refused(decision.reason)

        val root = rootInActiveWindow
        if (root != null) {
            try {
                val scrollable = findFirstScrollable(root)
                if (scrollable != null) {
                    val act = if (forward) {
                        AccessibilityNodeInfo.ACTION_SCROLL_FORWARD
                    } else {
                        AccessibilityNodeInfo.ACTION_SCROLL_BACKWARD
                    }
                    val ok = scrollable.performAction(act)
                    if (scrollable !== root) scrollable.recycle()
                    if (ok) return ActionResult.Done("Scrolled screen")
                }
            } finally {
                root.recycle()
            }
        }
        val cx = (screenWidth.coerceAtLeast(480) * 0.5f)
        val h = screenHeight.coerceAtLeast(800).toFloat()
        val ok = if (forward) {
            dispatchSwipePx(cx, h * 0.72f, cx, h * 0.28f, 360L)
        } else {
            dispatchSwipePx(cx, h * 0.30f, cx, h * 0.74f, 360L)
        }
        return resultOf(ok, "Scrolled via gesture", "Scroll failed")
    }

    private fun clickNodeOrAncestorOrTap(node: AccessibilityNodeInfo?): Boolean {
        if (node == null) return false
        if (node.performAction(AccessibilityNodeInfo.ACTION_CLICK)) return true
        var current: AccessibilityNodeInfo? = node.parent
        var depth = 0
        while (current != null && depth < 3) {
            val clicked = current.isClickable &&
                current.performAction(AccessibilityNodeInfo.ACTION_CLICK)
            val next = if (clicked) null else current.parent
            current.recycle()
            if (clicked) return true
            current = next
            depth++
        }
        current?.recycle()
        val bounds = Rect()
        node.getBoundsInScreen(bounds)
        if (!bounds.isEmpty) {
            return dispatchTapPx(bounds.centerX().toFloat(), bounds.centerY().toFloat())
        }
        return false
    }

    private fun findFirstScrollable(node: AccessibilityNodeInfo): AccessibilityNodeInfo? {
        if (node.isScrollable) return AccessibilityNodeInfo.obtain(node)
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            try {
                val found = findFirstScrollable(child)
                if (found != null) return found
            } finally {
                child.recycle()
            }
        }
        return null
    }

    private fun dispatchTapPx(xPx: Float, yPx: Float): Boolean {
        val x = xPx.coerceAtLeast(1f)
        val y = yPx.coerceAtLeast(1f)
        val path = Path().apply { moveTo(x, y) }
        val stroke = GestureDescription.StrokeDescription(path, 0L, 65L)
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        return dispatchGestureSync(gesture)
    }

    private fun dispatchSwipePx(
        startX: Float,
        startY: Float,
        endX: Float,
        endY: Float,
        durationMs: Long,
    ): Boolean {
        val path = Path().apply {
            moveTo(startX.coerceAtLeast(1f), startY.coerceAtLeast(1f))
            lineTo(endX.coerceAtLeast(1f), endY.coerceAtLeast(1f))
        }
        val stroke = GestureDescription.StrokeDescription(
            path, 0L, durationMs.coerceIn(120L, 1200L),
        )
        val gesture = GestureDescription.Builder().addStroke(stroke).build()
        return dispatchGestureSync(gesture)
    }

    private fun dispatchGestureSync(gesture: GestureDescription): Boolean {
        val latch = CountDownLatch(1)
        var completed = false
        val started = dispatchGesture(
            gesture,
            object : GestureResultCallback() {
                override fun onCompleted(gestureDescription: GestureDescription?) {
                    completed = true
                    latch.countDown()
                }

                override fun onCancelled(gestureDescription: GestureDescription?) {
                    completed = false
                    latch.countDown()
                }
            },
            null,
        )
        if (!started) return false
        try {
            latch.await(1500L, TimeUnit.MILLISECONDS)
        } catch (_: InterruptedException) {
            return false
        }
        return completed
    }

    /**
     * One Accessibility screenshot (API 30+). The bitmap is handed to
     * the listener only; it is never stored, never logged, and the
     * call is refused on payment screens. Below API 30 this reports
     * failure — screenshots then need MediaProjection (Phase 5).
     */
    fun requestScreenshot(listener: ScreenshotListener) {
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            listener.onScreenshotFailed("Screenshots need Android 11 (API 30) or later")
            return
        }
        val snapshot = describeScreen()
        val decision = AccessibilityPolicy.decide(
            AccessibilityActionType.SCREENSHOT,
            ActionTarget(
                packageName = snapshot.packageName ?: currentPackage ?: "unknown",
                className = null,
                isPasswordField = false,
                isEditable = false,
                label = null,
                isPaymentScreen = snapshot.looksLikePaymentScreen,
            ),
            enabledActions(applicationContext),
            connected,
        )
        logAction("SCREENSHOT", null, decision.allowed, decision.reason)
        if (!decision.allowed) {
            listener.onScreenshotFailed(decision.reason)
            return
        }
        takeScreenshot(
            Display.DEFAULT_DISPLAY,
            mainExecutor,
            object : TakeScreenshotCallback {
                override fun onSuccess(result: ScreenshotResult) {
                    val bitmap = try {
                        Bitmap.wrapHardwareBuffer(
                            result.hardwareBuffer, result.colorSpace,
                        )?.copy(Bitmap.Config.ARGB_8888, false)
                    } catch (_: Exception) {
                        null
                    } finally {
                        result.hardwareBuffer.close()
                    }
                    listener.onScreenshot(bitmap)
                }

                override fun onFailure(errorCode: Int) {
                    listener.onScreenshotFailed("Screenshot failed (error $errorCode)")
                }
            },
        )
    }

    /** Read the persisted action log (newest last). No field content is ever in it. */
    fun actionLog(): List<String> {
        val prefs = applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        val raw = prefs.getString(KEY_ACTION_LOG, "[]") ?: "[]"
        return try {
            val arr = JSONArray(raw)
            List(arr.length()) { arr.getString(it) }
        } catch (_: Exception) {
            emptyList()
        }
    }

    fun clearActionLog() {
        applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
            .remove(KEY_ACTION_LOG).apply()
    }

    // ---- internals ----

    private fun refuse(request: ActionRequest, reason: String): ActionResult {
        logAction(request.action.name, request.targetId, false, reason)
        return ActionResult.Refused(reason)
    }

    private fun resultOf(ok: Boolean, done: String, failed: String): ActionResult =
        if (ok) ActionResult.Done(done) else ActionResult.Failed(failed)

    /**
     * Clipboard-paste fallback for Chrome/WebView HTML inputs where
     * ACTION_SET_TEXT is ignored or fails to fire JS input handlers.
     * Restores or clears the clipboard immediately; typed text is never logged.
     */
    private fun pasteTextIntoNode(node: AccessibilityNodeInfo, text: String): Boolean {
        val clipboard = getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
            ?: return false
        val previousClip: ClipData? = try {
            clipboard.primaryClip
        } catch (_: Exception) {
            null
        }
        return try {
            clipboard.setPrimaryClip(ClipData.newPlainText("", text))
            node.performAction(AccessibilityNodeInfo.ACTION_FOCUS)
            node.performAction(AccessibilityNodeInfo.ACTION_PASTE)
        } catch (_: Exception) {
            false
        } finally {
            try {
                if (previousClip != null) {
                    clipboard.setPrimaryClip(previousClip)
                } else if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.P) {
                    clipboard.clearPrimaryClip()
                } else {
                    clipboard.setPrimaryClip(ClipData.newPlainText("", ""))
                }
            } catch (_: Exception) {
                // Best-effort clipboard hygiene.
            }
        }
    }

    private fun walkNode(
        node: AccessibilityNodeInfo,
        path: String,
        depth: Int,
        out: MutableList<ScreenElement>,
        onLabel: (String?) -> Unit,
    ) {
        if (depth > MAX_SNAPSHOT_DEPTH || out.size >= MAX_SNAPSHOT_NODES) return
        val element = elementOf(node, path)
        onLabel(element.label)
        val hasArea = element.bounds.width() > 0 && element.bounds.height() > 0
        if ((element.isClickable || element.isEditable || element.label != null) &&
            (hasArea || element.isEditable)
        ) {
            out.add(element)
        }
        for (i in 0 until node.childCount) {
            val child = node.getChild(i) ?: continue
            try {
                walkNode(child, if (path.isEmpty()) "$i" else "$path/$i", depth + 1, out, onLabel)
            } finally {
                child.recycle()
            }
        }
    }

    private fun elementOf(node: AccessibilityNodeInfo, id: String): ScreenElement {
        // isPassword() covers most cases; the input-type variation
        // check catches fields that report it only via inputType.
        // Visible-password is still a password field: fail closed.
        val variation = node.inputType and android.text.InputType.TYPE_MASK_VARIATION
        val password = node.isPassword ||
            variation == android.text.InputType.TYPE_TEXT_VARIATION_PASSWORD ||
            variation == android.text.InputType.TYPE_TEXT_VARIATION_VISIBLE_PASSWORD ||
            variation == android.text.InputType.TYPE_NUMBER_VARIATION_PASSWORD
        val label = labelOf(node, password)
        val bounds = Rect()
        node.getBoundsInScreen(bounds)
        return ScreenElement(
            id = id,
            className = node.className?.toString(),
            label = label,
            isClickable = node.isClickable,
            isEditable = node.isEditable,
            isPasswordField = password,
            bounds = bounds,
        )
    }

    /**
     * Label only — never content. Password fields get no label at all.
     * Editable fields contribute their hint text, not what is typed in
     * them. Everything else contributes visible text / description,
     * truncated.
     */
    private fun labelOf(node: AccessibilityNodeInfo, isPassword: Boolean): String? {
        if (isPassword) return null
        val raw: CharSequence? = when {
            node.isEditable ->
                node.hintText?.takeIf { it.isNotBlank() } ?: node.contentDescription
            !node.text.isNullOrBlank() -> node.text
            !node.contentDescription.isNullOrBlank() -> node.contentDescription
            node.isClickable && !node.viewIdResourceName.isNullOrBlank() ->
                node.viewIdResourceName.substringAfterLast('/')
            else -> null
        }
        return raw?.toString()?.trim()?.take(MAX_LABEL_LENGTH)?.ifBlank { null }
    }

    /** Re-walk the live tree along a snapshot path ("0/2/1"). Null if it moved. */
    private fun resolveNodeByPath(root: AccessibilityNodeInfo, path: String): AccessibilityNodeInfo? {
        if (path.isEmpty()) return AccessibilityNodeInfo.obtain(root)
        var current: AccessibilityNodeInfo = root
        for (part in path.split("/")) {
            val index = part.toIntOrNull() ?: return null
            val child = current.getChild(index) ?: return null
            if (current !== root) current.recycle()
            current = child
        }
        return current
    }

    /** Append one line to the persisted log, capped at [MAX_LOG_ENTRIES]. */
    private fun logAction(action: String, targetId: String?, allowed: Boolean, reason: String) {
        try {
            val prefs = applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val arr = JSONArray(prefs.getString(KEY_ACTION_LOG, "[]") ?: "[]")
            arr.put(
                JSONObject().apply {
                    put("ts", System.currentTimeMillis())
                    put("action", action)
                    put("target", targetId ?: "")
                    put("package", currentPackage ?: "")
                    put("allowed", allowed)
                    put("reason", reason)
                },
            )
            while (arr.length() > MAX_LOG_ENTRIES) arr.remove(0)
            prefs.edit().putString(KEY_ACTION_LOG, arr.toString()).apply()
        } catch (_: Exception) {
            // Logging must never break the service itself.
        }
    }
}
