// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Host tests for OpenBook Themes's model, serializer and apply plan (ANAL-488): no device, no Android types.
// Run by tests/themes/unit-test.sh, which CI runs through tests/run.sh.
package dev.openbook.themes.test

import dev.openbook.themes.engine.Applied
import dev.openbook.themes.engine.Clock
import dev.openbook.themes.engine.Coordinator
import dev.openbook.themes.engine.DebugHooks
import dev.openbook.themes.engine.Outcome
import dev.openbook.themes.engine.Part
import dev.openbook.themes.engine.PartId
import dev.openbook.themes.engine.Plan
import dev.openbook.themes.engine.PlanEnv
import dev.openbook.themes.engine.PreviewInputs
import dev.openbook.themes.engine.PreviewSync
import dev.openbook.themes.engine.Record
import dev.openbook.themes.engine.RecordStore
import dev.openbook.themes.engine.Recovered
import dev.openbook.themes.engine.WriteAgain
import dev.openbook.themes.model.BuiltIns
import dev.openbook.themes.model.ColourStyle
import dev.openbook.themes.model.IconStyle
import dev.openbook.themes.model.Json
import dev.openbook.themes.model.JsonException
import dev.openbook.themes.model.Mode
import dev.openbook.themes.model.Pointer
import dev.openbook.themes.model.Shapes
import dev.openbook.themes.model.ThemeCodec

private var failures = 0
private var checks = 0

private fun check(name: String, ok: Boolean, detail: () -> String = { "" }) {
    checks++
    if (!ok) {
        failures++
        println("FAIL $name ${detail()}")
    }
}

private inline fun <reified T : Throwable> throws(name: String, block: () -> Unit) {
    val ok = try { block(); false } catch (t: Throwable) { t is T }
    check(name, ok) { "expected ${T::class.simpleName}" }
}

// ----- fakes -------------------------------------------------------------------------------------------------------

private class MemStore : RecordStore {
    val files = HashMap<String, String>()
    override fun read(name: String) = files[name]
    override fun write(name: String, text: String) { files[name] = text }
    override fun delete(name: String) { files.remove(name) }
}

private class FakeClock : Clock {
    var t = 0L
    var onSleep: (Long) -> Unit = {}
    override fun now() = t
    override fun sleep(ms: Long) { onSleep(ms); t += ms }
}

/** A part whose platform value is a string. The wallpaper fake assigns ids, as WallpaperManager does. */
private class FakePart(override val id: PartId, var value: String, val log: MutableList<String>) : Part {
    var refuse = false
    var neverApplies = false
    var nextId = 100
    val kept = HashMap<String, String>()
    val dropped = ArrayList<String>()

    override fun read() = value

    override fun write(spec: String): String {
        log.add("${id.key}:$spec")
        if (refuse) throw IllegalStateException("refused")
        value = if (id == PartId.WALLPAPER) {
            if (spec.startsWith("kept:")) kept.getValue(spec) else "id=${nextId++}"
        } else spec
        return value
    }

    override fun applied(value: String) = !neverApplies && this.value == value

    override fun satisfies(current: String, spec: String) =
        if (id == PartId.WALLPAPER) false else current == spec

    override fun startedWrite(current: String, before: String, spec: String) =
        if (id == PartId.WALLPAPER) current != before else current == spec

    override fun keep(value: String, slot: String): String =
        if (id == PartId.WALLPAPER) ("kept:$slot").also { kept[it] = value } else value

    override fun drop(spec: String) { dropped.add(spec) }
}

private class Rig {
    val log = ArrayList<String>()
    val store = MemStore()
    val clock = FakeClock()
    val parts = linkedMapOf(
        PartId.WALLPAPER to FakePart(PartId.WALLPAPER, "id=1", log),
        PartId.MODE to FakePart(PartId.MODE, "night=0", log),
        PartId.COLOUR to FakePart(PartId.COLOUR, "{}", log),
        PartId.OVERLAY to FakePart(PartId.OVERLAY, "none", log),
        PartId.LAUNCHER to FakePart(PartId.LAUNCHER, "shape=circle;style=default;names=1", log),
        PartId.POINTER to FakePart(PartId.POINTER, "fill=0;outline=0;scale=1.00", log),
    )
    private var n = 0
    fun coordinator() = Coordinator(parts.values.toList(), store, clock, timeoutMs = 5_000, pollMs = 25,
        newId = { "rec${n++}" })
    operator fun get(id: PartId) = parts.getValue(id)
}

private val BLOOM = mapOf(
    PartId.WALLPAPER to "builtin:bloom-light",
    PartId.COLOUR to "{\"style\":\"VIBRANT\"}",
    PartId.OVERLAY to "on:[\"M0\",\"a\",\"b\",\"c\",\"d\"]",
    PartId.LAUNCHER to "shape=seven_sided_cookie;style=default;names=1",
    PartId.POINTER to "fill=3;outline=0;scale=1.00",
)

private val STRATA = mapOf(
    PartId.WALLPAPER to "builtin:strata-light",
    PartId.COLOUR to "{\"style\":\"SPRITZ\"}",
    PartId.OVERLAY to "on:[\"M1\",\"a\",\"b\",\"c\",\"d\"]",
    PartId.LAUNCHER to "shape=square;style=minimal;names=1",
    PartId.POINTER to "fill=5;outline=0;scale=1.00",
)

// ----- tests -------------------------------------------------------------------------------------------------------

private fun json() {
    val text = "{\"a\":1,\"b\":[true,null,\"x\\ny\"],\"c\":{\"d\":2.5}}"
    check("json round trip", Json.write(Json.parse(text)) == text) { Json.write(Json.parse(text)) }
    throws<JsonException>("json duplicate key") { Json.parse("{\"a\":1,\"a\":2}") }
    throws<JsonException>("json trailing text") { Json.parse("{} x") }
    throws<JsonException>("json too deep") { Json.parse("[".repeat(40) + "]".repeat(40)) }
    throws<JsonException>("json too large") { Json.parse("\"" + "x".repeat(Json.MAX_CHARS) + "\"") }
    throws<JsonException>("json control character") { Json.parse("\"a\u0001\"") }
}

