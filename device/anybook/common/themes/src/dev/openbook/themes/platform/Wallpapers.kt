// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// OpenBook's eight wallpapers live in the partner customization package (AnyBookDesktopPartnerCustomization), which
// Wallpaper & style reads too; Themes opens them from there rather than carrying a second copy. A picture the person
// chose is kept in Themes's storage by its SHA-256.
package dev.openbook.themes.platform

import android.app.WallpaperColors
import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import com.android.systemui.monet.ColorScheme
import dev.openbook.themes.model.WallpaperRef
import java.io.File
import java.io.FileInputStream
import java.io.InputStream
import java.util.concurrent.ConcurrentHashMap

class Wallpapers(private val context: Context, private val store: Store) {
    private val partner by lazy {
        runCatching { context.createPackageContext(PARTNER, 0).resources }.getOrNull()
    }
    private val thumbs = ConcurrentHashMap<String, Bitmap>()
    private val seeds = ConcurrentHashMap<String, Int>()

    /** The bytes of a wallpaper spec: `builtin:`, `image:` or `file:`. */
    fun open(spec: String): InputStream = when {
        spec.startsWith(WallpaperRef.BUILTIN) -> {
            val res = partner ?: error("the partner package is missing")
            val id = res.getIdentifier(resName(spec.removePrefix(WallpaperRef.BUILTIN)), "drawable", PARTNER)
            if (id == 0) error("no wallpaper ${spec.removePrefix(WallpaperRef.BUILTIN)}")
            res.openRawResource(id)
        }
        spec.startsWith(WallpaperRef.IMAGE) ->
            FileInputStream(store.image(spec.removePrefix(WallpaperRef.IMAGE)) ?: error("picture missing"))
        spec.startsWith("file:") -> FileInputStream(File(spec.removePrefix("file:")))
        else -> error("bad wallpaper $spec")
    }

    /** A small picture of a wallpaper for desks, at most [maxWidth] px wide. */
    fun thumbnail(ref: WallpaperRef, maxWidth: Int = 720): Bitmap? = thumbs[ref.ref + maxWidth] ?: runCatching {
        val bytes = open(ref.ref).use { it.readBytes() }
        val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, bounds)
        var sample = 1
        while (bounds.outWidth / (sample * 2) >= maxWidth) sample *= 2
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, BitmapFactory.Options().apply { inSampleSize = sample })
    }.getOrNull()?.also { thumbs[ref.ref + maxWidth] = it }

    /**
     * The seed a wallpaper predicts, with the platform's own code (WallpaperColors, ColorScheme). It colours desks
     * before Apply; the apply itself reads the seed WallpaperManager reports for the wallpaper it set.
     */
    fun seed(ref: WallpaperRef): Int = seeds[ref.ref] ?: (thumbnail(ref, 360)?.let { bm ->
        ColorScheme.getSeedColors(WallpaperColors.fromBitmap(bm)).firstOrNull()
    } ?: GOOGLE_BLUE).also { seeds[ref.ref] = it }

    companion object {
        const val PARTNER = "dev.anybook.desktop.partner"
        /** The image's default wallpaper: Folio, light (the framework overlay's default_wallpaper). */
        const val IMAGE_DEFAULT = "builtin:folio-light"
        const val GOOGLE_BLUE = 0xFF1B6EF3.toInt()
        val BUILTIN = listOf("folio", "bloom", "strata", "tide")

        fun resName(name: String) = "openbook_" + name.replace('-', '_')
    }
}
