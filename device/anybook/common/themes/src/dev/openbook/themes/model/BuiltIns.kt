// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The four built-in themes (docs/themes-design.md §10). All four: colour from the wallpaper, Automatic light and dark
// (applying one never flips dark theme), the person's contrast left alone, names on, the white pointer outline at 1×,
// OpenBook's sounds, and the Standard pairing until ANAL-491. Folio is exactly today's OpenBook.
package dev.openbook.themes.model

object BuiltIns {
    const val FOLIO = "folio"
    const val BLOOM = "bloom"
    const val STRATA = "strata"
    const val TIDE = "tide"

    /** The pairing each recipe names once ANAL-491 lands; until then every built-in uses Standard. */
    val PAIRING_LATER = mapOf(FOLIO to "standard", BLOOM to "bookish", STRATA to "narrow", TIDE to "rounded")

    private fun theme(id: String, name: String, style: ColourStyle, shape: String, icons: IconStyle, fill: Int) =
        Theme(
            id = id,
            name = name,
            builtIn = true,
            colour = Colour(seed = null, style = style, mode = Mode.AUTO, contrast = null),
            wallpaper = Wallpaper(WallpaperRef.builtin("$id-light"), WallpaperRef.builtin("$id-dark")),
            icons = Icons(shape = shape, style = icons, names = true),
            pairing = Pairings.STANDARD,
            pointer = Pointer(fill = fill, outline = Pointer.OUTLINE_WHITE, scale = 1f),
            sound = SoundSets.OPENBOOK,
        )

    val ALL: List<Theme> = listOf(
        theme(FOLIO, "Folio", ColourStyle.TONAL_SPOT, Shapes.CIRCLE, IconStyle.DEFAULT, Pointer.FILL_BLACK),
        theme(BLOOM, "Bloom", ColourStyle.VIBRANT, Shapes.SEVEN_SIDED_COOKIE, IconStyle.DEFAULT, Pointer.FILL_PINK),
        theme(STRATA, "Strata", ColourStyle.SPRITZ, Shapes.SQUARE, IconStyle.MINIMAL, Pointer.FILL_PURPLE),
        theme(TIDE, "Tide", ColourStyle.EXPRESSIVE, Shapes.ARCH, IconStyle.MINIMAL, Pointer.FILL_BLUE),
    )

    fun byId(id: String) = ALL.firstOrNull { it.id == id }
}