private fun codec() {
    for (t in BuiltIns.ALL) {
        val back = ThemeCodec.read(ThemeCodec.write(t))
        check("codec round trip ${t.id}", back == t.copy(builtIn = false)) { "$back" }
        check("built-in ${t.id} valid", t.problems().isEmpty()) { "${t.problems()}" }
    }
    val seeded = BuiltIns.ALL[0].copy(colour = BuiltIns.ALL[0].colour.copy(seed = 0xFF1E88E5.toInt(),
        mode = Mode.DARK, contrast = 0.5f))
    check("codec seed", ThemeCodec.read(ThemeCodec.write(seeded)) == seeded.copy(builtIn = false))
    val newer = ThemeCodec.write(BuiltIns.ALL[0]).replace("\"format\":1", "\"format\":2")
    throws<JsonException>("codec refuses a newer format") { ThemeCodec.read(newer) }
    val blackOnBlack = ThemeCodec.write(BuiltIns.ALL[0]).replace("\"outline\":0", "\"outline\":1")
    throws<JsonException>("codec refuses black on black") { ThemeCodec.read(blackOnBlack) }
    val noOutline = ThemeCodec.write(BuiltIns.ALL[0]).replace("\"outline\":0", "\"outline\":2")
    throws<JsonException>("codec refuses no outline") { ThemeCodec.read(noOutline) }
    val unknown = ThemeCodec.write(BuiltIns.ALL[1]).replace("{\"format\":1,", "{\"format\":1,\"later\":{\"x\":1},")
    check("codec ignores unknown keys", ThemeCodec.read(unknown).name == "Bloom")
    val badShape = ThemeCodec.write(BuiltIns.ALL[0]).replace("\"circle\"", "\"blob\"")
    throws<JsonException>("codec refuses an unknown shape") { ThemeCodec.read(badShape) }
    val badWall = ThemeCodec.write(BuiltIns.ALL[0]).replace("builtin:folio-light", "builtin:../x")
    throws<JsonException>("codec refuses a bad wallpaper") { ThemeCodec.read(badWall) }
    check("codec built-in flag never read", !ThemeCodec.read(ThemeCodec.write(BuiltIns.ALL[2])).builtIn)
}

private fun pointer() {
    check("pointer black on white offered", Pointer.offered(Pointer.FILL_BLACK, Pointer.OUTLINE_WHITE))
    check("pointer black on black not offered", !Pointer.offered(Pointer.FILL_BLACK, Pointer.OUTLINE_BLACK))
    check("pointer no outline not offered", !Pointer.offered(Pointer.FILL_PINK, Pointer.OUTLINE_NONE))
    for (f in Pointer.FILLS) if (f != Pointer.FILL_BLACK) {
        check("pointer fill $f both outlines", Pointer.offered(f, 0) && Pointer.offered(f, 1))
    }
    val (saved, changed) = Pointer.forSave(Pointer.FILL_BLACK, Pointer.OUTLINE_BLACK, 1f)
    check("pointer save black on black", saved == Pointer(0, 0, 1f) && changed)
    val (saved2, changed2) = Pointer.forSave(Pointer.FILL_BLUE, Pointer.OUTLINE_NONE, 1.5f)
    check("pointer save no outline", saved2 == Pointer(4, 0, 1.5f) && changed2)
    check("pointer save offered", Pointer.forSave(2, 1, 2f) == (Pointer(2, 1, 2f) to false))
    check("pointer scale bounds", !Pointer(0, 0, 3f).offered && !Pointer(0, 0, 0.5f).offered)
}

private class Env(override val night: Boolean = false) : PlanEnv {
    override fun shapePath(shape: String) = "PATH-$shape"
    override fun soundSpec(set: String) = "ringtone=r|notification=n|alarm=a"
}

