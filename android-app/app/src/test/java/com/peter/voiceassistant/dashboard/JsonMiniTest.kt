package com.peter.voiceassistant.dashboard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Unit tests for the minimal JSON parser (PETER 4.0, Phase 5 —
 * tracker 3H.64). The parser exists because Android's `org.json`
 * classes are stubs in JVM unit tests, so the dashboard's
 * `GET /status` and `GET /memories` parsing must not depend on
 * them. Every malformed input parses to null — it never throws,
 * because a bad server reply must show as "not available yet",
 * never crash the app.
 */
class JsonMiniTest {

    @Test
    fun `parses a flat object with every value kind`() {
        val fields = JsonMini.parseObject(
            """{"name":"peter","count":3,"ratio":1.5,"ok":true,"no":false,"missing":null}""",
        )!!
        assertEquals("peter", (fields["name"] as JsonValue.Str).value)
        assertEquals(3, (fields["count"] as JsonValue.Num).asInt())
        assertEquals(1.5, (fields["ratio"] as JsonValue.Num).asDouble()!!, 0.001)
        assertEquals(true, (fields["ok"] as JsonValue.Bool).value)
        assertEquals(false, (fields["no"] as JsonValue.Bool).value)
        assertTrue(fields["missing"] is JsonValue.Null)
    }

    @Test
    fun `parses nested objects and arrays`() {
        val fields = JsonMini.parseObject(
            """{"memories":[{"id":1,"text":"likes tea"},{"id":2,"text":"hates rain"}]}""",
        )!!
        val items = (fields["memories"] as JsonValue.Arr).items
        assertEquals(2, items.size)
        val first = (items[0] as JsonValue.Obj).fields
        assertEquals(1, (first["id"] as JsonValue.Num).asInt())
        assertEquals("likes tea", (first["text"] as JsonValue.Str).value)
    }

    @Test
    fun `handles whitespace and escaped strings`() {
        val fields = JsonMini.parseObject(
            "  { \"a\" : \"x\\ny\" , \"b\" : \"say \\\"hi\\\"\" }  ",
        )!!
        assertEquals("x\ny", (fields["a"] as JsonValue.Str).value)
        assertEquals("say \"hi\"", (fields["b"] as JsonValue.Str).value)
    }

    @Test
    fun `handles negative and exponent numbers`() {
        val fields = JsonMini.parseObject("""{"neg":-7,"exp":1.2e3}""")!!
        assertEquals(-7, (fields["neg"] as JsonValue.Num).asInt())
        assertEquals(1200.0, (fields["exp"] as JsonValue.Num).asDouble()!!, 0.001)
    }

    @Test
    fun `malformed input parses to null, never throws`() {
        assertNull(JsonMini.parseObject(""))
        assertNull(JsonMini.parseObject("not json"))
        assertNull(JsonMini.parseObject("""{"a":}"""))
        assertNull(JsonMini.parseObject("""{"a":1"""))
        assertNull(JsonMini.parseObject("""[1,2,3]"""))
        assertNull(JsonMini.parseObject("""{"a":tru}"""))
        assertNull(JsonMini.parseObject("""{"a":1,}"""))
    }

    @Test
    fun `parseValue accepts a top-level array`() {
        val value = JsonMini.parse("[1,\"two\",null]")
        val items = (value as JsonValue.Arr).items
        assertEquals(3, items.size)
        assertEquals(1, (items[0] as JsonValue.Num).asInt())
        assertEquals("two", (items[1] as JsonValue.Str).value)
        assertTrue(items[2] is JsonValue.Null)
    }
}
