// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// A small, strict JSON reader and writer with no Android types, so the model, its serializer and the apply plan are
// tested on the host. Objects keep their key order; numbers are Long when integral, Double otherwise.
package dev.openbook.themes.model

class JsonException(message: String) : Exception(message)

object Json {
    /** Nesting and size limits: a theme file is untrusted (docs/theme-engine.md §7). */
    const val MAX_DEPTH = 32
    const val MAX_CHARS = 256 * 1024

    fun parse(text: String): Any? {
        if (text.length > MAX_CHARS) throw JsonException("too large")
        val p = Parser(text)
        val v = p.value(0)
        p.ws()
        if (p.i != text.length) throw JsonException("trailing text at ${p.i}")
        return v
    }

    @Suppress("UNCHECKED_CAST")
    fun obj(text: String): Map<String, Any?> =
        parse(text) as? Map<String, Any?> ?: throw JsonException("not an object")

    fun write(v: Any?): String = StringBuilder().also { write(it, v) }.toString()

    private fun write(sb: StringBuilder, v: Any?) {
        when (v) {
            null -> sb.append("null")
            is String -> quote(sb, v)
            is Boolean -> sb.append(v)
            is Int, is Long -> sb.append(v)
            is Float -> num(sb, v.toDouble())
            is Double -> num(sb, v)
            is Map<*, *> -> {
                sb.append('{')
                var first = true
                for ((k, value) in v) {
                    if (!first) sb.append(',')
                    first = false
                    quote(sb, k as String)
                    sb.append(':')
                    write(sb, value)
                }
                sb.append('}')
            }
            is Iterable<*> -> {
                sb.append('[')
                var first = true
                for (value in v) {
                    if (!first) sb.append(',')
                    first = false
                    write(sb, value)
                }
                sb.append(']')
            }
            else -> throw JsonException("cannot write ${v::class.simpleName}")
        }
    }

    private fun num(sb: StringBuilder, d: Double) {
        if (d.isNaN() || d.isInfinite()) throw JsonException("not a finite number")
        if (d == Math.rint(d) && Math.abs(d) < 1e15) sb.append(d.toLong()).append(".0") else sb.append(d)
    }

    private fun quote(sb: StringBuilder, s: String) {
        sb.append('"')
        for (c in s) {
            when (c) {
                '"' -> sb.append("\\\"")
                '\\' -> sb.append("\\\\")
                '\n' -> sb.append("\\n")
                '\r' -> sb.append("\\r")
                '\t' -> sb.append("\\t")
                else -> if (c < ' ') sb.append(String.format("\\u%04x", c.code)) else sb.append(c)
            }
        }
        sb.append('"')
    }

    private class Parser(val s: String) {
        var i = 0

        fun ws() {
            while (i < s.length && (s[i] == ' ' || s[i] == '\n' || s[i] == '\r' || s[i] == '\t')) i++
        }

        fun value(depth: Int): Any? {
            if (depth > MAX_DEPTH) throw JsonException("too deep")
            ws()
            if (i >= s.length) throw JsonException("unexpected end")
            return when (s[i]) {
                '{' -> obj(depth)
                '[' -> arr(depth)
                '"' -> str()
                't' -> lit("true", true)
                'f' -> lit("false", false)
                'n' -> lit("null", null)
                else -> num()
            }
        }

        fun lit(word: String, v: Any?): Any? {
            if (!s.startsWith(word, i)) throw JsonException("bad literal at $i")
            i += word.length
            return v
        }

        fun obj(depth: Int): Map<String, Any?> {
            i++
            val m = LinkedHashMap<String, Any?>()
            ws()
            if (i < s.length && s[i] == '}') { i++; return m }
            while (true) {
                ws()
                if (i >= s.length || s[i] != '"') throw JsonException("expected a key at $i")
                val k = str()
                if (m.containsKey(k)) throw JsonException("duplicate key $k")
                ws()
                if (i >= s.length || s[i] != ':') throw JsonException("expected : at $i")
                i++
                m[k] = value(depth + 1)
                ws()
                if (i >= s.length) throw JsonException("unexpected end")
                if (s[i] == ',') { i++; continue }
                if (s[i] == '}') { i++; return m }
                throw JsonException("expected , or } at $i")
            }
        }

        fun arr(depth: Int): List<Any?> {
            i++
            val l = ArrayList<Any?>()
            ws()
            if (i < s.length && s[i] == ']') { i++; return l }
            while (true) {
                l.add(value(depth + 1))
                ws()
                if (i >= s.length) throw JsonException("unexpected end")
                if (s[i] == ',') { i++; continue }
                if (s[i] == ']') { i++; return l }
                throw JsonException("expected , or ] at $i")
            }
        }

        fun str(): String {
            i++
            val sb = StringBuilder()
            while (true) {
                if (i >= s.length) throw JsonException("unterminated string")
                val c = s[i++]
                when {
                    c == '"' -> return sb.toString()
                    c == '\\' -> {
                        if (i >= s.length) throw JsonException("bad escape")
                        when (val e = s[i++]) {
                            '"', '\\', '/' -> sb.append(e)
                            'b' -> sb.append('\b')
                            'f' -> sb.append('\u000c')
                            'n' -> sb.append('\n')
                            'r' -> sb.append('\r')
                            't' -> sb.append('\t')
                            'u' -> {
                                if (i + 4 > s.length) throw JsonException("bad escape")
                                sb.append(s.substring(i, i + 4).toIntOrNull(16)?.toChar()
                                    ?: throw JsonException("bad escape"))
                                i += 4
                            }
                            else -> throw JsonException("bad escape")
                        }
                    }
                    c < ' ' -> throw JsonException("control character in string")
                    else -> sb.append(c)
                }
            }
        }

        fun num(): Any {
            val start = i
            if (i < s.length && s[i] == '-') i++
            while (i < s.length && (s[i].isDigit() || s[i] == '.' || s[i] == 'e' || s[i] == 'E' || s[i] == '+' ||
                    s[i] == '-')) i++
            val t = s.substring(start, i)
            if (t.isEmpty() || t == "-") throw JsonException("bad value at $start")
            return if (t.any { it == '.' || it == 'e' || it == 'E' }) {
                t.toDoubleOrNull() ?: throw JsonException("bad number $t")
            } else {
                t.toLongOrNull() ?: throw JsonException("bad number $t")
            }
        }
    }
}

/** Typed reads from a parsed object. */
@Suppress("UNCHECKED_CAST")
internal class Obj(val m: Map<String, Any?>) {
    fun str(k: String): String? = m[k] as? String
    fun int(k: String): Int? = (m[k] as? Number)?.toLong()?.takeIf { it in Int.MIN_VALUE..Int.MAX_VALUE }?.toInt()
    fun long(k: String): Long? = (m[k] as? Number)?.toLong()
    fun float(k: String): Float? = (m[k] as? Number)?.toFloat()
    fun bool(k: String): Boolean? = m[k] as? Boolean
    fun obj(k: String): Obj? = (m[k] as? Map<String, Any?>)?.let { Obj(it) }
    fun list(k: String): List<Any?>? = m[k] as? List<Any?>
    fun has(k: String) = m.containsKey(k)
}
