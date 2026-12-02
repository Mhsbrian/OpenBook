// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// When the colour part writes its value again while its readback waits (ANAL-533). Every apply and Undo changes the
// wallpaper, and SystemUI handles that change on its main thread while it handles a change of the theme setting on a
// background thread (ThemeOverlayController). Both race Themes's colour write:
//   - its rewrite of the setting after a wallpaper change (the old seed dropped) can be made from a value read before
//     Themes's write and land after it, replacing Themes's value (Plan.isWallpaperRewrite);
//   - its two re-evaluations can leave a palette that isn't the setting's, with Themes's value in place.
// Both end when SystemUI re-evaluates the setting once more, which a new write makes it do.
package dev.openbook.themes.engine

/**
 * The rule for one colour value [written] (canonical, as the part returned it) written at [since], on the part's clock.
 * Called only while the readback misses: [due] says whether to write again now, and why.
 */
class WriteAgain(val written: String, since: Long, private val settleMs: Long = SETTLE_MS, private val max: Int = MAX) {
    enum class Why {
        /** SystemUI's rewrite after the wallpaper change replaced Themes's value: write again at once. */
        REPLACED,

        /** Themes's value is in place, and the palette still isn't its own [settleMs] after the last write. */
        PALETTE,
    }

    private var last = since
    var count = 0
        private set

    /** [setting]: the raw setting now. Null: leave it, because it's applying, used up, or set elsewhere. */
    fun due(now: Long, setting: String?): Why? {
        if (count >= max) return null
        val why = when {
            Plan.sameColour(Plan.canonicalColour(setting), written) -> Why.PALETTE.takeIf { now - last >= settleMs }
            Plan.isWallpaperRewrite(setting, written) -> Why.REPLACED
            else -> null
        } ?: return null
        count++
        last = now
        return why
    }

    companion object {
        /**
         * A readback normally lands 60 to 260 ms after the write, and took up to 1.8 s on a swapping host (§3.1). A
         * second write that comes early only makes SystemUI apply the same palette again.
         */
        const val SETTLE_MS = 1_000L

        /** One for the rewrite and one for the palette, both of which can follow one wallpaper change. */
        const val MAX = 2
    }
}
