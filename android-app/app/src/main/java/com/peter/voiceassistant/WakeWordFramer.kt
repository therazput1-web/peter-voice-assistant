package com.peter.voiceassistant

/**
 * Streaming audio framing for the openWakeWord "Hey Peter" detector
 * (v3.7.0, B6; study §2.4). Pure Kotlin — no Android classes, no
 * ONNX Runtime — so it is unit-testable on the JVM.
 *
 * This is a line-for-line mirror of openWakeWord's
 * `AudioFeatures._streaming_features` + `get_features(16)` (verified
 * in this VM: a from-scratch Python copy of the same steps scored
 * 0.9435 on a "Hey Peter" clip, identical to openWakeWord's own
 * `Model.predict` — see the v3.7.0 work notes). The ONNX models
 * themselves run in [OnnxWakeWordDetector]; this class only decides
 * *which* audio and *which* mel/embedding windows feed them.
 *
 * The pipeline, per 1280-sample (80 ms) frame at 16 kHz — the
 * detector drives it in this order:
 * 1. [addAudio]: append the frame to a 10-second raw PCM ring buffer.
 * 2. [melWindowAudio]: the last (new samples + 480) samples, which
 *    the detector runs through the melspectrogram model, transforms
 *    with [transformMel] (`spec / 10 + 2`), and hands back to
 *    [appendMelFrames]. The mel buffer starts as 76 frames of ones
 *    (openWakeWord's initial `np.ones((76, 32))`) and is capped at
 *    970 frames.
 * 3. [embeddingWindows]: for each new 80 ms frame, the 76-frame mel
 *    window ending 8 frames before the previous one ([-76+ndx : ndx],
 *    ndx = -8*i). The detector runs the embedding model on each and
 *    hands the 96-dim results to [appendEmbedding] (capped at 120).
 * 4. Once [hasFeatures] is true, [classifierInput] returns the last
 *    16 embeddings as [1, 16, 96] for the hey-peter classifier.
 */
class WakeWordFramer {

    companion object {
        const val SAMPLE_RATE = 16000
        const val FRAME_SAMPLES = 1280 // 80 ms at 16 kHz
        const val MEL_BINS = 32
        const val MEL_WINDOW_FRAMES = 76
        const val MEL_BUFFER_MAX_FRAMES = 970 // 10 s * 97 frames/s
        const val EMBEDDING_DIM = 96
        const val FEATURE_BUFFER_MAX = 120 // ~10 s of embeddings
        const val CLASSIFIER_FRAMES = 16
        const val RAW_BUFFER_MAX_SAMPLES = 160000 // 10 s
        const val MEL_OVERLAP_SAMPLES = 480 // 160 * 3, see _streaming_melspectrogram
        const val WARMUP_FRAMES = 5 // first predictions are zeroed

        /** openWakeWord's mel transform: makes the ONNX mel output match Google's speech_embedding. */
        fun transformMel(value: Float): Float = value / 10f + 2f
    }

    /** Raw 16-bit PCM, newest last. Capped at 10 seconds. */
    private val rawBuffer = ArrayDeque<Short>()

    /** Mel frames, newest last. Starts as 76 frames of ones. */
    private val melBuffer = ArrayDeque<FloatArray>()

    /** 96-dim embeddings, newest last. Capped at 120. */
    private val featureBuffer = ArrayDeque<FloatArray>()

    /** New samples since the mel-spectrogram was last updated. */
    private var accumulatedSamples = 0

    /** Frames fed so far (for the warm-up rule). */
    var framesFed: Int = 0
        private set

    init {
        repeat(MEL_WINDOW_FRAMES) { melBuffer.add(FloatArray(MEL_BINS) { 1f }) }
    }

    /** Step 1: append one 80 ms frame of 16 kHz PCM. */
    fun addAudio(frame: ShortArray) {
        require(frame.size == FRAME_SAMPLES) {
            "Wake-word frames must be exactly $FRAME_SAMPLES samples, got ${frame.size}"
        }
        frame.forEach { rawBuffer.addLast(it) }
        while (rawBuffer.size > RAW_BUFFER_MAX_SAMPLES) rawBuffer.removeFirst()
        accumulatedSamples += FRAME_SAMPLES
        framesFed++
    }

    /** Step 2a: the raw PCM the melspectrogram model must run on now. */
    fun melWindowAudio(): ShortArray {
        val n = minOf(accumulatedSamples + MEL_OVERLAP_SAMPLES, rawBuffer.size)
        val out = ShortArray(n)
        for (i in 0 until n) out[i] = rawBuffer[rawBuffer.size - n + i]
        return out
    }

    /** Step 2b: append mel frames (already transformed) from the model output. */
    fun appendMelFrames(frames: List<FloatArray>) {
        frames.forEach { melBuffer.addLast(it) }
        while (melBuffer.size > MEL_BUFFER_MAX_FRAMES) melBuffer.removeFirst()
    }

    /**
     * Step 3a: the 76x32 mel windows that need embedding now — one
     * per newly accumulated 80 ms frame, newest last. Call after
     * [appendMelFrames]. Consumes the accumulator, like openWakeWord
     * resetting `accumulated_samples` to 0.
     */
    fun embeddingWindows(): List<FloatArray> {
        val windows = mutableListOf<FloatArray>()
        val frames = accumulatedSamples / FRAME_SAMPLES
        for (i in frames - 1 downTo 0) {
            // ndx = -8*i, or the end of the buffer when i == 0.
            val ndx = if (i == 0) melBuffer.size else melBuffer.size - 8 * i
            val start = ndx - MEL_WINDOW_FRAMES
            if (start < 0) continue
            val window = FloatArray(MEL_WINDOW_FRAMES * MEL_BINS)
            for (r in 0 until MEL_WINDOW_FRAMES) {
                melBuffer[start + r].copyInto(window, r * MEL_BINS)
            }
            windows.add(window)
        }
        accumulatedSamples = 0
        return windows
    }

    /** Step 3b: append one embedding (96 floats) from the embedding model. */
    fun appendEmbedding(embedding: FloatArray) {
        require(embedding.size == EMBEDDING_DIM) {
            "Embeddings must be $EMBEDDING_DIM floats, got ${embedding.size}"
        }
        featureBuffer.addLast(embedding)
        while (featureBuffer.size > FEATURE_BUFFER_MAX) featureBuffer.removeFirst()
    }

    /** True once the classifier has enough history to be trusted. */
    fun hasFeatures(): Boolean =
        featureBuffer.size >= CLASSIFIER_FRAMES && framesFed > WARMUP_FRAMES

    /** Step 4: the last 16 embeddings, flattened to [16 * 96] floats (row-major, oldest first). */
    fun classifierInput(): FloatArray {
        require(featureBuffer.size >= CLASSIFIER_FRAMES) {
            "Need $CLASSIFIER_FRAMES embeddings, have ${featureBuffer.size}"
        }
        val out = FloatArray(CLASSIFIER_FRAMES * EMBEDDING_DIM)
        val start = featureBuffer.size - CLASSIFIER_FRAMES
        for (i in 0 until CLASSIFIER_FRAMES) {
            featureBuffer[start + i].copyInto(out, i * EMBEDDING_DIM)
        }
        return out
    }

    fun reset() {
        rawBuffer.clear()
        melBuffer.clear()
        repeat(MEL_WINDOW_FRAMES) { melBuffer.add(FloatArray(MEL_BINS) { 1f }) }
        featureBuffer.clear()
        accumulatedSamples = 0
        framesFed = 0
    }
}
