package com.peter.voiceassistant.dashboard

import com.peter.voiceassistant.PeterClient
import com.sun.net.httpserver.HttpServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assume
import org.junit.Before
import org.junit.Test
import java.net.InetSocketAddress
import java.net.Socket

/**
 * End-to-end tests for `PeterClient.getStatus()` /
 * `getMemories()` (PETER 4.0, Phase 5 — tracker 3H.62/3H.64).
 *
 * A local JDK HTTP server stands in for Peter's dashboard server
 * (`peter/dashboard.py`): it serves the same JSON bodies, and
 * `GET /memories` enforces the same token gate (401 without the
 * right `X-Peter-Token`). This checks the client against the real
 * wire format — not just the parser — while keeping everything
 * on loopback, no phone and no real Peter needed.
 *
 * Note: `getStatus()` must NOT use `org.json` (stubs in JVM
 * tests); these tests would fail on a client that did.
 *
 * Environment note: these tests need loopback TCP from the JVM.
 * This VM's runtime sandbox blocks JVM TCP ("Other TCP
 * connections is turned off") while curl/Python loopback works,
 * so here the tests skip themselves via [Assume] after probing
 * the server with a raw socket. They run for real under
 * `./gradlew :app:testDebugUnitTest` on a dev machine. The same
 * wire format is verified in this VM by the Python dashboard
 * tests (`tests/test_dashboard_status.py`: /status + /memories,
 * including the 401 token gate) and by [StatusPayloadTest].
 */
class PeterClientStatusTest {

    private lateinit var server: HttpServer
    private var port: Int = 0

    @Before
    fun startServer() {
        server = HttpServer.create(InetSocketAddress(0), 0)
        server.createContext("/status") { exchange ->
            val body = """{"memories":12,"history":40,"expenses":7,"reminders":3,"deadlines":2,"month_total":1450.5}"""
            val bytes = body.toByteArray(Charsets.UTF_8)
            exchange.sendResponseHeaders(200, bytes.size.toLong())
            exchange.responseBody.use { it.write(bytes) }
        }
        server.createContext("/memories") { exchange ->
            val token = exchange.requestHeaders.getFirst("X-Peter-Token")
            if (token != "secret-token") {
                exchange.sendResponseHeaders(401, -1)
                exchange.close()
                return@createContext
            }
            val body = """{"memories":[{"id":1,"category":"likes","text":"likes tea"}]}"""
            val bytes = body.toByteArray(Charsets.UTF_8)
            exchange.sendResponseHeaders(200, bytes.size.toLong())
            exchange.responseBody.use { it.write(bytes) }
        }
        server.start()
        port = server.address.port
        assumeLoopbackTcpWorks()
    }

    /**
     * Skip the whole class when the JVM cannot talk TCP to its
     * own loopback server (this VM's runtime sandbox). A plain
     * socket probe tells us: the sandbox answers with a plain-text
     * denial instead of HTTP, so a non-HTTP first line means
     * "cannot test here", not "the client is broken".
     */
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
        server.stop(0)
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