private fun plan() {
    val folio = Plan.targets(BuiltIns.byId("folio")!!, Env())
    check("plan folio parts", folio.keys.toList() == listOf(PartId.WALLPAPER, PartId.COLOUR, PartId.OVERLAY,
        PartId.LAUNCHER, PartId.POINTER, PartId.SOUND)) { "${folio.keys}" }
    check("plan folio wallpaper", folio[PartId.WALLPAPER] == "builtin:folio-light")
    check("plan folio no overlay", folio[PartId.OVERLAY] == Plan.OVERLAY_NONE)
    check("plan folio launcher", folio[PartId.LAUNCHER] == "shape=circle;style=default;names=1")
    check("plan folio pointer", folio[PartId.POINTER] == "fill=0;outline=0;scale=1.00")
    check("plan folio colour from the wallpaper", folio[PartId.COLOUR] == "from-wallpaper:TONAL_SPOT")
    check("plan colour spec", Plan.colourSpec(0xFF4B5BA8.toInt(), ColourStyle.TONAL_SPOT, fromWallpaper = true) ==
        "{\"android.theme.customization.accent_color\":\"4B5BA8\"," +
        "\"android.theme.customization.color_source\":\"home_wallpaper\"," +
        "\"android.theme.customization.system_palette\":\"4B5BA8\"," +
        "\"android.theme.customization.theme_style\":\"TONAL_SPOT\"}")
    val tideNight = Plan.targets(BuiltIns.byId("tide")!!, Env(night = true))
    check("plan night picture", tideNight[PartId.WALLPAPER] == "builtin:tide-dark")
    check("plan tide overlay", Plan.overlayValues(tideNight.getValue(PartId.OVERLAY)) ==
        listOf("PATH-arch", "google-sans", "google-sans-medium", "google-sans-text", "google-sans-text-medium"))
    check("plan tide minimal", tideNight[PartId.LAUNCHER] == "shape=arch;style=minimal;names=1")
    check("plan tide style", Plan.styleOfSpec(tideNight.getValue(PartId.COLOUR)) == ColourStyle.EXPRESSIVE)
    val dark = BuiltIns.byId("bloom")!!.let { it.copy(colour = it.colour.copy(mode = Mode.DARK, contrast = 1f,
        seed = 0xFFAA0000.toInt())) }
    val d = Plan.targets(dark, Env())
    check("plan dark writes mode", d[PartId.MODE] == "night=2")
    check("plan contrast", d[PartId.CONTRAST] == "contrast=1.00")
    check("plan preset source", d.getValue(PartId.COLOUR).contains("\"preset\"") &&
        Plan.seedOfSpec(d.getValue(PartId.COLOUR)) == 0xFFAA0000.toInt())
    check("plan colour canonical", Plan.canonicalColour(
        "{\"android.theme.customization.theme_style\":\"VIBRANT\",\"_applied_timestamp\":17,\"" +
            "android.theme.customization.color_both\":\"1\"}") ==
        "{\"android.theme.customization.theme_style\":\"VIBRANT\"}")
    check("plan colour null", Plan.canonicalColour(null) == "{}" && Plan.canonicalColour("not json") == "{}")
    val withSeed = Plan.colourSpec(0xFF102030.toInt(), ColourStyle.VIBRANT, fromWallpaper = true)
    val dropped = Plan.canonicalColour("{\"android.theme.customization.color_source\":\"home_wallpaper\"," +
        "\"android.theme.customization.theme_style\":\"VIBRANT\",\"_applied_timestamp\":9}")
    check("plan colour seed dropped by SystemUI is the same look", Plan.sameColour(withSeed, dropped))
    check("plan colour other style differs", !Plan.sameColour(withSeed,
        Plan.colourSpec(0xFF102030.toInt(), ColourStyle.SPRITZ, fromWallpaper = true)))
    check("plan colour preset never same as dropped", !Plan.sameColour(
        Plan.colourSpec(0xFF102030.toInt(), ColourStyle.VIBRANT, fromWallpaper = false), dropped))
    check("plan unset colour is folio's", Plan.sameColour("{}",
        Plan.colourSpec(0xFF4B5BA8.toInt(), ColourStyle.TONAL_SPOT, fromWallpaper = true)))
    check("plan unset colour isn't vibrant", !Plan.sameColour("{}",
        Plan.colourSpec(0xFF4B5BA8.toInt(), ColourStyle.VIBRANT, fromWallpaper = true)))
    defaultColour()
    wallpaperRewrite()
    writeAgain()
    seedlessWallpaper()
    check("plan fields", Plan.fields("a=1;b=x=y") == mapOf("a" to "1", "b" to "x=y"))
}

/** ANAL-532: SystemUI's default colours, unset or written out, are Folio's; nothing else is. */
private fun defaultColour() {
    val src = "\"android.theme.customization.color_source\""
    val sty = "\"android.theme.customization.theme_style\""
    val pal = "\"android.theme.customization.system_palette\""
    val acc = "\"android.theme.customization.accent_color\""
    var seedReads = 0
    val seed = { seedReads++; 0xFF7580EA.toInt() }
    fun default(setting: String?) = Plan.isDefaultColour(setting, seed)
    check("default colour: unset", default(null) && default("") && default("{}"))
    // As SystemUI wrote it on a system set up on preview.3 (the preview.4 release suite, ANAL-528).
    val written = "{$src:\"home_wallpaper\",$sty:\"TONAL_SPOT\"}"
    check("default colour: written out by SystemUI", default(written))
    check("default colour: with SystemUI's bookkeeping",
        default("{$src:\"home_wallpaper\",$sty:\"TONAL_SPOT\",\"android.theme.customization.color_both\":\"1\"," +
            "\"_applied_timestamp\":17}"))
    check("default colour: source or style alone", default("{$src:\"home_wallpaper\"}") && default("{$sty:\"TONAL_SPOT\"}"))
    check("default colour: no seed read without one", seedReads == 0) { "read $seedReads times" }
    check("default colour: the wallpaper's own seed",
        default("{$src:\"home_wallpaper\",$pal:\"7580EA\",$acc:\"7580ea\",$sty:\"TONAL_SPOT\"}"))
    check("default colour: as Themes writes Folio", default(Plan.colourSpec(0xFF7580EA.toInt(), ColourStyle.TONAL_SPOT,
        fromWallpaper = true)))
    check("default colour: another of the wallpaper's colours",
        !default("{$src:\"home_wallpaper\",$pal:\"4B5BA8\",$acc:\"4B5BA8\",$sty:\"TONAL_SPOT\"}"))
    check("default colour: a seed, the wallpaper's unknown",
        !Plan.isDefaultColour("{$src:\"home_wallpaper\",$pal:\"7580EA\",$sty:\"TONAL_SPOT\"}") { null })
    check("default colour: another style", !default("{$src:\"home_wallpaper\",$sty:\"VIBRANT\"}"))
    check("default colour: a preset", !default("{$src:\"preset\",$pal:\"7580EA\",$acc:\"7580EA\",$sty:\"TONAL_SPOT\"}"))
    check("default colour: the lock screen's", !default("{$src:\"lock_wallpaper\",$sty:\"TONAL_SPOT\"}"))
    check("default colour: an overlay package named", !default("{$src:\"home_wallpaper\",$sty:\"TONAL_SPOT\"," +
        "\"android.theme.customization.font\":\"com.example.font\"}"))
    // canonicalColour reads a broken setting as unset, as the check before ANAL-532 did.
    check("default colour: broken reads as unset", default("not json"))
}

private const val SRC = "\"android.theme.customization.color_source\""
private const val STY = "\"android.theme.customization.theme_style\""
private const val PAL = "\"android.theme.customization.system_palette\""
private const val ACC = "\"android.theme.customization.accent_color\""
private const val BOTH = "\"android.theme.customization.color_both\""
private val FOLIO_COLOUR = Plan.colourSpec(0xFF7580EA.toInt(), ColourStyle.TONAL_SPOT, fromWallpaper = true)

