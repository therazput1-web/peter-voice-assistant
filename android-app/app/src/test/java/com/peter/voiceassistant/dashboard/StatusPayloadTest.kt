package com.peter.voiceassistant.dashboard

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/**
 * Unit tests for the dashboard status payloads (PETER 4.0,
 * Phase 5 — tracker 3H.62/3H.64). A count that is missing or
 * not a number is null ("not available yet"), never a guessed
 * number. A malformed body parses to null / an empty list.
 */
class StatusPayloadTest {

    @Test
    fun `parses a full status body`() {
        val status = StatusPayload.parseStatus(
            """{"memories":12,"history":40,"expenses":7,"reminders":3,"deadlines":2,"month_total":1450.5}""",
        )!!
        assertEquals(12, status.memories)
        assertEquals(40, status.history)
        assertEquals(7, status.expenses)
        assertEquals(3, status.reminders)
        assertEquals(2, status.deadlines)
        assertEquals(1450.5, status.monthTotal!!, 0.001)
    }

    @Test
    fun `missing counts stay null, never zero`() {
        val status = StatusPayload.parseStatus("""{"memories":5}""")!!
        assertEquals(5, status.memories)
        assertNull(status.history)
        assertNull(status.expenses)
        assertNull(status.monthTotal)
    }

    @Test
    fun `non-number counts stay null`() {
        val status = StatusPayload.parseStatus(
            """{"memories":"many","history":true,"expenses":null}""",
        )!!
        assertNull(status.memories)
        assertNull(status.history)
        assertNull(status.expenses)
    }

    @Test
    fun `malformed status body parses to null`() {
        assertNull(StatusPayload.parseStatus(""))
        assertNull(StatusPayload.parseStatus("not json"))
        assertNull(StatusPayload.parseStatus("[1,2]"))
    }

    @Test
    fun `parses a memories list`() {
        val entries = StatusPayload.parseMemories(
            """{"memories":[{"id":1,"category":"likes","text":"likes tea"},{"id":2,"category":"dislikes","text":"hates rain"}]}""",
        )
        assertEquals(2, entries.size)
        assertEquals(1, entries[0].id)
        assertEquals("likes", entries[0].category)
        assertEquals("likes tea", entries[0].text)
        assertEquals(2, entries[1].id)
    }

    @Test
    fun `malformed memories body parses to an empty list`() {
        assertTrue(StatusPayload.parseMemories("").isEmpty())
        assertTrue(StatusPayload.parseMemories("not json").isEmpty())
        assertTrue(StatusPayload.parseMemories("""{"memories":"nope"}""").isEmpty())
    }

    @Test
    fun `missing entry fields stay null`() {
        val entries = StatusPayload.parseMemories(
            """{"memories":[{"text":"no id or category"}]}""",
        )
        assertEquals(1, entries.size)
        assertNull(entries[0].id)
        assertNull(entries[0].category)
        assertEquals("no id or category", entries[0].text)
    }
}
