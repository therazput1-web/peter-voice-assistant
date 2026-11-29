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
 */
class PeterClient(private val baseUrl: String) {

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
     * Returns null when the server cannot be reached or answers badly.
     */
    fun sendCommand(text: String, timeoutMs: Int = 30000): String? {
        return try {
            val conn = (URL(baseUrl.trimEnd('/') + "/command").openConnection()
                as HttpURLConnection).apply {
                requestMethod = "POST"
                setRequestProperty("Content-Type", "application/json; charset=utf-8")
                doOutput = true
                connectTimeout = timeoutMs
                readTimeout = timeoutMs
            }
            OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { w ->
                w.write(JSONObject().put("text", text).toString())
                w.flush()
            }
            val code = conn.responseCode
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
