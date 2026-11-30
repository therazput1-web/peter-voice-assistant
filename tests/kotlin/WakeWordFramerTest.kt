package com.peter.voiceassistant

/**
 * JVM tests for WakeWordFramer (pure Kotlin, no Android classes).
 *
 * Run: scripts/run_kotlin_tests.sh
 * These assert the framing rules that OnnxWakeWordDetector relies
 * on — the same rules verified against openWakeWord in Python
 * (from-scratch re-implementation scored 0.9435, identical to
 * openWakeWord's own Model.predict on a "Hey Peter" clip).
 */
fun main() {
    var passed = 0
    var failed = 0
    fun check(name: String, cond: Boolean, detail: String = "") {
        if (cond) {
            passed++
            println("  [PASS] $name")
        } else {
            failed++
            println("  [FAIL] $name $detail")
        }
    }

    val silence = ShortArray(WakeWordFramer.FRAME_SAMPLES) { 0 }
    val tone = ShortArray(WakeWordFramer.FRAME_SAMPLES) { (it % 100).toShort() }

    // Frame size is enforced: the live loop feeds exactly 1280 samples.
    val framer = WakeWordFramer()
    var threw = false
    try {
        framer.addAudio(ShortArray(100))
    } catch (_: IllegalArgumentException) {
        threw = true
    }
    check("wrong frame size throws", threw)

    // Mel window: the new frame + 480 overlap samples — once enough
    // history exists. (On the very first frame the ring buffer only
    // holds 1280 samples, so the window is 1280 — same as openWakeWord
    // slicing a short buffer.) Mirror the detector's per-frame flow:
    // addAudio -> melWindowAudio -> appendMelFrames -> windows.
    var thirdWindowSize = 0
    repeat(3) { i ->
        framer.addAudio(tone)
        if (i == 0) {
            check(
                "first mel window is just the frame (no history yet)",
                framer.melWindowAudio().size == 1280,
                "got ${framer.melWindowAudio().size}"
            )
        }
        if (i == 2) thirdWindowSize = framer.melWindowAudio().size
        framer.appendMelFrames(List(8) { FloatArray(WakeWordFramer.MEL_BINS) { 0.5f } })
        framer.embeddingWindows()
    }
    check(
        "mel window is 1280+480 samples once history exists",
        thirdWindowSize == 1280 + 480, "got $thirdWindowSize"
    )
    // The last embedding window ends with the newest mel frames.
    framer.addAudio(tone)
    framer.appendMelFrames(List(8) { FloatArray(WakeWordFramer.MEL_BINS) { 0.5f } })
    val windows2 = framer.embeddingWindows()
    check("one embedding window per frame", windows2.size == 1, "got ${windows2.size}")
    check(
        "window is 76x32 floats",
        windows2[0].size == 76 * 32, "got ${windows2[0].size}"
    )
    check("window starts with init ones", windows2[0][0] == 1f)
    check(
        "window ends with new frames",
        windows2[0][(76 - 1) * 32] == 0.5f
    )
    // The accumulator is consumed: a second call yields nothing new.
    check("accumulator consumed", framer.embeddingWindows().isEmpty())

    // Classifier input needs 16 embeddings and >5 frames fed.
    val framer2 = WakeWordFramer()
    check("no features before warmup", !framer2.hasFeatures())
    repeat(20) { i ->
        framer2.addAudio(if (i % 2 == 0) tone else silence)
        framer2.appendMelFrames(List(8) { FloatArray(WakeWordFramer.MEL_BINS) { 0.5f } })
        for (w in framer2.embeddingWindows()) {
            framer2.appendEmbedding(FloatArray(WakeWordFramer.EMBEDDING_DIM) { 0.1f })
        }
    }
    check("features after warmup", framer2.hasFeatures(), "framesFed=${framer2.framesFed}")
    val input = framer2.classifierInput()
    check(
        "classifier input is 16x96",
        input.size == 16 * 96, "got ${input.size}"
    )
    check("classifier input values flow through", input.all { it == 0.1f })

    // Warm-up rule: 16 embeddings but only 5 frames fed -> not ready.
    // (hasFeatures gates on framesFed; classifierInput itself only
    // needs the 16 embeddings — the detector always checks
    // hasFeatures first, so the warm-up rule is enforced there.)
    val framer3 = WakeWordFramer()
    repeat(16) { framer3.appendEmbedding(FloatArray(WakeWordFramer.EMBEDDING_DIM) { 0.2f }) }
    check("16 embeddings but 0 frames -> not ready", !framer3.hasFeatures())
    check(
        "classifierInput works once 16 embeddings exist",
        framer3.classifierInput().size == 16 * 96
    )

    // Embedding size is enforced.
    var threw3 = false
    try {
        framer3.appendEmbedding(FloatArray(10))
    } catch (_: IllegalArgumentException) {
        threw3 = true
    }
    check("wrong embedding size throws", threw3)

    // Mel transform matches openWakeWord: spec/10 + 2.
    check("transformMel(0)=2", WakeWordFramer.transformMel(0f) == 2f)
    check("transformMel(10)=3", WakeWordFramer.transformMel(10f) == 3f)

    // Reset restores the initial state.
    framer2.reset()
    check("reset clears features", !framer2.hasFeatures())
    check("reset clears framesFed", framer2.framesFed == 0)

    println("WakeWordFramerTest: $passed passed, $failed failed")
    if (failed > 0) throw AssertionError("$failed check(s) failed")
}
