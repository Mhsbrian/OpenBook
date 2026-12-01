// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The parts of a look as the platform holds them, in the fixed apply order of docs/theme-engine.md §4.1. Each value
// is a canonical string read from the platform, so the coordinator, the journal and Undo work on any part alike and
// are tested on the host with fake parts.
package dev.openbook.themes.engine

/** Apply order: journal, wallpaper, light or dark and contrast, colour, the overlay, the launcher, pointer and sound. */
enum class PartId(val key: String) {
    WALLPAPER("wallpaper"),
    MODE("mode"),
    CONTRAST("contrast"),
    COLOUR("colour"),
    OVERLAY("overlay"),
    LAUNCHER("launcher"),
    POINTER("pointer"),
    SOUND("sound");

    companion object {
        fun of(key: String) = entries.firstOrNull { it.key == key }
    }
}

/** One part of the look. Implementations talk to the platform; the coordinator never does. */
interface Part {
    val id: PartId

    /** The platform's current value. */
    fun read(): String

    /**
     * Writes [spec] and returns the value the platform reads once it has applied it. For most parts the spec is the
     * value; the wallpaper returns its new id. Throws when the platform refuses.
     */
    fun write(spec: String): String

    /** Readback: true once the platform has applied [value] (for colour, the resolved palette, not the setting). */
    fun applied(value: String): Boolean = same(read(), value)

    /** Equality for reconciliation, recovery and Undo. Colour ignores SystemUI's bookkeeping keys. */
    fun same(a: String, b: String): Boolean = a == b

    /** True when the current value already is what [spec] would write, so the part is skipped. */
    fun satisfies(current: String, spec: String): Boolean = same(current, spec)

    /**
     * Recovery only: a write was started and the journal never recorded its result. True when [current] can only be
     * that write's. The default is [satisfies]; the wallpaper, whose value is an id the platform assigns, overrides it.
     */
    fun startedWrite(current: String, before: String, spec: String): Boolean = satisfies(current, spec)

    /**
     * A part made of fields written one after another (`k=v;…`: the launcher, the pointer, the sounds), or null when one
     * write sets the whole value. Recovery reconciles such a part field by field, since a crash can land between two
     * of its writes.
     */
    fun fields(value: String): Map<String, String>? = null

    /** A value from [fields], in this part's format. */
    fun compose(fields: Map<String, String>): String = fields.entries.joinToString(";") { "${it.key}=${it.value}" }

    /** Parts whose write makes this one's spec mean something new: when one of them is written, so is this one. */
    fun dependsOn(spec: String): Set<PartId> = emptySet()

    /** Keeps what putting [value] back needs beyond the value itself (the wallpaper's image). Returns the spec. */
    fun keep(value: String, slot: String): String = value

    /** Deletes what [keep] kept for a spec. */
    fun drop(spec: String) {}
}

/** Time and waiting, injectable so the tests run instantly. */
interface Clock {
    fun now(): Long
    fun sleep(ms: Long)

    object Monotonic : Clock {
        override fun now() = java.lang.System.nanoTime() / 1_000_000
        override fun sleep(ms: Long) = Thread.sleep(ms)
    }
}

/** Where the journal, the Undo record and the last applied look live. Writes are durable when they return. */
interface RecordStore {
    fun read(name: String): String?
    fun write(name: String, text: String)
    fun delete(name: String)

    companion object {
        const val JOURNAL = "journal.json"
        const val UNDO = "undo.json"
        const val LAST = "last-applied.json"
    }
}

/**
 * Debug builds only: points where the check suite kills Themes, so recovery can be tested at them. The engine sets them
 * from debug properties; a `user` build leaves them null.
 */
object DebugHooks {
    /** Die right after this part's write returns, before the journal records what it read back. */
    @Volatile var dieAfterWrite: PartId? = null

    /** Die inside this part, between two of its writes. */
    @Volatile var dieInside: PartId? = null

    @Volatile var die: () -> Unit = {}

    fun afterWrite(part: PartId) { if (dieAfterWrite == part) die() }

    fun inside(part: PartId) { if (dieInside == part) die() }
}
