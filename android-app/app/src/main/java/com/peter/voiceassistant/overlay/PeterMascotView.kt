package com.peter.voiceassistant.overlay

import android.animation.ValueAnimator
import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.LinearGradient
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Shader
import android.view.View
import android.view.animation.LinearInterpolator
import kotlin.math.abs
import kotlin.math.sin

/**
 * Custom Canvas-drawn animated floating Peter avatar bubble.
 * Expressive blinking eyes, reactive halo ring, waveform mouth bars
 * when speaking, and orbiting dots while thinking.
 */
class PeterMascotView(context: Context) : View(context) {

    private var state: AgentVisualState = AgentVisualState.LISTENING
    private var tick = 0f
    private var rmsLevel = 0f

    private val bodyPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val rimPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
    }
    private val haloPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        style = Paint.Style.STROKE
    }
    private val eyePaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
    }
    private val accentPaint = Paint(Paint.ANTI_ALIAS_FLAG)
    private val visorRect = RectF()
    private val barRect = RectF()

    private val animator = ValueAnimator.ofFloat(0f, 100f).apply {
        duration = 2000L
        repeatCount = ValueAnimator.INFINITE
        interpolator = LinearInterpolator()
        addUpdateListener {
            tick += 0.14f
            rmsLevel *= 0.85f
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
        state = newState
        invalidate()
    }

    fun pushAudioRms(rmsdB: Float) {
        val norm = ((rmsdB + 2f) / 12f).coerceIn(0f, 1f)
        if (norm > rmsLevel) rmsLevel = norm
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val cx = width / 2f
        val cy = height / 2f
        val maxR = (minOf(width, height) / 2f) * 0.92f
        if (maxR <= 4f) return

        val density = resources.displayMetrics.density
        val bob = sin(tick.toDouble()).toFloat() * 1.8f * density
        val radius = maxR * 0.78f

        val (c1, c2) = when (state) {
            AgentVisualState.LISTENING -> 0xFF00E5FF.toInt() to 0xFF2979FF.toInt()
            AgentVisualState.THINKING -> 0xFFFFAB00.toInt() to 0xFFFF4081.toInt()
            AgentVisualState.ACTING -> 0xFF00E676.toInt() to 0xFF00B0FF.toInt()
            AgentVisualState.SPEAKING -> 0xFF1DE9B6.toInt() to 0xFF7C4DFF.toInt()
            AgentVisualState.CONFIRM_NEEDED -> 0xFFFFAB00.toInt() to 0xFFFF6D00.toInt()
            AgentVisualState.ERROR -> 0xFFFF5252.toInt() to 0xFFFF8A80.toInt()
            else -> 0xFF26C6DA.toInt() to 0xFF7C4DFF.toInt()
        }

        // Reactive outer halo while listening / acting
        if (state == AgentVisualState.LISTENING || state == AgentVisualState.ACTING) {
            val haloExpand = (0.5f + 0.5f * sin((tick * 1.8f).toDouble()).toFloat()) * 4f * density +
                rmsLevel * 4f * density
            haloPaint.color = c1
            haloPaint.alpha = 95
            haloPaint.strokeWidth = 2.4f * density
            canvas.drawCircle(cx, cy + bob, radius + haloExpand, haloPaint)
        }

        // Sphere dark glass body
        bodyPaint.shader = LinearGradient(
            cx - radius, cy - radius, cx + radius, cy + radius,
            0xFF1C233B.toInt(), 0xFF0D111F.toInt(), Shader.TileMode.CLAMP,
        )
        canvas.drawCircle(cx, cy + bob, radius, bodyPaint)

        // Neon rim
        rimPaint.shader = LinearGradient(
            cx - radius, cy - radius, cx + radius, cy + radius,
            c1, c2, Shader.TileMode.CLAMP,
        )
        rimPaint.strokeWidth = 3f * density
        canvas.drawCircle(cx, cy + bob, radius - 1.5f * density, rimPaint)

        // Inner face visor
        val visorW = radius * 1.18f
        val visorH = radius * 0.72f
        visorRect.set(
            cx - visorW / 2f,
            cy + bob - visorH * 0.55f,
            cx + visorW / 2f,
            cy + bob + visorH * 0.45f,
        )
        accentPaint.color = 0xFF10182E.toInt()
        canvas.drawRoundRect(visorRect, visorH * 0.42f, visorH * 0.42f, accentPaint)

        // Blinking eyes
        val blinkCycle = (tick % 16f)
        val eyeOpen = if (blinkCycle > 15.2f) 0.25f else 1f
        val eyeOffsetX = visorW * 0.22f
        val eyeY = visorRect.centerY() - visorH * 0.06f
        val eyeRx = radius * 0.11f
        val eyeRy = radius * 0.14f * eyeOpen
        val eyeLookX = if (state == AgentVisualState.THINKING) {
            sin((tick * 1.5f).toDouble()).toFloat() * 2.2f * density
        } else {
            0f
        }

        eyePaint.color = c1
        canvas.drawOval(
            cx - eyeOffsetX + eyeLookX - eyeRx,
            eyeY - eyeRy,
            cx - eyeOffsetX + eyeLookX + eyeRx,
            eyeY + eyeRy,
            eyePaint,
        )
        canvas.drawOval(
            cx + eyeOffsetX + eyeLookX - eyeRx,
            eyeY - eyeRy,
            cx + eyeOffsetX + eyeLookX + eyeRx,
            eyeY + eyeRy,
            eyePaint,
        )

        // Mouth / status indicator on bottom half of face
        val mouthY = visorRect.bottom + radius * 0.18f
        when (state) {
            AgentVisualState.SPEAKING, AgentVisualState.LISTENING -> {
                accentPaint.color = c1
                val barCount = 5
                val gap = radius * 0.14f
                val startX = cx - (gap * (barCount - 1)) / 2f
                val barW = radius * 0.075f
                for (i in 0 until barCount) {
                    val phase = tick * 2.5f + i * 0.9f
                    val amp = if (state == AgentVisualState.SPEAKING) {
                        0.4f + 0.6f * abs(sin(phase.toDouble()).toFloat())
                    } else {
                        0.25f + 0.75f * rmsLevel * abs(sin(phase.toDouble()).toFloat())
                    }
                    val bh = radius * 0.20f * amp.coerceAtLeast(0.25f)
                    val bx = startX + i * gap
                    barRect.set(bx - barW / 2f, mouthY - bh / 2f, bx + barW / 2f, mouthY + bh / 2f)
                    canvas.drawRoundRect(barRect, barW, barW, accentPaint)
                }
            }
            AgentVisualState.THINKING, AgentVisualState.ACTING -> {
                for (i in -1..1) {
                    val bounce = sin((tick * 2.2f - i * 0.8f).toDouble()).toFloat()
                    accentPaint.color = if (i == 0) c2 else c1
                    canvas.drawCircle(
                        cx + i * radius * 0.22f,
                        mouthY - bounce * 2f * density,
                        radius * 0.065f,
                        accentPaint,
                    )
                }
            }
            else -> {
                // Friendly subtle smile bar
                accentPaint.color = c1
                barRect.set(
                    cx - radius * 0.20f,
                    mouthY - 1.5f * density,
                    cx + radius * 0.20f,
                    mouthY + 1.5f * density,
                )
                canvas.drawRoundRect(barRect, 2f * density, 2f * density, accentPaint)
            }
        }
    }
}
