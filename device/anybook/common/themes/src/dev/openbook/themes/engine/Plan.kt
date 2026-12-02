// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The apply plan: a theme turned into one spec per part, in the platform's own terms. Nothing in a theme reaches the
// platform verbatim: the mask comes from the launcher's shape list and the font values from Themes's pairing list
// (docs/theme-engine.md §7). The spec formats here are the ones the platform parts read and write.
package dev.openbook.themes.engine

import dev.openbook.themes.model.ColourStyle
import dev.openbook.themes.model.IconStyle
import dev.openbook.themes.model.Json
import dev.openbook.themes.model.Mode
import dev.openbook.themes.model.Pairings
import dev.openbook.themes.model.Shapes
import dev.openbook.themes.model.Theme

/** What the plan needs from the device. The platform implements it; the tests fake it. */
interface PlanEnv {
    /** Whether the system is dark now: it picks the day or the night picture until ANAL-498. */
    val night: Boolean

    /** The path the launcher lists for a shape (its /shape_options), or null when it has none. */
    fun shapePath(shape: String): String?

    /** The spec of a sound set (the default ringtone, notification and alarm), or null when the image lacks it. */
    fun soundSpec(set: String): String?
}

class PlanException(val part: PartId, message: String) : Exception(message)

object Plan {
    // The theme setting's keys, as Wallpaper & style and SystemUI use them (ThemeOverlayApplier.java).
    const val KEY_SOURCE = "android.theme.customization.color_source"
    const val KEY_PALETTE = "android.theme.customization.system_palette"
    const val KEY_ACCENT = "android.theme.customization.accent_color"
    const val KEY_STYLE = "android.theme.customization.theme_style"
    const val KEY_BOTH = "android.theme.customization.color_both"
    const val KEY_INDEX = "android.theme.customization.color_index"
    const val KEY_TIMESTAMP = "_applied_timestamp"
    const val SOURCE_PRESET = "preset"
    const val SOURCE_HOME = "home_wallpaper"

    /** The four framework values of a pairing (docs/theme-engine.md §5). Standard is today's static overlay. */
    val PAIRING_FONTS = mapOf(
        Pairings.STANDARD to listOf("google-sans", "google-sans-medium", "google-sans-text", "google-sans-text-medium"),
    )

    /** The overlay spec when Themes's overlay is off: the static overlay's circle and Google Sans show. */
    const val OVERLAY_NONE = "none"

    fun targets(theme: Theme, env: PlanEnv): Map<PartId, String> {
        val problems = theme.problems()
        if (problems.isNotEmpty()) throw PlanException(PartId.WALLPAPER, "invalid theme: $problems")
        val out = LinkedHashMap<PartId, String>()
        val wallpaper = theme.wallpaper.forNight(env.night)
        out[PartId.WALLPAPER] = wallpaper.ref
        when (theme.colour.mode) {
            Mode.LIGHT -> out[PartId.MODE] = modeSpec(MODE_NIGHT_NO)
            Mode.DARK -> out[PartId.MODE] = modeSpec(MODE_NIGHT_YES)
            Mode.AUTO -> Unit // Automatic writes nothing: the person's own mode and schedule stay.
        }
        theme.colour.contrast?.let { out[PartId.CONTRAST] = contrastSpec(it) }
        out[PartId.COLOUR] = theme.colour.seed?.let { colourSpec(it, theme.colour.style, fromWallpaper = false) }
            ?: wallpaperColourSpec(theme.colour.style)
        out[PartId.OVERLAY] = overlaySpec(theme.icons.shape, theme.pairing, env)
        out[PartId.LAUNCHER] = launcherSpec(theme.icons.shape,
            if (theme.icons.style == IconStyle.MINIMAL) STYLE_MINIMAL else STYLE_DEFAULT, theme.icons.names)
        out[PartId.POINTER] = pointerSpec(theme.pointer.fill, theme.pointer.outline, theme.pointer.scale)
        env.soundSpec(theme.sound)?.let { out[PartId.SOUND] = it }
        return out
    }

    // UiModeManager.MODE_NIGHT_*
    const val MODE_NIGHT_AUTO = 0
    const val MODE_NIGHT_NO = 1
    const val MODE_NIGHT_YES = 2
    const val MODE_NIGHT_CUSTOM = 3

    fun modeSpec(mode: Int, customStart: Long? = null, customEnd: Long? = null) =
        if (mode == MODE_NIGHT_CUSTOM && customStart != null && customEnd != null) {
            "night=$mode;start=$customStart;end=$customEnd"
        } else {
            "night=$mode"
        }

    fun contrastSpec(level: Float) = "contrast=" + String.format(java.util.Locale.ROOT, "%.2f", level)

