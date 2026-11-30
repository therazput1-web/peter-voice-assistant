package com.peter.voiceassistant

import org.json.JSONObject
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL

/**
 * Talks to Peter's local dashboard server (POST /command and GET /).
 *
 * The server is plain HTTP on 127.0.0.1 only — nothing leaves the
 * device. The APK talks to whichever device runs Peter: on the phone
 * that is Termux Peter with --dashboard; the same endpoint works on
 * the laptop (python main.py --dashboard) when the APK runs there.
 *
 * v3.6.0: POST /command needs the per-install dashboard token
 * (``~/.peter/dashboard_token`` on the device running Peter, printed
 * once when the dashboard starts). The token is sent as an
 * ``X-Peter-Token`` header; without it the server answers 401.
 * GET / (the connection check) stays public.
 */
class PeterClient(private val baseUrl: String, private val token: String? = null) {

    /** Last HTTP status from sendCommand (0 = could not reach server). */
    var lastHttpCode: Int = 0
        private set

    /** Is the server up? GET / must answer 200. */
    fun ping(timeoutMs: Int = 3000): Boolean {
        return try {
            val conn = (URL(baseUrl.trimEnd('/') + "/").openConnection()
                as HttpURLConnection).apply {
                requestMethod = "GET"
                connectTimeout = timeoutMs
                readTimeout = timeoutMs
            }
            val ok = conn.responseCode == 200
            conn.disconnect()
            ok
        } catch (_: Exception) {
            false
        }
    }

    /**
     * Send one command to Peter, return his reply.
     * Returns null when the server cannot be reached or answers badly
     * (including 401 — token missing or wrong; see [lastHttpCode]).
     */
    fun sendCommand(text: String, timeoutMs: Int = 30000): String? {
        lastHttpCode = 0
        return try {
            val conn = (URL(baseUrl.trimEnd('/') + "/command").openConnection()
                as HttpURLConnection).apply {
                requestMethod = "POST"
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                if (!token.isNullOrBlank()) {
                    setRequestProperty("X-Peter-Token", token)
                }
                doOutput = true
                connectTimeout = timeoutMs
                readTimeout = timeoutMs
            }
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { w ->
                w.write(JSONObject().put("text", text).toString())
                w.flush()
            }
            val code = conn.responseCode
            lastHttpCode = code
            val body = if (code in 200..299) {
                conn.inputStream.bufferedReader(Charsets.UTF_8).readText()
            } else {
                conn.errorStream?.bufferedReader(Charsets.UTF_8)?.readText() ?: ""
            }
            conn.disconnect()
            if (code != 200) return null
            JSONObject(body).optString("reply", "")
        } catch (_: Exception) {
            null
        }
    }
}
