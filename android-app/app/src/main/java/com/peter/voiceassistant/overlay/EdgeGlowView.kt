package com.peter.voiceassistant.overlay

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Matrix
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.SweepGradient
import android.view.View
import android.view.animation.LinearInterpolator

/**
 * Full-screen animated neon edge-glow border rendered on a
 * non-touchable overlay window while Peter is active.
 * Framework Canvas only (no external libraries).
 */
class EdgeGlowView(context: Context) : View(context) {

    private var state: AgentVisualState = AgentVisualState.IDLE
    private var sweepAngle = 0f
    private var pulsePhase = 0f
    private var rmsLevel = 0f

    private val rect = RectF()
    private val shaderMatrix = Matrix()

    private val outerGlowPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
    }
    private val midGlowPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
    }
    private val corePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
    }

    private var sweepShader: SweepGradient? = null
    private var lastPaletteKey: Int = -1

    private val animator = ValueAnimator.ofFloat(0f, 360f).apply {
        duration = 2800L
        repeatCount = ValueAnimator.INFINITE
        interpolator = LinearInterpolator()
        addUpdateListener { anim ->
            sweepAngle = anim.animatedValue as Float
            pulsePhase = (pulsePhase + 0.08f) % (Math.PI.toFloat() * 2f)
            rmsLevel *= 0.88f
            invalidate()
        }
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        if (!animator.isStarted) animator.start()
    }

    override fun onDetachedFromWindow() {
        animator.cancel()
        super.onDetachedFromWindow()
    }

    fun setAgentState(newState: AgentVisualState) {
        if (state == newState) return
        state = newState
        lastPaletteKey = -1
        animator.duration = when (newState) {
            AgentVisualState.ACTING -> 1600L
            AgentVisualState.THINKING -> 2000L
            AgentVisualState.WAITING_USER -> 2400L
            AgentVisualState.LISTENING -> 2600L
            else -> 3600L
        }
        invalidate()
    }

    fun pushAudioRms(rmsdB: Float) {
        // SpeechRecognizer rmsdB usually ranges roughly from -2 to 10+
        val norm = ((rmsdB + 2f) / 12f).coerceIn(0f, 1f)
        if (norm > rmsLevel) rmsLevel = norm
    }

    private fun paletteFor(s: AgentVisualState): IntArray = when (s) {
        AgentVisualState.LISTENING -> intArrayOf(
            0xFF00E5FF.toInt(),
            0xFF2979FF.toInt(),
            0xFFAA00FF.toInt(),
            0xFFFF4081.toInt(),
            0xFFFFAB40.toInt(),
            0xFF00E676.toInt(),
            0xFF00E5FF.toInt(),
        )
        AgentVisualState.THINKING -> intArrayOf(
            0xFFFFAB00.toInt(),
            0xFFFF4081.toInt(),
            0xFF7C4DFF.toInt(),
            0xFF00B0FF.toInt(),
            0xFFFFAB00.toInt(),
        )
        AgentVisualState.ACTING -> intArrayOf(
            0xFF00E676.toInt(),
            0xFF00E5FF.toInt(),
            0xFF651FFF.toInt(),
            0xFFFF4081.toInt(),
            0xFFFFD54F.toInt(),
            0xFF00E676.toInt(),
        )
        AgentVisualState.SPEAKING -> intArrayOf(
            0xFF1DE9B6.toInt(),
            0xFF00B0FF.toInt(),
            0xFFFFD54F.toInt(),
            0xFF7C4DFF.toInt(),
            0xFF1DE9B6.toInt(),
        )
        AgentVisualState.WAITING_USER -> intArrayOf(
            0xFFFFCA28.toInt(),
            0xFFFF9100.toInt(),
            0xFF26C6DA.toInt(),
            0xFFFFCA28.toInt(),
        )
        AgentVisualState.CONFIRM_NEEDED -> intArrayOf(
            0xFFFFAB00.toInt(),
            0xFFFF6D00.toInt(),
            0xFFFFEA00.toInt(),
            0xFFFFAB00.toInt(),
        )
        AgentVisualState.ERROR -> intArrayOf(
            0xFFFF5252.toInt(),
            0xFFFF8A80.toInt(),
            0xFFFF5252.toInt(),
        )
        AgentVisualState.WAITING_FOLLOWUP, AgentVisualState.IDLE -> intArrayOf(
            0xFF00E5FF.toInt(),
            0xFF7C4DFF.toInt(),
            0xFF00E676.toInt(),
            0xFF00E5FF.toInt(),
        )
    }

    override fun onSizeChanged(w: Int, h: Int, oldw: Int, oldh: Int) {
        super.onSizeChanged(w, h, oldw, oldh)
        lastPaletteKey = -1
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        if (width <= 0 || height <= 0 || state == AgentVisualState.IDLE) return

        val density = resources.displayMetrics.density
        val cx = width / 2f
        val cy = height / 2f
        val paletteKey = state.ordinal
        if (sweepShader == null || lastPaletteKey != paletteKey) {
            sweepShader = SweepGradient(cx, cy, paletteFor(state), null)
            lastPaletteKey = paletteKey
        }

        val shader = sweepShader ?: return
        shaderMatrix.setRotate(sweepAngle, cx, cy)
        shader.setLocalMatrix(shaderMatrix)

        val breath = (Math.sin(pulsePhase.toDouble()).toFloat() + 1f) * 0.5f
        val boost = if (state == AgentVisualState.LISTENING) rmsLevel * 7f * density else 0f
        val cornerRadius = 26f * density

        val outerWidth = (18f + breath * 5f) * density + boost
        val midWidth = (8.5f + breath * 2f) * density + boost * 0.5f
        val coreWidth = (3.4f + breath * 0.8f) * density

        outerGlowPaint.shader = shader
        outerGlowPaint.strokeWidth = outerWidth
        outerGlowPaint.alpha = (60 + (breath * 30).toInt() + (rmsLevel * 45).toInt()).coerceIn(40, 145)

        midGlowPaint.shader = shader
        midGlowPaint.strokeWidth = midWidth
        midGlowPaint.alpha = (115 + (breath * 45).toInt()).coerceIn(90, 200)

        corePaint.shader = shader
        corePaint.strokeWidth = coreWidth
        corePaint.alpha = 235

        val insetOuter = outerWidth * 0.35f
        rect.set(insetOuter, insetOuter, width - insetOuter, height - insetOuter)
        canvas.drawRoundRect(rect, cornerRadius, cornerRadius, outerGlowPaint)

        val insetMid = midWidth * 0.45f
        rect.set(insetMid, insetMid, width - insetMid, height - insetMid)
        canvas.drawRoundRect(rect, cornerRadius, cornerRadius, midGlowPaint)

        val insetCore = coreWidth * 0.6f
        insetCore.let {
            rect.set(it, it, width - it, height - it)
            canvas.drawRoundRect(rect, cornerRadius, cornerRadius, corePaint)
        }
    }
}
