package com.peter.voiceassistant

import ai.onnxruntime.OnnxTensor
import ai.onnxruntime.OrtEnvironment
import ai.onnxruntime.OrtSession
import android.content.Context
import java.nio.FloatBuffer

/**
 * The "Hey Peter" wake-word detector, running the shipped
 * openWakeWord models on-device with ONNX Runtime (v3.7.0, B6;
 * study §2.4).
 *
 * Three ONNX files, loaded from the app's assets (decoded at build
 * time from the base64 text in `app/src/main/assets-b64/`, the same
 * text-only rule as the launcher icons):
 * - `melspectrogram.onnx` — PCM -> mel-spectrogram frames
 * - `embedding_model.onnx` — mel windows -> 96-dim embeddings
 * - `hey-peter.onnx` — last 16 embeddings -> score in [0, 1]
 *
 * Framing is [WakeWordFramer]'s job (a verified mirror of
 * openWakeWord's streaming path); this class only runs the models.
 * The threshold is 0.7, the same value Peter uses in Termux — and
 * the shipped model is TTS-trained, so "peter pan" scores ~0.97 and
 * WILL wake Peter (v3.6.0 A12 baseline). The real fix is retraining
 * on the user's voice (B3); this detector reports scores honestly and
 * never claims a false trigger cannot happen.
 *
 * Battery: ONNX Runtime inference is ~18 ms per 80 ms frame on a
 * budget MediaTek phone (community measurement, study §2.4), but
 * always-on listening still costs battery — the service stops itself
 * on battery saver and the toggle is OFF by default.
 */
class OnnxWakeWordDetector(context: Context) {

    companion object {
        /** Peter's threshold, same as Termux Peter (0.7). */
        const val THRESHOLD = 0.7f
        const val MEL_MODEL_ASSET = "melspectrogram.onnx"
        const val EMBEDDING_MODEL_ASSET = "embedding_model.onnx"
        const val CLASSIFIER_MODEL_ASSET = "hey-peter.onnx"
    }

    private val framer = WakeWordFramer()
    private var env: OrtEnvironment? = null
    private var melSession: OrtSession? = null
    private var embeddingSession: OrtSession? = null
    private var classifierSession: OrtSession? = null

    /** True when all three models loaded. False = wake word unavailable (never faked). */
    var isReady: Boolean = false
        private set

    /** Last load failure, for the UI to show honestly. Null when ready. */
    var loadError: String? = null
        private set

    init {
        try {
            env = OrtEnvironment.getEnvironment()
            val assets = context.assets
            melSession = env!!.createSession(readAsset(assets, MEL_MODEL_ASSET))
            embeddingSession = env!!.createSession(readAsset(assets, EMBEDDING_MODEL_ASSET))
            classifierSession = env!!.createSession(readAsset(assets, CLASSIFIER_MODEL_ASSET))
            isReady = true
        } catch (e: Exception) {
            loadError = "Wake-word models could not load: ${e.message}"
            close()
        }
    }

    private fun readAsset(assets: android.content.res.AssetManager, name: String): ByteArray {
        assets.open(name).use { return it.readBytes() }
    }

    /**
     * Flatten any nested ONNX float output to one float array.
     * The declared shapes carry symbolic dims, so the code must not
     * assume a rank — it only assumes the values are floats in
     * row-major order.
     */
    private fun flattenFloats(value: Any?): FloatArray {
        val out = mutableListOf<Float>()
        fun walk(v: Any?) {
            when (v) {
                is FloatArray -> v.forEach { out.add(it) }
                is Array<*> -> v.forEach { walk(it) }
                is Number -> out.add(v.toFloat())
                else -> throw IllegalStateException(
                    "Unexpected ONNX output value: ${v?.javaClass?.name}"
                )
            }
        }
        walk(value)
        return out.toFloatArray()
    }

    /**
     * Feed one 80 ms frame (1280 int16 samples at 16 kHz).
     * Returns the wake-word score in [0, 1] when the classifier ran,
     * or null while still warming up / when not ready. A score >=
     * [THRESHOLD] means "Hey Peter" was heard.
     */
    fun feed(frame: ShortArray): Float? {
        if (!isReady) return null
        val mel = melSession ?: return null
        val emb = embeddingSession ?: return null
        val clf = classifierSession ?: return null
        framer.addAudio(frame)
        // Mel-spectrogram over the new audio (+480-sample overlap).
        val audio = framer.melWindowAudio()
        val audioFloats = FloatArray(audio.size) { audio[it].toFloat() }
        val melFlat = OnnxTensor.createTensor(
            env, FloatBuffer.wrap(audioFloats),
            longArrayOf(1, audio.size.toLong())
        ).use { tensor ->
            mel.run(mapOf("input" to tensor)).use { results ->
                flattenFloats(results[0].value)
            }
        }
        // melFlat is time * 32 floats (row-major); split into frames x 32 and transform.
        val frameCount = melFlat.size / WakeWordFramer.MEL_BINS
        val melFrames = (0 until frameCount).map { t ->
            FloatArray(WakeWordFramer.MEL_BINS) { b ->
                WakeWordFramer.transformMel(melFlat[t * WakeWordFramer.MEL_BINS + b])
            }
        }
        framer.appendMelFrames(melFrames)
        // One embedding per new mel window.
        for (window in framer.embeddingWindows()) {
            val embFlat = OnnxTensor.createTensor(
                env, FloatBuffer.wrap(window),
                longArrayOf(1, WakeWordFramer.MEL_WINDOW_FRAMES.toLong(),
                    WakeWordFramer.MEL_BINS.toLong(), 1)
            ).use { tensor ->
                emb.run(mapOf("input_1" to tensor)).use { results ->
                    flattenFloats(results[0].value)
                }
            }
            // embFlat is 96 floats.
            framer.appendEmbedding(embFlat)
        }
        if (!framer.hasFeatures()) return null
        val input = framer.classifierInput()
        val score = OnnxTensor.createTensor(
            env, FloatBuffer.wrap(input),
            longArrayOf(1, WakeWordFramer.CLASSIFIER_FRAMES.toLong(),
                WakeWordFramer.EMBEDDING_DIM.toLong())
        ).use { tensor ->
            clf.run(mapOf("input" to tensor)).use { results ->
                flattenFloats(results[0].value)[0]
            }
        }
        return score
    }

    fun reset() {
        framer.reset()
    }

    fun close() {
        try { melSession?.close() } catch (_: Exception) {}
        try { embeddingSession?.close() } catch (_: Exception) {}
        try { classifierSession?.close() } catch (_: Exception) {}
        try { env?.close() } catch (_: Exception) {}
        melSession = null
        embeddingSession = null
        classifierSession = null
        env = null
        isReady = false
    }
}
