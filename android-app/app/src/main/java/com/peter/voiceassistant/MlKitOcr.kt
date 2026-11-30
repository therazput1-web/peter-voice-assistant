package com.peter.voiceassistant

import android.content.Context
import android.graphics.Bitmap
import java.lang.reflect.InvocationHandler
import java.lang.reflect.Method
import java.lang.reflect.Proxy
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit

/**
 * On-device text recognition for the APK (v3.7.0, B7; study §2.5).
 *
 * The engine is ML Kit Text Recognition v2 (Latin + Devanagari,
 * bundled models — no Play Services download, no network). The
 * practical pattern from the study: run Latin and Devanagari and
 * keep the fuller result.
 *
 * Why reflection: ML Kit is a Gradle dependency
 * (`com.google.mlkit:text-recognition` +
 * `text-recognition-devanagari`), and the manual plain-tools pipeline
 * cannot merge AAR manifests or resolve Play Services transitively.
 * So this file calls ML Kit only through reflection. In a Gradle
 * build the classes are present and OCR runs on-device; in the
 * manual-pipeline APK they are absent and [recognize] returns
 * [OcrResult.Unavailable] with a plain-language reason — the app
 * never pretends to read a photo it cannot read.
 *
 * The reflection surface is small and pinned to ML Kit v2's public
 * API:
 * - `TextRecognition.getClient(options)` (static)
 * - Latin: `TextRecognizerOptions.DEFAULT_OPTIONS` (static field)
 * - Devanagari: `DevanagariTextRecognizerOptions.Builder().build()`
 * - `InputImage.fromBitmap(bitmap, 0)` (static)
 * - `client.process(image)` -> `Task<Text>`; success/failure via
 *   `OnSuccessListener` / `OnFailureListener` dynamic proxies.
 * - `Text.getText()` for the recognised text.
 */
interface OcrEngine {
    /** Recognise text in [bitmap]. Never throws — failures are results. */
    fun recognize(bitmap: Bitmap): OcrResult
}

sealed class OcrResult {
    /** Text found; [script] is "latin", "devanagari" or "both". */
    data class Found(val text: String, val script: String) : OcrResult()

    /** The photo was read but no text was found in it. */
    object NoText : OcrResult()

    /** ML Kit is not in this build (manual-pipeline APK) or failed. */
    data class Unavailable(val reason: String) : OcrResult()
}

object MlKitOcr {

    /** Build the best engine for this APK: ML Kit when present, else the honest fallback. */
    fun create(context: Context): OcrEngine {
        return try {
            Class.forName("com.google.mlkit.vision.text.TextRecognition")
            ReflectiveMlKitEngine()
        } catch (_: ClassNotFoundException) {
            UnavailableOcrEngine(
                "On-device text recognition (ML Kit) is not in this build. " +
                    "It needs the Gradle build — the manual-pipeline APK " +
                    "cannot bundle ML Kit's Play Services libraries."
            )
        }
    }

    private class UnavailableOcrEngine(private val reason: String) : OcrEngine {
        override fun recognize(bitmap: Bitmap): OcrResult = OcrResult.Unavailable(reason)
    }

    /**
     * ML Kit via reflection. Runs Latin + Devanagari and keeps the
     * fuller result (more recognised characters wins; ties prefer
     * the script with more lines).
     */
    private class ReflectiveMlKitEngine : OcrEngine {
        override fun recognize(bitmap: Bitmap): OcrResult {
            return try {
                val latin = recognizeWith("latin", bitmap)
                val devanagari = recognizeWith("devanagari", bitmap)
                val best = listOfNotNull(latin, devanagari)
                    .maxByOrNull { it.length }
                when {
                    best.isNullOrBlank() -> OcrResult.NoText
                    latin != null && devanagari != null &&
                        latin.length == devanagari.length &&
                        latin != devanagari -> OcrResult.Found(
                        "$latin\n$devanagari", "both"
                    )
                    best == latin && latin != null -> OcrResult.Found(latin, "latin")
                    best == devanagari && devanagari != null ->
                        OcrResult.Found(devanagari, "devanagari")
                    else -> OcrResult.Found(best, "latin")
                }
            } catch (e: Exception) {
                OcrResult.Unavailable("Text recognition failed: ${e.message}")
            }
        }

