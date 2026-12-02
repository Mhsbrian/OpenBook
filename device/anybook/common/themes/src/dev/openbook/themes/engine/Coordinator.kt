// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The only writer of theme state (docs/theme-engine.md §4). An apply is a journalled sequence, not a transaction:
//   1. read every target part; skip a part the platform already holds;
//   2. keep the previous values (and the previous wallpaper's image) in a journal, durable before any write;
//   3. write the parts in the fixed order, each confirmed by reading back what the platform applied, within 5 s;
//   4. a part that fails rolls the earlier ones back, in reverse, each read back the same way;
//   5. a completed apply turns its journal into that apply's Undo record.
// An open journal at the next start or boot means an apply was interrupted: recovery undoes it, part by part, and
// leaves alone a part someone changed since (§4.3). Undo is valid only while the platform still reads exactly what
// its apply wrote, and is never partial (§4.6).
package dev.openbook.themes.engine

import dev.openbook.themes.model.Json
import dev.openbook.themes.model.JsonException

/** One part of an apply: the value before, how to put it back, what was asked and what the platform read after. */
data class Entry(
    val part: PartId,
    val before: String,
    val restore: String,
    val spec: String,
    val started: Boolean = false,
    val after: String? = null,
)

/** The journal of a running apply, and once it completes, that apply's Undo record. */
data class Record(
    val id: String,
    /** The theme being applied ("" for an Undo, which applies a snapshot). */
    val themeId: String,
    /** The theme the look was before, when Themes knew it ("" for a look set elsewhere). */
    val previousThemeId: String,
    val undo: Boolean,
    val entries: List<Entry>,
) {
    fun toJson(): String = Json.write(linkedMapOf(
        "id" to id,
        "theme" to themeId,
        "previous" to previousThemeId,
        "undo" to undo,
        "entries" to entries.map {
            linkedMapOf(
                "part" to it.part.key,
                "before" to it.before,
                "restore" to it.restore,
                "spec" to it.spec,
                "started" to it.started,
                "after" to it.after,
            )
        },
    ))

    companion object {
        @Suppress("UNCHECKED_CAST")
        fun fromJson(text: String): Record {
            val m = Json.obj(text)
            val entries = (m["entries"] as? List<Any?> ?: throw JsonException("no entries")).map { e ->
                val o = e as? Map<String, Any?> ?: throw JsonException("bad entry")
                Entry(
                    part = PartId.of(o["part"] as? String ?: "") ?: throw JsonException("bad part"),
                    before = o["before"] as? String ?: throw JsonException("no before"),
                    restore = o["restore"] as? String ?: throw JsonException("no restore"),
                    spec = o["spec"] as? String ?: throw JsonException("no spec"),
                    started = o["started"] as? Boolean ?: false,
                    after = o["after"] as? String,
                )
            }
            return Record(
                id = m["id"] as? String ?: throw JsonException("no id"),
                themeId = m["theme"] as? String ?: "",
                previousThemeId = m["previous"] as? String ?: "",
                undo = m["undo"] as? Boolean ?: false,
                entries = entries,
            )
        }
    }
}

/** The look after the last completed apply: the theme and every part's value, for reconciliation (§4.5). */
data class Applied(val themeId: String, val values: Map<PartId, String>, val specs: Map<PartId, String>) {
    fun toJson(): String = Json.write(linkedMapOf(
        "theme" to themeId,
        "values" to values.entries.associate { it.key.key to it.value },
        "specs" to specs.entries.associate { it.key.key to it.value },
    ))

    companion object {
        @Suppress("UNCHECKED_CAST")
        fun fromJson(text: String): Applied {
            val m = Json.obj(text)
            fun parts(k: String) = (m[k] as? Map<String, Any?> ?: emptyMap()).mapNotNull { (key, v) ->
                PartId.of(key)?.let { id -> (v as? String)?.let { id to it } }
            }.toMap()
            return Applied(m["theme"] as? String ?: "", parts("values"), parts("specs"))
        }
    }
}

sealed class Outcome {
    /** Every part is confirmed. [timings] are ms since the apply began, per part, as each was read back. */
    data class Done(val written: List<PartId>, val timings: Map<PartId, Long>, val totalMs: Long) : Outcome()

