package com.peter.voiceassistant.agent

import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

/**
 * Minimal pure-framework HTTPS client for Google Gemini's REST
 * generateContent endpoint. Used directly on-device when the user
 * configures a Gemini API key in Phone Agent settings; never logs
 * the key or embeds any default key in code.
 */
object GeminiVisionClient {

    private const val ENDPOINT_TEMPLATE =
        "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s"

    data class GeminiCallResult(
        val ok: Boolean,
        val httpCode: Int,
        val body: String,
        val errorMessage: String? = null,
    )

    fun generatePlan(
        apiKey: String,
        model: String,
        requestJson: String,
        timeoutMs: Int = 25000,
    ): GeminiCallResult {
        val trimmedKey = apiKey.trim()
        if (trimmedKey.isEmpty()) {
            return GeminiCallResult(false, 0, "", "Gemini API key is empty")
        }
        val safeModel = model.trim().ifEmpty { PhoneAgentSettings.DEFAULT_MODEL }
        val url = String.format(ENDPOINT_TEMPLATE, safeModel, trimmedKey)
        return try {
            val conn = (URL(url).openConnection() as HttpURLConnection).apply {
                requestMethod = "POST"
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                doOutput = true
                connectTimeout = timeoutMs
                readTimeout = timeoutMs
            }
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { w ->
                w.write(requestJson)
                w.flush()
            }
            val code = conn.responseCode
            val body = if (code in 200..299) {
                conn.inputStream.bufferedReader(Charsets.UTF_8).use { it.readText() }
            } else {
                conn.errorStream?.bufferedReader(Charsets.UTF_8)?.use { it.readText() } ?: ""
            }
            conn.disconnect()
            if (code in 200..299) {
                GeminiCallResult(true, code, body)
            } else {
                GeminiCallResult(false, code, body, "Gemini HTTP $code")
            }
        } catch (e: Exception) {
            GeminiCallResult(false, 0, "", e.message ?: "Network error")
        }
    }
}