        /** One script's text, or null when it found nothing / failed. */
        private fun recognizeWith(script: String, bitmap: Bitmap): String? {
            val options = when (script) {
                "latin" -> {
                    val cls = Class.forName(
                        "com.google.mlkit.vision.text.latin.TextRecognizerOptions"
                    )
                    cls.getField("DEFAULT_OPTIONS").get(null)
                }
                "devanagari" -> {
                    val builderCls = Class.forName(
                        "com.google.mlkit.vision.text.devanagari" +
                            ".DevanagariTextRecognizerOptions\$Builder"
                    )
                    val builder = builderCls.getDeclaredConstructor().newInstance()
                    builderCls.getMethod("build").invoke(builder)
                }
                else -> return null
            }
            val recognitionCls = Class.forName(
                "com.google.mlkit.vision.text.TextRecognition"
            )
            val client = recognitionCls
                .getMethod("getClient", Class.forName(
                    "com.google.mlkit.vision.text.TextRecognizerOptionsInterface"
                ))
                .invoke(null, options)
            val imageCls = Class.forName("com.google.mlkit.vision.common.InputImage")
            val image = imageCls.getMethod(
                "fromBitmap", Bitmap::class.java, Int::class.javaPrimitiveType
            ).invoke(null, bitmap, 0)
            val task = client.javaClass.getMethod("process", imageCls)
                .invoke(client, image)
            val text = awaitTaskText(task) ?: return null
            // Close the client when this script is done.
            try {
                client.javaClass.getMethod("close").invoke(client)
            } catch (_: Exception) {
            }
            return text.takeIf { it.isNotBlank() }
        }

        /**
         * Await a `Task<Text>` via dynamic proxies for
         * OnSuccessListener / OnFailureListener, then read
         * `Text.getText()` by reflection. 30 s cap — OCR on a photo
         * should take seconds; longer means something is stuck.
         */
        private fun awaitTaskText(task: Any): String? {
            val latch = CountDownLatch(1)
            var text: String? = null
            var failure: Exception? = null
            val taskClass = task.javaClass
            val successListener = Proxy.newProxyInstance(
                taskClass.classLoader,
                arrayOf(Class.forName("com.google.android.gms.tasks.OnSuccessListener")),
                object : InvocationHandler {
                    override fun invoke(
                        proxy: Any?, method: Method, args: Array<out Any>?
                    ): Any? {
                        if (method.name == "onSuccess" && args != null) {
                            val result = args[0]
                            text = result.javaClass.getMethod("getText")
                                .invoke(result) as? String
                            latch.countDown()
                        }
                        return null
                    }
                }
            )
            val failureListener = Proxy.newProxyInstance(
                taskClass.classLoader,
                arrayOf(Class.forName("com.google.android.gms.tasks.OnFailureListener")),
                object : InvocationHandler {
                    override fun invoke(
                        proxy: Any?, method: Method, args: Array<out Any>?
                    ): Any? {
                        if (method.name == "onFailure" && args != null) {
                            failure = args[0] as? Exception
                            latch.countDown()
                        }
                        return null
                    }
                }
            )
            taskClass.getMethod(
                "addOnSuccessListener",
                Class.forName("com.google.android.gms.tasks.OnSuccessListener")
            ).invoke(task, successListener)
            taskClass.getMethod(
                "addOnFailureListener",
                Class.forName("com.google.android.gms.tasks.OnFailureListener")
            ).invoke(task, failureListener)
            latch.await(30, TimeUnit.SECONDS)
            failure?.let { throw it }
            return text
        }
    }
}