/** The failed Undo after Strata (ANAL-532's QEMU run): Strata's setting written back by SystemUI without its seed. */
private const val STRATA_REWRITTEN =
    "{$SRC:\"home_wallpaper\",$STY:\"SPRITZ\",\"_applied_timestamp\":1796180863326,$BOTH:\"1\"}"

/** ANAL-533: SystemUI's rewrite after a wallpaper change, in place of what Themes just wrote, and nothing else. */
private fun wallpaperRewrite() {
    check("rewrite: Strata's style replaced Folio's", Plan.isWallpaperRewrite(STRATA_REWRITTEN, FOLIO_COLOUR))
    check("rewrite: over a preset", Plan.isWallpaperRewrite(STRATA_REWRITTEN,
        Plan.colourSpec(0xFF7580EA.toInt(), ColourStyle.SPRITZ, fromWallpaper = false)))
    check("rewrite: over an unset setting put back by Undo", Plan.isWallpaperRewrite(STRATA_REWRITTEN, "{}"))
    check("rewrite: the same style reads as Themes's, so isn't one", !Plan.isWallpaperRewrite(
        "{$SRC:\"home_wallpaper\",$STY:\"TONAL_SPOT\",$BOTH:\"1\",\"_applied_timestamp\":5}", FOLIO_COLOUR))
    check("rewrite: of an unset setting, over an unset one", !Plan.isWallpaperRewrite(
        "{$SRC:\"home_wallpaper\",$BOTH:\"1\",\"_applied_timestamp\":5}", "{}"))
    check("rewrite: what Themes wrote isn't one", !Plan.isWallpaperRewrite(
        "{$ACC:\"7580EA\",$SRC:\"home_wallpaper\",$PAL:\"7580EA\",$STY:\"TONAL_SPOT\",\"_applied_timestamp\":5}",
        FOLIO_COLOUR))
    check("rewrite: a value with a seed (Wallpaper & style) isn't one", !Plan.isWallpaperRewrite(
        "{$SRC:\"home_wallpaper\",$PAL:\"4B5BA8\",$ACC:\"4B5BA8\",$STY:\"SPRITZ\",$BOTH:\"1\"}", FOLIO_COLOUR))
    check("rewrite: an accent alone is a seed", !Plan.isWallpaperRewrite(
        "{$SRC:\"home_wallpaper\",$ACC:\"4B5BA8\",$STY:\"SPRITZ\",$BOTH:\"1\"}", FOLIO_COLOUR))
    check("rewrite: without color_both isn't one", !Plan.isWallpaperRewrite(
        "{$SRC:\"home_wallpaper\",$STY:\"SPRITZ\",\"_applied_timestamp\":5}", FOLIO_COLOUR))
    check("rewrite: a preset isn't one", !Plan.isWallpaperRewrite(
        "{$SRC:\"preset\",$STY:\"SPRITZ\",$BOTH:\"1\"}", FOLIO_COLOUR))
    check("rewrite: the lock screen's colours aren't one", !Plan.isWallpaperRewrite(
        "{$SRC:\"lock_wallpaper\",$STY:\"SPRITZ\",$BOTH:\"0\"}", FOLIO_COLOUR))
    check("rewrite: unset or broken isn't one", !Plan.isWallpaperRewrite(null, FOLIO_COLOUR) &&
        !Plan.isWallpaperRewrite("", FOLIO_COLOUR) && !Plan.isWallpaperRewrite("not json", FOLIO_COLOUR))
}

/** ANAL-533: when the colour part writes again while its readback misses. */
private fun writeAgain() {
    val ours = "{$ACC:\"7580EA\",$SRC:\"home_wallpaper\",$PAL:\"7580EA\",$STY:\"TONAL_SPOT\",\"_applied_timestamp\":7}"
    var w = WriteAgain(FOLIO_COLOUR, since = 1000)
    check("again: replaced by SystemUI's rewrite, at once", w.due(1025, STRATA_REWRITTEN) == WriteAgain.Why.REPLACED)
    check("again: then the palette, a second after the second write", w.due(1050, ours) == null &&
        w.due(2024, ours) == null && w.due(2025, ours) == WriteAgain.Why.PALETTE)
    check("again: at most twice", w.count == 2 && w.due(9000, ours) == null && w.due(9000, STRATA_REWRITTEN) == null)
    w = WriteAgain(FOLIO_COLOUR, since = 1000)
    check("again: in place, the palette not yet, waits", w.due(1500, ours) == null && w.due(1999, ours) == null)
    check("again: in place, another palette after a second", w.due(2000, ours) == WriteAgain.Why.PALETTE)
    w = WriteAgain(FOLIO_COLOUR, since = 1000)
    check("again: SystemUI's rewrite in the same style is in place, so waits", w.due(1025,
        "{$SRC:\"home_wallpaper\",$STY:\"TONAL_SPOT\",$BOTH:\"1\"}") == null)
    val elsewhere = "{$SRC:\"home_wallpaper\",$PAL:\"4B5BA8\",$ACC:\"4B5BA8\",$STY:\"VIBRANT\",$BOTH:\"1\"}"
    check("again: a colour set elsewhere is left", w.due(1025, elsewhere) == null && w.due(9000, elsewhere) == null &&
        w.due(9000, "{$SRC:\"preset\",$PAL:\"112233\",$STY:\"SPRITZ\"}") == null && w.count == 0)
    w = WriteAgain("{}", since = 0)
    check("again: an unset setting Undo put back, replaced", w.due(25, STRATA_REWRITTEN) == WriteAgain.Why.REPLACED)
    check("again: an unset setting in place as SystemUI writes it",
        w.due(1025, "{$SRC:\"home_wallpaper\",$BOTH:\"1\",\"_applied_timestamp\":5}") == WriteAgain.Why.PALETTE)
}