    /**
     * The theme setting, always with the seed explicit (§4.1): a preset seed with `preset`, or the wallpaper's seed
     * with `home_wallpaper`, which recolours at once and still lets a later wallpaper change take over (§3.1).
     */
    fun colourSpec(seed: Int, style: ColourStyle, fromWallpaper: Boolean): String {
        val hex = String.format("%06X", seed and 0xFFFFFF)
        return canonicalColour(Json.write(mapOf(
            KEY_SOURCE to if (fromWallpaper) SOURCE_HOME else SOURCE_PRESET,
            KEY_PALETTE to hex,
            KEY_ACCENT to hex,
            KEY_STYLE to style.platformName,
        )))
    }

    /**
     * Colour from the wallpaper being applied: the seed is the platform's own, read from WallpaperManager's colours
     * once the wallpaper is set, so SystemUI recognises it as the wallpaper's (isSeedColorSet) and keeps it. The
     * colour part resolves this spec when it writes, into [colourSpec] with `home_wallpaper`.
     */
    const val FROM_WALLPAPER = "from-wallpaper:"

    fun wallpaperColourSpec(style: ColourStyle) = FROM_WALLPAPER + style.platformName

    /** The setting as compared: SystemUI's bookkeeping keys dropped, keys sorted. Empty or broken is "{}". */
    fun canonicalColour(setting: String?): String {
        if (setting.isNullOrBlank()) return "{}"
        val m = runCatching { Json.obj(setting) }.getOrNull() ?: return "{}"
        val kept = m.filterKeys { it != KEY_TIMESTAMP && it != KEY_BOTH && it != KEY_INDEX }
            .mapValues { (_, v) -> v?.toString() }
        return Json.write(kept.toSortedMap())
    }

    /**
     * Two colour settings are the same look when they are equal, or when both follow the home wallpaper in one style
     * and one has no seed: SystemUI drops the seed when the wallpaper changes (§3.1), and the wallpaper part shows that
     * change; and an unset setting (a fresh install) is the wallpaper's colours in Tonal spot, which is Folio's.
     */
    fun sameColour(a: String, b: String): Boolean {
        if (a == b) return true
        val ma = runCatching { Json.obj(a) }.getOrNull() ?: return false
        val mb = runCatching { Json.obj(b) }.getOrNull() ?: return false
        // An unset source or style is SystemUI's default: the home wallpaper, Tonal spot (fetchThemeStyleFromSetting).
        fun source(m: Map<String, Any?>) = m[KEY_SOURCE] ?: SOURCE_HOME
        fun style(m: Map<String, Any?>) = m[KEY_STYLE] ?: ColourStyle.TONAL_SPOT.platformName
        if (source(ma) != SOURCE_HOME || source(mb) != SOURCE_HOME) return false
        if (style(ma) != style(mb)) return false
        return !ma.containsKey(KEY_PALETTE) || !mb.containsKey(KEY_PALETTE)
    }

    /**
     * Whether a colour setting gives SystemUI's default colours, which are Folio's: the home wallpaper in Tonal spot,
     * with no seed of its own or with the seed the wallpaper itself gives ([wallpaperSeed], read only for a setting that
     * names one). An unset setting is the default, and so is the same written out: SystemUI writes
     * `{color_source: home_wallpaper, theme_style: TONAL_SPOT}` while a user's setup is unfinished
     * (ThemeOverlayController, the hardware colour defaults), so systems set up on 0.1.0-preview.3 carry it. Any other
     * key is a choice made somewhere, and isn't the default.
     */
    fun isDefaultColour(setting: String?, wallpaperSeed: () -> Int?): Boolean {
        val m = runCatching { Json.obj(canonicalColour(setting)) }.getOrNull() ?: return false
        if (!m.keys.all { it == KEY_SOURCE || it == KEY_STYLE || it == KEY_PALETTE || it == KEY_ACCENT }) return false
        if ((m[KEY_SOURCE] ?: SOURCE_HOME) != SOURCE_HOME) return false
        if ((m[KEY_STYLE] ?: ColourStyle.TONAL_SPOT.platformName) != ColourStyle.TONAL_SPOT.platformName) return false
        val seeds = listOfNotNull(m[KEY_PALETTE], m[KEY_ACCENT]).map { it.toString() }
        if (seeds.isEmpty()) return true
        val hex = String.format("%06X", (wallpaperSeed() ?: return false) and 0xFFFFFF)
        return seeds.all { it.equals(hex, ignoreCase = true) }
    }

    /**
     * Whether [setting] is SystemUI's own rewrite after a wallpaper change in place of [written], a colour value Themes
     * just wrote (ANAL-533). SystemUI handles the change on its main thread (ThemeOverlayController.handleWallpaperColors):
     * it reads the setting, and when the seed it read isn't one of the new wallpaper's, writes back what it read with
     * the seed keys removed, the home wallpaper as source and `color_both` set. When it read before Themes's write and
     * wrote after it, its value replaces Themes's. A value with a seed, a preset, the lock screen's colours, one without
     * `color_both`, or one that reads as [written] isn't that rewrite.
     */
    fun isWallpaperRewrite(setting: String?, written: String): Boolean {
        if (setting.isNullOrBlank()) return false
        val m = runCatching { Json.obj(setting) }.getOrNull() ?: return false
        if (!m.containsKey(KEY_BOTH) || m[KEY_SOURCE] != SOURCE_HOME) return false
        if (m.containsKey(KEY_PALETTE) || m.containsKey(KEY_ACCENT)) return false
        return !sameColour(canonicalColour(setting), canonicalColour(written))
    }

