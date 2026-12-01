// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The theme model (docs/theme-engine.md §1, §7). A theme stores choices, never platform state: a shape key and not a
// path, a pairing's name and not font family strings. No Android types here, so the host unit tests cover it.
package dev.openbook.themes.model

/** The seven styles the platform allows system-wide (ThemeOverlayController.fetchThemeStyleFromSetting). */
enum class ColourStyle(val platformName: String) {
    TONAL_SPOT("TONAL_SPOT"),
    VIBRANT("VIBRANT"),
    EXPRESSIVE("EXPRESSIVE"),
    SPRITZ("SPRITZ"),
    RAINBOW("RAINBOW"),
    FRUIT_SALAD("FRUIT_SALAD"),
    MONOCHROMATIC("MONOCHROMATIC");

    companion object {
        fun of(name: String?): ColourStyle? = entries.firstOrNull { it.platformName == name }
    }
}

/** Light, Dark or Automatic. Automatic writes nothing: the person's own mode and schedule stay. */
enum class Mode { LIGHT, DARK, AUTO }

/** Contrast levels the editor offers (the system's Default, Medium and High). */
object Contrast {
    const val DEFAULT = 0f
    const val MEDIUM = 0.5f
    const val HIGH = 1f
    fun valid(v: Float) = v >= -1f && v <= 1f
}

/**
 * Colour: from the wallpaper (seed null) or a chosen seed, a style, light/dark/automatic, and contrast. A null
 * contrast leaves the person's contrast as it is, as the built-in themes do.
 */
data class Colour(
    val seed: Int?,
    val style: ColourStyle,
    val mode: Mode = Mode.AUTO,
    val contrast: Float? = null,
) {
    val fromWallpaper get() = seed == null
}

/**
 * A wallpaper reference: `builtin:<name>` (one of OpenBook's eight, by its asset name such as `folio-light`) or
 * `image:<sha256>` (a picture the person chose, kept in Themes's storage).
 */
@JvmInline
value class WallpaperRef(val ref: String) {
    val isBuiltin get() = ref.startsWith(BUILTIN)
    val builtinName get() = if (isBuiltin) ref.removePrefix(BUILTIN) else null
    val imageHash get() = if (ref.startsWith(IMAGE)) ref.removePrefix(IMAGE) else null

    companion object {
        const val BUILTIN = "builtin:"
        const val IMAGE = "image:"
        private val NAME = Regex("[a-z]+-(light|dark)")
        private val HASH = Regex("[0-9a-f]{64}")
        fun builtin(name: String) = WallpaperRef(BUILTIN + name)
        fun valid(ref: String) =
            (ref.startsWith(BUILTIN) && NAME.matches(ref.removePrefix(BUILTIN))) ||
                (ref.startsWith(IMAGE) && HASH.matches(ref.removePrefix(IMAGE)))
    }
}

/**
 * A day and a night picture. Until ANAL-498, the one that matches light or dark at the moment of Apply is set; the
 * wallpaper doesn't follow a later switch (docs/themes-design.md §5.2, the fallback).
 */
data class Wallpaper(val day: WallpaperRef, val night: WallpaperRef = day) {
    fun forNight(night: Boolean) = if (night) this.night else day
}

enum class IconStyle { DEFAULT, MINIMAL }

/** The launcher's five shapes (ShapesProvider.kt). */
object Shapes {
    const val CIRCLE = "circle"
    const val SQUARE = "square"
    const val FOUR_SIDED_COOKIE = "four_sided_cookie"
    const val SEVEN_SIDED_COOKIE = "seven_sided_cookie"
    const val ARCH = "arch"
    val ALL = listOf(CIRCLE, SQUARE, FOUR_SIDED_COOKIE, SEVEN_SIDED_COOKIE, ARCH)
    /** The system's own shape: the static overlay's circle. A theme with it writes no mask. */
    const val SYSTEM = CIRCLE
}

data class Icons(val shape: String = Shapes.CIRCLE, val style: IconStyle = IconStyle.DEFAULT, val names: Boolean = true)

/** Font pairings. Only Standard until ANAL-491; a theme names one, and an unknown name falls back to Standard. */
object Pairings {
    const val STANDARD = "standard"
    val ALL = listOf(STANDARD)
}

/**
 * Pointer: one of AOSP's six fills (PointerIcon.POINTER_ICON_VECTOR_STYLE_FILL_*), a white or a black outline, never
 * the fill's own tone, and a size from 1× to 2.5× (docs/themes-design.md §5.5).
 */
data class Pointer(val fill: Int = FILL_BLACK, val outline: Int = OUTLINE_WHITE, val scale: Float = 1f) {
    val offered get() = offered(fill, outline) && scale in MIN_SCALE..MAX_SCALE

    companion object {
        const val FILL_BLACK = 0
        const val FILL_GREEN = 1
        const val FILL_RED = 2
        const val FILL_PINK = 3
        const val FILL_BLUE = 4
        const val FILL_PURPLE = 5
        val FILLS = FILL_BLACK..FILL_PURPLE
        const val OUTLINE_WHITE = 0
        const val OUTLINE_BLACK = 1
        /** Set only in Accessibility settings; a theme never offers it. */
        const val OUTLINE_NONE = 2
        const val MIN_SCALE = 1f
        const val MAX_SCALE = 2.5f

        /** The one rule every setter checks: two tones, so the pointer shows on any wallpaper. */
        fun offered(fill: Int, outline: Int) =
            fill in FILLS && (outline == OUTLINE_WHITE || (outline == OUTLINE_BLACK && fill != FILL_BLACK))

        /**
         * What a look set elsewhere becomes when it is saved as a theme: the fill stays, and a pointer with no
         * outline or black on black takes the white outline. `changed` says whether Save altered it.
         */
        fun forSave(fill: Int, outline: Int, scale: Float): Pair<Pointer, Boolean> {
            val f = fill.coerceIn(FILLS)
            val s = scale.coerceIn(MIN_SCALE, MAX_SCALE)
            val o = if (offered(f, outline)) outline else OUTLINE_WHITE
            return Pointer(f, o, s) to (o != outline || f != fill || s != scale)
        }
    }
}

/** The sound set. The image has one set of its own: OpenBook's (assets/sounds, branding.mk). */
object SoundSets {
    const val OPENBOOK = "openbook"
    val ALL = listOf(OPENBOOK)
}

data class Theme(
    val id: String,
    val name: String,
    val builtIn: Boolean,
    val colour: Colour,
    val wallpaper: Wallpaper,
    val icons: Icons,
    val pairing: String = Pairings.STANDARD,
    val pointer: Pointer = Pointer(),
    val sound: String = SoundSets.OPENBOOK,
) {
    /** Everything but identity: two themes with the same look draw and apply the same. */
    fun look() = copy(id = "", name = "", builtIn = false)

    /** Problems that keep this theme from being saved or applied; empty when it is valid. */
    fun problems(): List<String> = buildList {
        if (name.isBlank() || name.length > 256) add("name")
        if (!WallpaperRef.valid(wallpaper.day.ref)) add("wallpaper.day")
        if (!WallpaperRef.valid(wallpaper.night.ref)) add("wallpaper.night")
        if (icons.shape !in Shapes.ALL) add("icons.shape")
        if (!pointer.offered) add("pointer")
        colour.contrast?.let { if (!Contrast.valid(it)) add("colour.contrast") }
        if (pairing !in Pairings.ALL) add("type.pairing")
        if (sound !in SoundSets.ALL) add("sound.set")
    }
}