/** ANAL-533: a seedless wallpaper colour that Undo puts back is written with the wallpaper's own seed. */
private fun seedlessWallpaper() {
    val vibrant = "{$SRC:\"home_wallpaper\",$STY:\"VIBRANT\"}"
    check("seedless: SystemUI's rewrite, Undo's restore", Plan.isSeedlessWallpaper(vibrant) &&
        Plan.isSeedlessWallpaper(STRATA_REWRITTEN))
    check("seedless: unset, and a style alone", Plan.isSeedlessWallpaper("{}") &&
        Plan.isSeedlessWallpaper("{$STY:\"SPRITZ\"}"))
    check("seedless: not with a seed, a preset, the lock screen's, or a from-wallpaper spec",
        !Plan.isSeedlessWallpaper(FOLIO_COLOUR) && !Plan.isSeedlessWallpaper("{$SRC:\"home_wallpaper\",$ACC:\"4B5BA8\"}") &&
            !Plan.isSeedlessWallpaper("{$SRC:\"preset\",$STY:\"SPRITZ\"}") &&
            !Plan.isSeedlessWallpaper("{$SRC:\"lock_wallpaper\",$STY:\"SPRITZ\"}") &&
            !Plan.isSeedlessWallpaper(Plan.wallpaperColourSpec(ColourStyle.VIBRANT)))
    val seeded = Plan.withWallpaperSeed(vibrant, 0xFFFBC9D3.toInt())
    check("seedless: written with the wallpaper's seed, the style kept", seeded ==
        Plan.colourSpec(0xFFFBC9D3.toInt(), ColourStyle.VIBRANT, fromWallpaper = true)) { seeded }
    check("seedless: the same look as before", Plan.sameColour(Plan.canonicalColour(vibrant), seeded))
    check("seedless: SystemUI's bookkeeping dropped", !Plan.withWallpaperSeed(STRATA_REWRITTEN, 0x112233)
        .contains("color_both") && !Plan.withWallpaperSeed(STRATA_REWRITTEN, 0x112233).contains("_applied_timestamp"))
    val unset = Plan.withWallpaperSeed("{}", 0xFF7580EA.toInt())
    check("seedless: unset still reads as Folio's and as the default", Plan.sameColour("{}", unset) &&
        Plan.isDefaultColour(unset) { 0xFF7580EA.toInt() }) { unset }
    val other = Plan.withWallpaperSeed("{$STY:\"SPRITZ\",\"android.theme.customization.font\":\"com.example.font\"}", 0x112233)
    check("seedless: other keys stay", other.contains("com.example.font") && other.contains("\"112233\"") &&
        other.contains("SPRITZ")) { other }
}

private fun applyAndUndo() {
    val r = Rig()
    val c = r.coordinator()
    val out = c.apply("bloom", BLOOM, previousThemeId = "folio")
    check("apply done", out is Outcome.Done) { "$out" }
    check("apply order", r.log.map { it.substringBefore(':') } ==
        listOf("wallpaper", "colour", "overlay", "launcher", "pointer")) { "${r.log}" }
    check("apply journal closed", r.store.read(RecordStore.JOURNAL) == null)
    val undo = c.undoRecord()
    check("apply undo record", undo != null && undo.entries.size == 5 && undo.previousThemeId == "folio")
    check("apply undo keeps the wallpaper", undo!!.entries[0].restore.startsWith("kept:"))
    check("apply last applied", c.last()?.themeId == "bloom")
    check("undo valid", c.undoValid())

    // Applying the same theme again changes nothing: every part is satisfied, the wallpaper by the last apply.
    r.log.clear()
    val again = c.apply("bloom", BLOOM)
    check("reapply writes nothing", again is Outcome.Done && (again as Outcome.Done).written.isEmpty() &&
        r.log.isEmpty()) { "${r.log}" }
    check("reapply keeps the undo", c.undoValid())

    // Undo brings every part back and leaves no Undo of its own.
    r.log.clear()
    val u = c.undo()
    check("undo done", u is Outcome.Done) { "$u" }
    check("undo values", r[PartId.WALLPAPER].value == "id=1" && r[PartId.COLOUR].value == "{}" &&
        r[PartId.OVERLAY].value == "none" && r[PartId.POINTER].value == "fill=0;outline=0;scale=1.00")
    check("undo order", r.log.map { it.substringBefore(':') } ==
        listOf("wallpaper", "colour", "overlay", "launcher", "pointer")) { "${r.log}" }
    check("undo leaves no record", c.undoRecord() == null)
    check("undo drops the kept wallpaper", r[PartId.WALLPAPER].dropped.any { it.startsWith("kept:") })
    check("undo last applied", c.last()?.themeId == "folio")
    check("no undo of an undo", c.undo() == Outcome.Stale)
}

private fun undoEnds() {
    // A change by hand ends Undo, and a stale record never overwrites it.
    val r = Rig()
    val c = r.coordinator()
    c.apply("bloom", BLOOM)
    r[PartId.WALLPAPER].value = "id=555"   // a wallpaper set in Wallpaper & style
    check("undo invalid after a change by hand", !c.undoValid())
    r.log.clear()
    check("undo refused", c.undo() == Outcome.Stale)
    check("undo refused writes nothing", r.log.isEmpty()) { "${r.log}" }
    check("undo record ended", c.undoRecord() == null)
    check("hand-set wallpaper kept", r[PartId.WALLPAPER].value == "id=555")

    // Another apply ends the first apply's Undo; its own Undo goes back to the look in between.
    val r2 = Rig()
    val c2 = r2.coordinator()
    c2.apply("bloom", BLOOM)
    val first = c2.undoRecord()!!
    c2.apply("strata", STRATA, previousThemeId = "bloom")
    val second = c2.undoRecord()!!
    check("second apply replaces undo", second.id != first.id && second.previousThemeId == "bloom")
    check("first undo's wallpaper dropped", r2[PartId.WALLPAPER].dropped.contains(first.entries[0].restore))
    c2.undo()
    check("undo after second apply is bloom", r2[PartId.LAUNCHER].value == BLOOM[PartId.LAUNCHER] &&
        r2[PartId.POINTER].value == BLOOM[PartId.POINTER])

    // A mode switch by hand ends the Undo of a theme that set the mode, and not of one that left it alone.
    val r3 = Rig()
    val c3 = r3.coordinator()
    c3.apply("bloom", BLOOM)
    r3[PartId.MODE].value = "night=2"
    check("auto theme's undo survives a mode switch", c3.undoValid())
    c3.apply("dark", BLOOM + (PartId.MODE to "night=1") + (PartId.POINTER to "fill=1;outline=0;scale=1.00"))
    r3[PartId.MODE].value = "night=2"
    check("light theme's undo ends at a mode switch", !c3.undoValid())
}