    /** [failed] didn't apply. [rolledBack] says the earlier parts are as they were; else [notRestored] are not. */
    data class Failed(
        val failed: PartId,
        val reason: String,
        val rolledBack: Boolean,
        val notRestored: List<PartId>,
    ) : Outcome()

    /** Undo's record no longer matches what the platform reads; nothing was written. */
    object Stale : Outcome()
}

/** What recovery did with each part of an interrupted apply. */
enum class Recovered {
    RESTORED,
    /** Only the fields of a part that still read the apply's values were put back; the others were changed since. */
    RESTORED_FIELDS,
    ALREADY_BEFORE,
    LEFT_CHANGED_ELSEWHERE,
    NOT_RESTORED,
}

class Coordinator(
    parts: List<Part>,
    private val store: RecordStore,
    private val clock: Clock = Clock.Monotonic,
    private val timeoutMs: Long = 5_000,
    private val pollMs: Long = 25,
    private val newId: () -> String = { java.util.UUID.randomUUID().toString() },
) {
    private val parts = parts.associateBy { it.id }

    /**
     * Debug builds only: a part that throws, or a pause before or after a part, so failure, kill and background checks
     * can be run.
     */
    var failAt: PartId? = null
    var pauseAfter: PartId? = null
    var pauseBefore: PartId? = null
    var pauseMs: Long = 0

    fun part(id: PartId) = parts.getValue(id)

    /** Every part's current value. */
    fun readAll(): Map<PartId, String> = parts.values.associate { it.id to it.read() }

    fun last(): Applied? = store.read(RecordStore.LAST)?.let { runCatching { Applied.fromJson(it) }.getOrNull() }

    fun undoRecord(): Record? = store.read(RecordStore.UNDO)?.let { runCatching { Record.fromJson(it) }.getOrNull() }

    fun journal(): Record? = store.read(RecordStore.JOURNAL)?.let { runCatching { Record.fromJson(it) }.getOrNull() }

    /** True when the platform already holds [spec] for part [id], knowing what the last apply wrote. */
    fun satisfied(id: PartId, current: String, spec: String, last: Applied? = last()): Boolean {
        val p = part(id)
        if (p.satisfies(current, spec)) return true
        val lastSpec = last?.specs?.get(id) ?: return false
        val lastValue = last.values[id] ?: return false
        return lastSpec == spec && p.same(current, lastValue)
    }

    /**
     * Applies [targets] (part → spec) as one journalled apply. [onStep] is told each part as the platform confirms
     * it: (done, total, part).
     */
    @Synchronized
    fun apply(
        themeId: String,
        targets: Map<PartId, String>,
        previousThemeId: String = "",
        onStep: (Int, Int, PartId) -> Unit = { _, _, _ -> },
    ): Outcome = run(themeId, previousThemeId, targets, undo = false, onStep = onStep)

    /** Undo of the last completed apply, if the platform still reads what it wrote. */
    @Synchronized
    fun undo(onStep: (Int, Int, PartId) -> Unit = { _, _, _ -> }): Outcome {
        val rec = undoRecord() ?: return Outcome.Stale
        if (!undoValid(rec)) {
            endUndo()
            return Outcome.Stale
        }
        val targets = LinkedHashMap<PartId, String>()
        rec.entries.forEach { targets[it.part] = it.restore }
        val out = run(rec.previousThemeId, rec.themeId, targets, undo = true, onStep = onStep)
        if (out is Outcome.Done) endUndo()
        return out
    }

    /** Undo is offered only while every part still reads exactly what its apply wrote. */
    fun undoValid(rec: Record? = undoRecord()): Boolean =
        rec != null && rec.entries.isNotEmpty() && rec.entries.all { e ->
            val after = e.after ?: return@all false
            part(e.part).same(part(e.part).read(), after)
        }

    /** Ends the Undo offer and deletes what it kept. */
    fun endUndo() {
        val rec = undoRecord() ?: return
        rec.entries.forEach { if (it.restore != it.before) part(it.part).drop(it.restore) }
        store.delete(RecordStore.UNDO)
    }

    /** Checks the Undo record; ends it when anything differs. Returns whether Undo is still offered. */
    fun checkUndo(): Boolean {
        val rec = undoRecord() ?: return false
        if (undoValid(rec)) return true
        endUndo()
        return false
    }

    private fun run(
        themeId: String,
        previousThemeId: String,
        targets: Map<PartId, String>,
        undo: Boolean,
        onStep: (Int, Int, PartId) -> Unit,
    ): Outcome {
        val t0 = clock.now()
        val last = last()
        val id = newId()
        // 1. What has to change, in the fixed order.
        val written = HashSet<PartId>()
        val todoAll = LinkedHashMap<PartId, String>()
        val todo = PartId.entries.filter { it in targets && it in parts }.mapNotNull { pid ->
            val spec = targets.getValue(pid)
            val current = part(pid).read().also { todoAll[pid] = it }
            val follows = part(pid).dependsOn(spec).any { it in written }
            if (!follows && satisfied(pid, current, spec, last)) null
            else Triple(pid, current, spec).also { written.add(pid) }
        }
        if (todo.isEmpty()) {
            // Nothing to write: no journal, and the Undo record of the last apply stays as it is.
            store.write(RecordStore.LAST, Applied(themeId, todoAll, targets.filterKeys { it in parts }).toJson())
            return Outcome.Done(emptyList(), emptyMap(), clock.now() - t0)
        }
        // 2. The journal, durable before any write.
        val entries = todo.map { (pid, current, spec) ->
            Entry(pid, current, part(pid).keep(current, id), spec)
        }.toMutableList()
        var journal = Record(id, themeId, previousThemeId, undo, entries.toList())
        store.write(RecordStore.JOURNAL, journal.toJson())

        val timings = LinkedHashMap<PartId, Long>()
        for ((i, e) in entries.withIndex()) {
            if (pauseBefore == e.part && pauseMs > 0) clock.sleep(pauseMs)
            val p = part(e.part)
            entries[i] = e.copy(started = true)
            journal = journal.copy(entries = entries.toList())
            store.write(RecordStore.JOURNAL, journal.toJson())
            val failure: String? = try {
                if (failAt == e.part) throw IllegalStateException("failure injected at ${e.part.key}")
                val after = p.write(e.spec)
                DebugHooks.afterWrite(e.part)
                entries[i] = entries[i].copy(after = after)
                journal = journal.copy(entries = entries.toList())
                store.write(RecordStore.JOURNAL, journal.toJson())
                if (waitApplied(p, after)) null else "not read back within ${timeoutMs} ms"
            } catch (t: Exception) {
                t.message ?: t.javaClass.simpleName
            }
            if (failure != null) {
                val notRestored = rollback(entries.subList(0, i + 1).toList())
                if (notRestored.isEmpty()) {
                    entries.forEach { if (it.restore != it.before) part(it.part).drop(it.restore) }
                    store.delete(RecordStore.JOURNAL)
                } else {
                    store.write(RecordStore.JOURNAL, journal.copy(entries = entries.toList()).toJson())
                }
                return Outcome.Failed(e.part, failure, notRestored.isEmpty(), notRestored)
            }
            timings[e.part] = clock.now() - t0
            onStep(i + 1, entries.size, e.part)
            if (pauseAfter == e.part && pauseMs > 0) clock.sleep(pauseMs)
        }

        // 5. Done: the journal becomes this apply's Undo record (an Undo leaves none), and the look is recorded.
        val previousUndo = undoRecord()
        if (previousUndo != null && previousUndo.id != id) {
            previousUndo.entries.forEach { if (it.restore != it.before) part(it.part).drop(it.restore) }
            store.delete(RecordStore.UNDO)
        }
        if (!undo && entries.isNotEmpty()) {
            store.write(RecordStore.UNDO, journal.copy(entries = entries.toList()).toJson())
        } else {
            entries.forEach { if (it.restore != it.before) part(it.part).drop(it.restore) }
        }
        // The look now: what each written part read back, and what the others read before; no second full read.
        val values = LinkedHashMap<PartId, String>()
        todoAll.forEach { (pid, current) -> values[pid] = current }
        entries.forEach { e -> e.after?.let { values[e.part] = it } }
        val specs = LinkedHashMap<PartId, String>()
        targets.forEach { (k, v) -> if (k in parts) specs[k] = v }
        // A part an Undo put back from a kept file has no spec to compare next time; drop it.
        if (undo) specs.keys.retainAll { k -> entries.none { it.part == k && it.restore != it.before } }
        store.write(RecordStore.LAST, Applied(themeId, values, specs).toJson())
        store.delete(RecordStore.JOURNAL)
        return Outcome.Done(entries.map { it.part }, timings, clock.now() - t0)
    }

    private fun put(p: Part, spec: String, done: Recovered, restored: MutableMap<PartId, String>, id: PartId): Recovered =
        try {
            val v = p.write(spec)
            if (waitApplied(p, v)) done.also { restored[id] = v } else Recovered.NOT_RESTORED
        } catch (t: Exception) {
            Recovered.NOT_RESTORED
        }

    /**
     * For a part of fields: the current value with every field that reads the apply's value (and differs from before)
     * set back to before. Null when no field is the apply's, or the part has no fields.
     */
    internal fun mergeBack(p: Part, current: String, before: String, applied: String): String? {
        val cur = p.fields(current) ?: return null
        val bef = p.fields(before) ?: return null
        val app = p.fields(applied) ?: return null
        var changed = false
        val merged = LinkedHashMap<String, String>()
        for ((k, v) in cur) {
            val back = bef[k]
            if (back != null && v == app[k] && v != back) {
                merged[k] = back
                changed = true
            } else {
                merged[k] = v
            }
        }
        return if (changed) p.compose(merged) else null
    }

    /** Puts [done] back in reverse order. Returns the parts that could not be restored. */
    private fun rollback(done: List<Entry>): List<PartId> {
        val failed = ArrayList<PartId>()
        val restored = LinkedHashMap<PartId, String>()
        for (e in done.asReversed()) {
            if (!e.started) continue
            val p = part(e.part)
            try {
                if (p.same(p.read(), e.before)) continue
                val v = p.write(e.restore)
                if (waitApplied(p, v)) restored[e.part] = v else failed.add(e.part)
            } catch (t: Exception) {
                failed.add(e.part)
            }
        }
        noteRestored(restored)
        return failed
    }

    /**
     * A part put back from a kept copy reads a new value (the wallpaper gets a new id). The last applied look takes
     * it, so the picture Themes put back isn't later shown as a change made elsewhere.
     */
    private fun noteRestored(restored: Map<PartId, String>) {
        if (restored.isEmpty()) return
        val last = last() ?: return
        val values = LinkedHashMap(last.values)
        restored.forEach { (k, v) -> if (k in values) values[k] = v }
        store.write(RecordStore.LAST, last.copy(values = values).toJson())
    }

    private fun waitApplied(p: Part, value: String): Boolean {
        val deadline = clock.now() + timeoutMs
        while (true) {
            if (runCatching { p.applied(value) }.getOrDefault(false)) return true
            if (clock.now() >= deadline) return false
            clock.sleep(pollMs)
        }
    }

    /**
     * Recovers an interrupted apply (§4.3): for each part, in reverse, the theme's value is put back to the
     * snapshot's, the snapshot's value is left, and anything else was changed elsewhere and is left too. Returns null
     * when there was nothing to recover.
     */
    @Synchronized
    fun recover(): Map<PartId, Recovered>? {
        val j = journal() ?: return null
        val result = LinkedHashMap<PartId, Recovered>()
        val restored = LinkedHashMap<PartId, String>()
        for (e in j.entries.asReversed()) {
            val p = parts[e.part] ?: continue
            val current = runCatching { p.read() }.getOrNull()
            if (current == null) { result[e.part] = Recovered.NOT_RESTORED; continue }
            val ours = when {
                e.after != null -> p.same(current, e.after)
                e.started -> !p.same(current, e.before) && p.startedWrite(current, e.before, e.spec)
                else -> false
            }
            // A part of several fields can hold some of the apply's values and not others: put back only the fields
            // that read the apply's value, and leave the rest, which are as they were or were changed since.
            val partial = if (ours || !e.started) null else mergeBack(p, current, e.before, e.after ?: e.spec)
            result[e.part] = when {
                p.same(current, e.before) -> Recovered.ALREADY_BEFORE
                ours -> put(p, e.restore, Recovered.RESTORED, restored, e.part)
                partial != null -> put(p, partial, Recovered.RESTORED_FIELDS, restored, e.part)
                else -> Recovered.LEFT_CHANGED_ELSEWHERE
            }
        }
        noteRestored(restored)
        if (result.values.none { it == Recovered.NOT_RESTORED }) {
            j.entries.forEach { if (it.restore != it.before) parts[it.part]?.drop(it.restore) }
            store.delete(RecordStore.JOURNAL)
        }
        return result
    }
}
