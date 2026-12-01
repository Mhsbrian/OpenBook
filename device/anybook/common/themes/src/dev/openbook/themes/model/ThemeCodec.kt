// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// A theme as JSON: the `theme.json` of docs/theme-engine.md §7, format 1, which is also how Themes stores the
// person's own themes. Unknown keys are ignored; a format newer than this one is refused. Every part is optional on
// read and takes the built-in default; a value outside its list is refused rather than guessed.
package dev.openbook.themes.model

object ThemeCodec {
    const val FORMAT = 1
    private val SEED = Regex("#[0-9A-Fa-f]{6}")

    fun write(t: Theme): String = Json.write(toMap(t))

    fun toMap(t: Theme): Map<String, Any?> = linkedMapOf(
        "format" to FORMAT,
        "id" to t.id,
        "name" to t.name,
        "colour" to linkedMapOf(
            "source" to if (t.colour.fromWallpaper) "wallpaper" else "seed",
            "seed" to t.colour.seed?.let { seedString(it) },
            "style" to t.colour.style.platformName,
            "mode" to t.colour.mode.name.lowercase(),
            "contrast" to t.colour.contrast?.toDouble(),
        ),
        "wallpaper" to linkedMapOf("light" to t.wallpaper.day.ref, "dark" to t.wallpaper.night.ref),
        "icons" to linkedMapOf(
            "shape" to t.icons.shape,
            "style" to if (t.icons.style == IconStyle.MINIMAL) "minimal" else "default",
            "names" to t.icons.names,
        ),
        "type" to linkedMapOf("pairing" to t.pairing),
        "pointer" to linkedMapOf(
            "fill" to t.pointer.fill,
            "outline" to t.pointer.outline,
            "scale" to t.pointer.scale.toDouble(),
        ),
        "sound" to linkedMapOf("set" to t.sound),
    )

    fun seedString(argb: Int) = String.format("#%06X", argb and 0xFFFFFF)

    fun parseSeed(s: String?): Int? =
        if (s != null && SEED.matches(s)) (0xFF000000.toInt() or s.substring(1).toInt(16)) else null

    /** Reads a theme. [builtIn] is never read from a file: only BuiltIns makes built-in themes. */
    fun read(text: String): Theme = fromMap(Json.obj(text))

    fun fromMap(map: Map<String, Any?>): Theme {
        val o = Obj(map)
        val format = o.int("format") ?: throw JsonException("no format")
        if (format > FORMAT) throw JsonException("format $format is newer than this OpenBook reads")
        if (format < 1) throw JsonException("bad format")
        val c = o.obj("colour")
        val source = c?.str("source") ?: "wallpaper"
        val seed = when (source) {
            "wallpaper" -> null
            "seed" -> parseSeed(c?.str("seed")) ?: throw JsonException("bad seed")
            else -> throw JsonException("bad colour source")
        }
        val style = c?.str("style")?.let { ColourStyle.of(it) ?: throw JsonException("bad style") }
            ?: ColourStyle.TONAL_SPOT
        val mode = when (c?.str("mode") ?: "auto") {
            "light" -> Mode.LIGHT
            "dark" -> Mode.DARK
            "auto" -> Mode.AUTO
            else -> throw JsonException("bad mode")
        }
        val contrast = c?.float("contrast")?.also { if (!Contrast.valid(it)) throw JsonException("bad contrast") }
        val w = o.obj("wallpaper")
        val day = w?.str("light") ?: WallpaperRef.builtin("folio-light").ref
        val night = w?.str("dark") ?: day
        if (!WallpaperRef.valid(day) || !WallpaperRef.valid(night)) throw JsonException("bad wallpaper")
        val i = o.obj("icons")
        val shape = i?.str("shape") ?: Shapes.CIRCLE
        if (shape !in Shapes.ALL) throw JsonException("bad shape")
        val iconStyle = when (i?.str("style") ?: "default") {
            "default" -> IconStyle.DEFAULT
            "minimal" -> IconStyle.MINIMAL
            else -> throw JsonException("bad icon style")
        }
        val p = o.obj("pointer")
        val pointer = Pointer(
            p?.int("fill") ?: Pointer.FILL_BLACK,
            p?.int("outline") ?: Pointer.OUTLINE_WHITE,
            p?.float("scale") ?: 1f,
        )
        if (!pointer.offered) throw JsonException("pointer not offered")
        val pairing = o.obj("type")?.str("pairing")?.takeIf { it in Pairings.ALL } ?: Pairings.STANDARD
        val sound = o.obj("sound")?.str("set")?.takeIf { it in SoundSets.ALL } ?: SoundSets.OPENBOOK
        val name = o.str("name")?.trim()?.takeIf { it.isNotEmpty() && it.length <= 256 }
            ?: throw JsonException("bad name")
        return Theme(
            id = o.str("id") ?: "",
            name = name,
            builtIn = false,
            colour = Colour(seed, style, mode, contrast),
            wallpaper = Wallpaper(WallpaperRef(day), WallpaperRef(night)),
            icons = Icons(shape, iconStyle, i?.bool("names") ?: true),
            pairing = pairing,
            pointer = pointer,
            sound = sound,
        )
    }
}