private fun pauseBefore() {
    // Debug builds only: a pause before a part, so a check can send Themes to the background before it (ANAL-533).
    val r = Rig()
    val c = r.coordinator()
    c.pauseBefore = PartId.WALLPAPER
    c.pauseMs = 3_000
    r.clock.onSleep = { ms -> if (ms == 3_000L) r.log.add("pause") }
    val out = c.apply("bloom", BLOOM)
    check("pause before the wallpaper part, then the write", out is Outcome.Done && r.log.take(2) ==
        listOf("pause", "wallpaper:builtin:bloom-light")) { "${r.log}" }
}

private fun dependency() {
    // Colour from the wallpaper is written whenever the wallpaper is, even if it reads the same beforehand.
    val r = Rig()
    val c = r.coordinator()
    val colour = r[PartId.COLOUR]
    colour.value = "{\"style\":\"VIBRANT\"}"
    val dep = object : Part by colour {
        override fun dependsOn(spec: String) = setOf(PartId.WALLPAPER)
    }
    val c2 = Coordinator(r.parts.values.map { if (it.id == PartId.COLOUR) dep else it }, r.store, r.clock)
    val out = c2.apply("bloom", BLOOM)
    check("colour follows the wallpaper", out is Outcome.Done && PartId.COLOUR in out.written) { "$out" }
    r.log.clear()
    val again = c2.apply("bloom", BLOOM)
    check("colour skipped when the wallpaper is", again is Outcome.Done && again.written.isEmpty()) { "${r.log}" }
}

private fun rollback() {
    // A part that fails after earlier parts applied rolls them back, read back part by part.
    val r = Rig()
    val c = r.coordinator()
    r[PartId.LAUNCHER].refuse = true
    val out = c.apply("bloom", BLOOM)
    check("rollback outcome", out is Outcome.Failed && out.failed == PartId.LAUNCHER && out.rolledBack) { "$out" }
    check("rollback order", r.log.map { it.substringBefore(':') } ==
        listOf("wallpaper", "colour", "overlay", "launcher", "overlay", "colour", "wallpaper")) { "${r.log}" }
    check("rollback values", r[PartId.WALLPAPER].value == "id=1" && r[PartId.COLOUR].value == "{}" &&
        r[PartId.OVERLAY].value == "none")
    check("rollback closes the journal", r.store.read(RecordStore.JOURNAL) == null)
    check("rollback leaves no undo", c.undoRecord() == null && c.last() == null)

    // Readback that never confirms is a failure too.
    val r2 = Rig()
    r2[PartId.OVERLAY].neverApplies = true
    val out2 = r2.coordinator().apply("bloom", BLOOM)
    check("readback timeout fails", out2 is Outcome.Failed && out2.failed == PartId.OVERLAY &&
        out2.reason.contains("5000")) { "$out2" }
    check("readback timeout waited 5 s", r2.clock.t >= 5_000)

    // A rollback step that fails leaves the journal open and says which part.
    val r3 = Rig()
    val c3 = r3.coordinator()
    c3.failAt = PartId.LAUNCHER
    r3[PartId.COLOUR].let { colour ->
        val orig = colour.value
        c3.apply("bloom", BLOOM.filterKeys { it != PartId.COLOUR } + (PartId.COLOUR to "{\"x\":1}"))
            .let { o -> check("injected failure rolled back", o is Outcome.Failed && o.rolledBack) { "$o" } }
        check("injected failure restored colour", colour.value == orig)
    }
    // The colour part refuses its rollback write.
    val r5 = Rig()
    var calls = 0
    val colour = r5[PartId.COLOUR]
    val orig = colour.value
    val wrapped = object : Part by colour {
        override fun write(spec: String): String {
            calls++
            if (calls > 1) throw IllegalStateException("refused on rollback")
            return colour.write(spec)
        }
    }
    val c6 = Coordinator(r5.parts.values.map { if (it.id == PartId.COLOUR) wrapped else it }, r5.store, r5.clock)
    c6.failAt = PartId.LAUNCHER
    val o6 = c6.apply("bloom", BLOOM)
    check("rollback failure reported", o6 is Outcome.Failed && !o6.rolledBack && o6.notRestored == listOf(
        PartId.COLOUR)) { "$o6" }
    check("rollback failure keeps the journal", r5.store.read(RecordStore.JOURNAL) != null)
    check("rollback failure still restored the rest", r5[PartId.WALLPAPER].value == "id=1" &&
        r5[PartId.OVERLAY].value == "none" && colour.value != orig)
}

private class Killed : Error("killed")