    /**
     * Whether a colour value follows the home wallpaper without naming a seed: the home wallpaper as source, or none,
     * and no seed. SystemUI's rewrite after a wallpaper change leaves the setting so, and Undo or a rollback can put it
     * back. SystemUI then colours it from the wallpaper colours it last took, which lag while it defers a new
     * wallpaper's (ANAL-533).
     */
    fun isSeedlessWallpaper(value: String): Boolean {
        if (value.startsWith(FROM_WALLPAPER)) return false
        val m = runCatching { Json.obj(canonicalColour(value)) }.getOrNull() ?: return false
        return (m[KEY_SOURCE] ?: SOURCE_HOME) == SOURCE_HOME && !m.containsKey(KEY_PALETTE) && !m.containsKey(KEY_ACCENT)
    }

    /**
     * A seedless wallpaper colour ([isSeedlessWallpaper]) with [seed], the wallpaper's own as WallpaperManager reports it
     * now, written out: SystemUI recolours from an explicit seed at once, even while it defers the wallpaper's colours
     * (§3.1), and a colour write always has the seed explicit (§4.1). The style and every other key stay; it still
     * reads as the same look ([sameColour]) and, in Tonal spot, as the default ([isDefaultColour]).
     */
    fun withWallpaperSeed(value: String, seed: Int): String {
        val m = LinkedHashMap<String, Any?>(Json.obj(canonicalColour(value)))
        val hex = String.format("%06X", seed and 0xFFFFFF)
        m[KEY_SOURCE] = SOURCE_HOME
        m[KEY_PALETTE] = hex
        m[KEY_ACCENT] = hex
        return canonicalColour(Json.write(m))
    }

    /** The seed a colour spec names, or null. */
    fun seedOfSpec(spec: String): Int? =
        (runCatching { Json.obj(spec) }.getOrNull()?.get(KEY_PALETTE) as? String)
            ?.toIntOrNull(16)?.let { it or 0xFF000000.toInt() }

    fun styleOfSpec(spec: String): ColourStyle =
        if (spec.startsWith(FROM_WALLPAPER)) ColourStyle.of(spec.removePrefix(FROM_WALLPAPER)) ?: ColourStyle.TONAL_SPOT
        else ColourStyle.of(runCatching { Json.obj(spec) }.getOrNull()?.get(KEY_STYLE) as? String) ?: ColourStyle.TONAL_SPOT

    /**
     * Themes's overlay for this user: the mask and the four font values, or none when both are the system's own, so a
     * theme with today's look leaves the static overlay alone.
     */
    fun overlaySpec(shape: String, pairing: String, env: PlanEnv): String {
        val fonts = PAIRING_FONTS[pairing] ?: PAIRING_FONTS.getValue(Pairings.STANDARD)
        if (shape == Shapes.SYSTEM && fonts == PAIRING_FONTS[Pairings.STANDARD]) return OVERLAY_NONE
        val path = env.shapePath(shape) ?: throw PlanException(PartId.OVERLAY, "the launcher lists no $shape")
        return overlayOn(path, fonts)
    }

    fun overlayOn(mask: String, fonts: List<String>) = "on:" + Json.write(listOf(mask) + fonts)

    /** (mask, four fonts) of an overlay spec, or null for none. */
    @Suppress("UNCHECKED_CAST")
    fun overlayValues(spec: String): List<String>? =
        if (!spec.startsWith("on:")) null
        else (runCatching { Json.parse(spec.removePrefix("on:")) }.getOrNull() as? List<String>)?.takeIf { it.size == 5 }

    /** The launcher's choices. The circle is written as no pick, so the launcher follows the system mask. */
    /**
     * The launcher's icon style is its `/icon_theme` value: `default`, `minimal` or `pack:<package>` (an icon pack
     * chosen in Wallpaper & style). A theme writes `default` or `minimal`, which replaces a pack; Undo puts a pack
     * back by name.
     */
    const val STYLE_DEFAULT = "default"
    const val STYLE_MINIMAL = "minimal"

    fun launcherSpec(shape: String, style: String, names: Boolean) =
        "shape=$shape;style=$style;names=${if (names) 1 else 0}"

    fun pointerSpec(fill: Int, outline: Int, scale: Float) =
        "fill=$fill;outline=$outline;scale=" + String.format(java.util.Locale.ROOT, "%.2f", scale)

    /** `k=v;k=v` → map. */
    fun fields(spec: String): Map<String, String> =
        spec.split(';').mapNotNull { f -> f.indexOf('=').takeIf { it > 0 }?.let { f.substring(0, it) to f.substring(it + 1) } }
            .toMap()
}
