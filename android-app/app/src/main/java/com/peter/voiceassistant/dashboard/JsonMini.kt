package com.peter.voiceassistant.dashboard

/**
 * A tiny JSON parser (PETER 4.0, Phase 5 — tracker 3H.64).
 *
 * Pure Kotlin, no Android imports, so it is unit-testable on the
 * JVM. It exists because the Android framework's `org.json` classes
 * are stubs in JVM unit tests (they throw "Stub!"), so parsing the
 * dashboard server's `/status` and `/memories` JSON with them
 * cannot be tested without Robolectric. The app's runtime code
 * ([PeterClient]) uses this parser for the new endpoints; the old
 * POST /command path keeps `org.json` (it is only exercised on a
 * device, as before).
 *
 * The parser is deliberately small: objects, arrays, strings
 * (with escapes), numbers (integers and decimals), booleans and
 * null. Anything malformed returns null instead of throwing, so a
 * bad server reply degrades to "not available yet" rather than a
 * crash. It is not a general-purpose JSON library — do not grow it
 * into one; if the app ever needs full JSON on the JVM, that is a
 * dependency decision, not a parser extension.
 */
sealed interface JsonValue {
    data class Obj(val fields: Map<String, JsonValue>) : JsonValue
    data class Arr(val items: List<JsonValue>) : JsonValue
    data class Str(val value: String) : JsonValue
    data class Num(val raw: String) : JsonValue {
        fun asInt(): Int? = raw.toIntOrNull()
        fun asDouble(): Double? = raw.toDoubleOrNull()
    }
    data class Bool(val value: Boolean) : JsonValue
    object Null : JsonValue
}

object JsonMini {

    /** Parse [text] into a [JsonValue], or null when it is not valid JSON. */
    fun parse(text: String): JsonValue? {
        val parser = Parser(text)
        val value = parser.parseValue() ?: return null
        parser.skipWs()
        return if (parser.atEnd()) value else null
    }

    /** Convenience: the top-level object, or null. */
    fun parseObject(text: String): Map<String, JsonValue>? =
        (parse(text) as? JsonValue.Obj)?.fields

    private class Parser(private val text: String) {
        private var pos = 0

        fun atEnd(): Boolean = pos >= text.length

        fun skipWs() {
            while (pos < text.length && text[pos].isWhitespace()) pos++
        }

        fun parseValue(): JsonValue? {
            skipWs()
            if (atEnd()) return null
            return when (text[pos]) {
                '{' -> parseObject()
                '[' -> parseArray()
                '"' -> parseString()?.let { JsonValue.Str(it) }
                't' -> parseLiteral("true", JsonValue.Bool(true))
                'f' -> parseLiteral("false", JsonValue.Bool(false))
                'n' -> parseLiteral("null", JsonValue.Null)
                '-', in '0'..'9' -> parseNumber()
                else -> null
            }
        }

        private fun parseLiteral(word: String, value: JsonValue): JsonValue? {
            if (!text.startsWith(word, pos)) return null
            pos += word.length
            return value
        }

        private fun parseNumber(): JsonValue? {
            val start = pos
            if (pos < text.length && text[pos] == '-') pos++
            while (pos < text.length && (text[pos].isDigit() || text[pos] in ".eE+-")) pos++
            val raw = text.substring(start, pos)
            if (raw.isEmpty() || raw == "-" || raw == "." || raw == "-.") return null
            return JsonValue.Num(raw)
        }

        private fun parseObject(): JsonValue? {
            pos++ // consume '{'
            val fields = mutableMapOf<String, JsonValue>()
            skipWs()
            if (pos < text.length && text[pos] == '}') {
                pos++
                return JsonValue.Obj(fields)
            }
            while (true) {
                skipWs()
                val key = parseString() ?: return null
                skipWs()
                if (pos >= text.length || text[pos] != ':') return null
                pos++
                val value = parseValue() ?: return null
                fields[key] = value
                skipWs()
                if (pos >= text.length) return null
                when (text[pos]) {
                    ',' -> { pos++; continue }
                    '}' -> { pos++; return JsonValue.Obj(fields) }
                    else -> return null
                }
            }
        }

        private fun parseArray(): JsonValue? {
            pos++ // consume '['
            val items = mutableListOf<JsonValue>()
            skipWs()
            if (pos < text.length && text[pos] == ']') {
                pos++
                return JsonValue.Arr(items)
            }
            while (true) {
                val value = parseValue() ?: return null
                items.add(value)
                skipWs()
                if (pos >= text.length) return null
                when (text[pos]) {
                    ',' -> { pos++; continue }
                    ']' -> { pos++; return JsonValue.Arr(items) }
                    else -> return null
                }
            }
        }

        private fun parseString(): String? {
            if (pos >= text.length || text[pos] != '"') return null
            pos++
            val out = StringBuilder()
            while (pos < text.length) {
                val ch = text[pos++]
                when (ch) {
                    '"' -> return out.toString()
                    '\\' -> {
                        if (pos >= text.length) return null
                        when (text[pos++]) {
                            '"' -> out.append('"')
                            '\\' -> out.append('\\')
                            '/' -> out.append('/')
                            'b' -> out.append('\b')
                            'f' -> out.append('\u000C')
                            'n' -> out.append('\n')
                            'r' -> out.append('\r')
                            't' -> out.append('\t')
                            'u' -> {
                                if (pos + 4 > text.length) return null
                                val hex = text.substring(pos, pos + 4)
                                val code = hex.toIntOrNull(16) ?: return null
                                out.append(code.toChar())
                                pos += 4
                            }
                            else -> return null
                        }
                    }
                    else -> out.append(ch)
                }
            }
            return null // unterminated string
        }
    }
}