private fun recovery() {
    // Killed after the overlay: the next start puts back every part the apply wrote.
    val r = Rig()
    val c = r.coordinator()
    c.pauseAfter = PartId.OVERLAY
    c.pauseMs = 10_000
    r.clock.onSleep = { if (it == 10_000L) throw Killed() }
    try { c.apply("bloom", BLOOM, previousThemeId = "folio"); check("kill happened", false) } catch (k: Killed) { }
    check("journal left open by the kill", r.store.read(RecordStore.JOURNAL) != null)
    r.clock.onSleep = {}
    // Someone changes the pointer by hand before the next start: it isn't Themes's to undo.
    r[PartId.POINTER].value = "fill=2;outline=1;scale=2.00"
    val res = r.coordinator().recover()
    check("recovery result", res == mapOf(
        PartId.POINTER to Recovered.LEFT_CHANGED_ELSEWHERE,
        PartId.LAUNCHER to Recovered.ALREADY_BEFORE,
        PartId.OVERLAY to Recovered.RESTORED,
        PartId.COLOUR to Recovered.RESTORED,
        PartId.WALLPAPER to Recovered.RESTORED,
    )) { "$res" }
    check("recovery values", r[PartId.WALLPAPER].value == "id=1" && r[PartId.COLOUR].value == "{}" &&
        r[PartId.OVERLAY].value == "none" && r[PartId.POINTER].value == "fill=2;outline=1;scale=2.00")
    check("recovery closes the journal", r.store.read(RecordStore.JOURNAL) == null)
    check("recovery leaves no undo", r.coordinator().undoRecord() == null)
    check("nothing to recover twice", r.coordinator().recover() == null)

    // Killed inside a write whose result was never journalled: the wallpaper write is recognised as Themes's.
    val r2 = Rig()
    val c2 = r2.coordinator()
    val wall = r2[PartId.WALLPAPER]
    val dying = object : Part by wall {
        override fun write(spec: String): String { wall.write(spec); throw Killed() }
    }
    val c3 = Coordinator(r2.parts.values.map { if (it.id == PartId.WALLPAPER) dying else it }, r2.store, r2.clock)
    try { c3.apply("bloom", BLOOM) } catch (k: Killed) { }
    check("started write left a journal", r2.store.read(RecordStore.JOURNAL)?.let {
        Record.fromJson(it).entries[0].let { e -> e.started && e.after == null } } == true)
    val res2 = c2.recover()
    check("started write restored", res2?.get(PartId.WALLPAPER) == Recovered.RESTORED &&
        wall.value == "id=1") { "$res2 ${wall.value}" }
}

private fun renumbered() {
    // The platform gives a wallpaper put back from a kept copy a new id; the last applied look must take it.
    val r = Rig()
    val wall = r[PartId.WALLPAPER]
    val renumber = object : Part by wall {
        override fun write(spec: String): String {
            wall.write(spec)
            if (spec.startsWith("kept:")) wall.value = "id=${wall.nextId++}"
            return wall.value
        }
    }
    val parts = r.parts.values.map { if (it.id == PartId.WALLPAPER) renumber else it }
    val c = Coordinator(parts, r.store, r.clock)
    c.apply("folio", BLOOM)
    c.failAt = PartId.LAUNCHER
    c.apply("strata", STRATA)
    check("rollback notes the renumbered wallpaper", c.last()?.values?.get(PartId.WALLPAPER) == wall.value) {
        "${c.last()?.values?.get(PartId.WALLPAPER)} vs ${wall.value}"
    }
    c.failAt = null
    c.pauseAfter = PartId.OVERLAY
    c.pauseMs = 10_000
    r.clock.onSleep = { if (it == 10_000L) throw Killed() }
    try { c.apply("strata", STRATA) } catch (k: Killed) { }
    r.clock.onSleep = {}
    Coordinator(parts, r.store, r.clock).recover()
    check("recovery notes the renumbered wallpaper", c.last()?.values?.get(PartId.WALLPAPER) == wall.value) {
        "${c.last()?.values?.get(PartId.WALLPAPER)} vs ${wall.value}"
    }
}

/** A part of fields written one at a time, as the launcher, pointer and sound parts are. */
private class FieldPart(override val id: PartId, var value: String) : Part {
    override fun read() = value
    override fun fields(value: String) = Plan.fields(value)
    override fun write(spec: String): String {
        val cur = LinkedHashMap(Plan.fields(value))
        Plan.fields(spec).entries.forEachIndexed { i, (k, v) ->
            cur[k] = v
            value = compose(cur)
            if (i == 0) DebugHooks.inside(id)
        }
        return value
    }
}

/** A wallpaper whose ids say nothing about who set them; startedWrite compares pictures, as the platform part does. */
private class PictureWallpaper : Part {
    override val id = PartId.WALLPAPER
    var nextId = 11
    var current = 10
    val pictures = hashMapOf(10 to "before")
    override fun read() = "id=$current"
    override fun write(spec: String): String {
        current = nextId++
        pictures[current] = if (spec.startsWith("kept:")) spec.removePrefix("kept:") else spec.removePrefix("builtin:")
        return read()
    }
    fun setByHand(picture: String) { current = nextId++; pictures[current] = picture }
    override fun satisfies(current: String, spec: String) = false
    override fun startedWrite(current: String, before: String, spec: String) =
        current != before && pictures[current.removePrefix("id=").toInt()] == spec.removePrefix("builtin:")
    override fun keep(value: String, slot: String) = "kept:" + pictures.getValue(value.removePrefix("id=").toInt())
}

