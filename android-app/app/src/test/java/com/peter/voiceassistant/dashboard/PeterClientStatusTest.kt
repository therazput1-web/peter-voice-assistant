package com.peter.voiceassistant.dashboard

import com.peter.voiceassistant.PeterClient
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume
import org.junit.Before
import org.junit.Test
import java.io.BufferedReader
import java.io.InputStreamReader
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket

/**
 * End-to-end tests for `PeterClient.getStatus()` /
 * `getMemories()` (PETER 4.0, Phase 5 — tracker 3H.62/3H.64).
 *
 * Uses a stdlib [ServerSocket] HTTP responder (rather than
 * `com.sun.net.httpserver.HttpServer`, which is absent from the Android
 * SDK bootclasspath under AGP unit compilation) to serve the same wire
 * format as `peter/dashboard.py`, including the `X-Peter-Token` 401 gate.
 */
class PeterClientStatusTest {

    private lateinit var server: ServerSocket
    private var port: Int = 0
    @Volatile
    private var running = false
    private var serverThread: Thread? = null

    @Before
    fun startServer() {
        server = ServerSocket(0)
        port = server.localPort
        running = true
        serverThread = Thread({
            while (running && !server.isClosed) {
                val client = try {
                    server.accept()
                } catch (_: Exception) {
                    break
                }
                Thread({ handleConnection(client) }, "peter-test-conn").start()
            }
        }, "peter-test-http").apply {
            isDaemon = true
            start()
        }
        assumeLoopbackTcpWorks()
    }

    private fun handleConnection(socket: Socket) {
        socket.use { sock ->
            val reader = BufferedReader(InputStreamReader(sock.getInputStream(), Charsets.UTF_8))
            val requestLine = reader.readLine() ?: return
            val path = requestLine.split(" ").getOrNull(1).orEmpty()
            val headers = mutableMapOf<String, String>()
            while (true) {
                val line = reader.readLine() ?: break
                if (line.isEmpty()) break
                val idx = line.indexOf(':')
                if (idx > 0) {
                    headers[line.substring(0, idx).trim().lowercase()] =
                        line.substring(idx + 1).trim()
                }
            }

            val (statusCode, statusText, body) = when (path) {
                "/status" -> Triple(
                    200,
                    "OK",
                    """{"memories":12,"history":40,"expenses":7,"reminders":3,"deadlines":2,"month_total":1450.5}""",
                )
                "/memories" -> {
                    if (headers["x-peter-token"] != "secret-token") {
                        Triple(401, "Unauthorized", "")
                    } else {
                        Triple(
                            200,
                            "OK",
                            """{"memories":[{"id":1,"category":"likes","text":"likes tea"}]}""",
                        )
                    }
                }
                else -> Triple(404, "Not Found", "")
            }

            val bodyBytes = body.toByteArray(Charsets.UTF_8)
            val head = buildString {
                append("HTTP/1.1 $statusCode $statusText\r\n")
                append("Content-Type: application/json; charset=utf-8\r\n")
                append("Content-Length: ${bodyBytes.size}\r\n")
                append("Connection: close\r\n\r\n")
            }.toByteArray(Charsets.UTF_8)
            sock.getOutputStream().apply {
                write(head)
                if (bodyBytes.isNotEmpty()) write(bodyBytes)
                flush()
            }
        }
    }

    private fun assumeLoopbackTcpWorks() {
        val works = try {
            Socket().use { socket ->
                socket.connect(InetSocketAddress("127.0.0.1", port), 2000)
                socket.soTimeout = 2000
                socket.getOutputStream().write(
                    "GET /status HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
                        .toByteArray(Charsets.UTF_8),
                )
                val head = ByteArray(5)
                var read = 0
                while (read < 5) {
                    val n = socket.getInputStream().read(head, read, 5 - read)
                    if (n < 0) break
                    read += n
                }
                read == 5 && String(head, Charsets.UTF_8) == "HTTP/"
            }
        } catch (_: Exception) {
            false
        }
        Assume.assumeTrue(
            "JVM loopback TCP is blocked in this VM (runtime sandbox); " +
                "run under ./gradlew :app:testDebugUnitTest on a dev machine.",
            works,
        )
    }

    @After
    fun stopServer() {
        running = false
        try {
            server.close()
        } catch (_: Exception) {
        }
        serverThread?.interrupt()
    }

    private fun client(token: String? = null) =
        PeterClient("http://127.0.0.1:$port", token)

    @Test
    fun `getStatus returns the live counts`() {
        val status = client().getStatus()!!
        assertEquals(12, status.memories)
        assertEquals(40, status.history)
        assertEquals(7, status.expenses)
        assertEquals(1450.5, status.monthTotal!!, 0.001)
    }

    @Test
    fun `getMemories returns entries with the right token`() {
        val entries = client("secret-token").getMemories()!!
        assertEquals(1, entries.size)
        assertEquals(1, entries[0].id)
        assertEquals("likes", entries[0].category)
        assertEquals("likes tea", entries[0].text)
    }

    @Test
    fun `getMemories returns null without a token`() {
        assertNull(client().getMemories())
    }

    @Test
    fun `getMemories returns null with a wrong token`() {
        assertNull(client("wrong-token").getMemories())
    }

    @Test
    fun `unreachable server returns null, never throws`() {
        val dead = PeterClient("http://127.0.0.1:1", "secret-token")
        assertNull(dead.getStatus())
        assertNull(dead.getMemories())
        assertTrue(dead.ping().not())
    }
}
