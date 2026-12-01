// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// OpenBook Themes's one window. Ways in: the launcher (Themes), Settings › Display, the desktop's menu and Wallpaper &
// style's themes entry. An intent may name a theme (`theme_id`, as Wallpaper & style's chip passes one): it opens in
// the editor, and nothing is applied until Apply.
package dev.openbook.themes.app

import android.content.Intent
import android.graphics.BitmapFactory
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import dev.openbook.themes.model.Wallpaper
import dev.openbook.themes.model.WallpaperRef
import dev.openbook.themes.ui.ThemesRoot
import dev.openbook.themes.ui.ThemesTheme

class ThemesActivity : ComponentActivity() {
    private val model by lazy { ThemesModel.of(this) }

    private val pick = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri: Uri? ->
        uri ?: return@registerForActivityResult
        model.engine.worker.execute {
            val ref = readPicture(uri) ?: return@execute
            runOnUiThread { model.edit { it.copy(wallpaper = Wallpaper(ref)) } }
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent { ThemesTheme { ThemesRoot(model) { pick.launch(arrayOf("image/jpeg", "image/png", "image/webp")) } } }
        handle(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        handle(intent)
    }

    override fun onResume() {
        super.onResume()
        model.refresh()
    }

    private fun handle(intent: Intent?) {
        val id = intent?.getStringExtra(EXTRA_THEME_ID) ?: return
        model.refresh { model.byId(id)?.let { model.open(it) } }
    }

    /** A picture the person chose: by its content a JPEG, PNG or WebP, at most 24 MiB and 8192 px a side (§7). */
    private fun readPicture(uri: Uri): WallpaperRef? = runCatching {
        val bytes = contentResolver.openInputStream(uri)?.use { input ->
            val buf = input.readNBytes(MAX_BYTES + 1)
            if (buf.size > MAX_BYTES) null else buf
        } ?: return null
        val o = BitmapFactory.Options().apply { inJustDecodeBounds = true }
        BitmapFactory.decodeByteArray(bytes, 0, bytes.size, o)
        if (o.outWidth <= 0 || o.outHeight <= 0 || o.outWidth > 8192 || o.outHeight > 8192) return null
        if (o.outMimeType !in setOf("image/jpeg", "image/png", "image/webp")) return null
        WallpaperRef(WallpaperRef.IMAGE + model.engine.store.addImage(bytes))
    }.getOrNull()

    companion object {
        const val EXTRA_THEME_ID = "theme_id"
        private const val MAX_BYTES = 24 * 1024 * 1024
    }
}