private fun insideParts() {
    DebugHooks.die = { throw Killed() }
    try {
        // Killed inside the launcher part, after its shape and before its style and names.
        val store = MemStore()
        val launcher = FieldPart(PartId.LAUNCHER, "shape=circle;style=default;names=1")
        val c = Coordinator(listOf(launcher), store, FakeClock())
        DebugHooks.dieInside = PartId.LAUNCHER
        try { c.apply("strata", mapOf(PartId.LAUNCHER to "shape=square;style=minimal;names=0")) } catch (k: Killed) { }
        DebugHooks.dieInside = null
        check("inside: the kill left a partial launcher", launcher.value == "shape=square;style=default;names=1") {
            launcher.value
        }
        val r = Coordinator(listOf(launcher), store, FakeClock()).recover()
        check("inside: recovery puts the written field back", r?.get(PartId.LAUNCHER) == Recovered.RESTORED_FIELDS &&
            launcher.value == "shape=circle;style=default;names=1") { "$r ${launcher.value}" }
        check("inside: journal closed", store.read(RecordStore.JOURNAL) == null)

        // The same, then a field the apply hadn't reached is changed by hand: it stays, the apply's field goes back.
        val store2 = MemStore()
        val pointer = FieldPart(PartId.POINTER, "fill=0;outline=0;scale=1.00")
        val c2 = Coordinator(listOf(pointer), store2, FakeClock())
        DebugHooks.dieInside = PartId.POINTER
        try { c2.apply("bloom", mapOf(PartId.POINTER to "fill=3;outline=1;scale=1.50")) } catch (k: Killed) { }
        DebugHooks.dieInside = null
        pointer.value = "fill=3;outline=0;scale=2.00"   // the scale set in Settings after the crash
        val r2 = Coordinator(listOf(pointer), store2, FakeClock()).recover()
        check("inside: a field changed since is left", r2?.get(PartId.POINTER) == Recovered.RESTORED_FIELDS &&
            pointer.value == "fill=0;outline=0;scale=2.00") { "$r2 ${pointer.value}" }

        // Wallpaper: Themes writes and dies before the journal records the id; then Wallpaper & style sets another.
        val store3 = MemStore()
        val wall = PictureWallpaper()
        val c3 = Coordinator(listOf(wall), store3, FakeClock())
        DebugHooks.dieAfterWrite = PartId.WALLPAPER
        try { c3.apply("bloom", mapOf(PartId.WALLPAPER to "builtin:bloom-light")) } catch (k: Killed) { }
        DebugHooks.dieAfterWrite = null
        check("wallpaper: Themes's write landed unrecorded", wall.current == 11 &&
            Record.fromJson(store3.read(RecordStore.JOURNAL)!!).entries[0].let { it.started && it.after == null })
        wall.setByHand("by-hand")   // id 12
        val r3 = Coordinator(listOf(wall), store3, FakeClock()).recover()
        check("wallpaper: a later one set by hand is left", r3?.get(PartId.WALLPAPER) == Recovered.LEFT_CHANGED_ELSEWHERE &&
            wall.current == 12) { "$r3 id=${wall.current}" }

        // Without the change by hand, the unrecorded write is recognised by its picture and put back.
        val store4 = MemStore()
        val wall4 = PictureWallpaper()
        val c4 = Coordinator(listOf(wall4), store4, FakeClock())
        DebugHooks.dieAfterWrite = PartId.WALLPAPER
        try { c4.apply("bloom", mapOf(PartId.WALLPAPER to "builtin:bloom-light")) } catch (k: Killed) { }
        DebugHooks.dieAfterWrite = null
        val r4 = Coordinator(listOf(wall4), store4, FakeClock()).recover()
        check("wallpaper: an unrecorded write of the theme's picture is put back",
            r4?.get(PartId.WALLPAPER) == Recovered.RESTORED && wall4.pictures[wall4.current] == "before") {
            "$r4 ${wall4.pictures[wall4.current]}"
        }
    } finally {
        DebugHooks.dieInside = null
        DebugHooks.dieAfterWrite = null
        DebugHooks.die = {}
    }
}

private fun previewSync() {
    // The preview is requested before the wallpaper's artwork (and so its seed) is known, and the artwork arrives
    // while the request is outstanding: once the preview is live it must be told the new seed.
    val sync = PreviewSync()
    val madeFrom = PreviewInputs("square", true, true, 0xFF1B6EF3.toInt(), 1, false)
    check("preview: nothing is told before it arrives", sync.update(madeFrom.copy(seed = 0xFFAABBCC.toInt())).isEmpty())
    val latest = madeFrom.copy(seed = 0xFFAABBCC.toInt())
    check("preview: the seed that arrived during the request is sent on arrival",
        sync.arrived(madeFrom, latest) == listOf("colour")) { "${sync.arrived(madeFrom, latest)}" }
    val s2 = PreviewSync()
    s2.arrived(madeFrom, latest)
    check("preview: nothing twice", s2.update(latest).isEmpty())
    check("preview: names", s2.update(latest.copy(names = false)) == listOf("names"))
    check("preview: shape and style", s2.update(latest.copy(names = false, shape = "arch", minimal = false)) ==
        listOf("shape", "style"))
    check("preview: dark is colour", s2.update(latest.copy(names = false, shape = "arch", minimal = false, dark = true)) ==
        listOf("colour"))
    val s3 = PreviewSync()
    check("preview: an arrival with the same draft tells nothing", s3.arrived(madeFrom, madeFrom).isEmpty())
    s3.released()
    check("preview: nothing after release", s3.update(latest).isEmpty())
}

private fun records() {
    val rec = Record("r", "bloom", "folio", false, listOf(
        dev.openbook.themes.engine.Entry(PartId.COLOUR, "{}", "{}", "{\"a\":\"b\"}", true, "{\"a\":\"b\"}")))
    check("record round trip", Record.fromJson(rec.toJson()) == rec)
    val a = Applied("tide", mapOf(PartId.MODE to "night=1"), mapOf(PartId.MODE to "night=1"))
    check("applied round trip", Applied.fromJson(a.toJson()) == a)
    check("record ignores unknown parts", runCatching {
        Record.fromJson(rec.toJson().replace("\"colour\"", "\"later\""))
    }.isFailure)
}

private fun builtIns() {
    check("four built-ins", BuiltIns.ALL.map { it.id } == listOf("folio", "bloom", "strata", "tide"))
    val f = BuiltIns.byId("folio")!!
    check("folio is today's look", f.colour.style == ColourStyle.TONAL_SPOT && f.colour.fromWallpaper &&
        f.colour.mode == Mode.AUTO && f.colour.contrast == null && f.icons.shape == Shapes.CIRCLE &&
        f.icons.style == IconStyle.DEFAULT && f.pointer == Pointer(0, 0, 1f))
    check("recipes differ in every part", BuiltIns.ALL.map { it.colour.style }.toSet().size == 4 &&
        BuiltIns.ALL.map { it.icons.shape }.toSet().size == 4 && BuiltIns.ALL.map { it.pointer.fill }.toSet().size == 4)
    check("all automatic", BuiltIns.ALL.all { it.colour.mode == Mode.AUTO })
}

fun main() {
    json(); codec(); pointer(); plan(); applyAndUndo(); undoEnds(); dependency(); pauseBefore(); rollback(); recovery(); renumbered(); insideParts(); previewSync(); records(); builtIns()
    println("themes engine: ${checks - failures}/$checks checks passed")
    if (failures > 0) kotlin.system.exitProcess(1)
}
