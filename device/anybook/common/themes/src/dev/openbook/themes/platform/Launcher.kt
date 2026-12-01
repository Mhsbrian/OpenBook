// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// OpenBook Launcher's provider (com.android.launcher3.grid_control), as Wallpaper & style uses it, plus the paths
// OpenBook added for Themes: /pinned_apps, and a preview request that carries the shape and the icon style
// (docs/theme-engine.md §6.1, §8). Themes holds BIND_WALLPAPER, which the provider asks of every caller.
package dev.openbook.themes.platform

import android.content.ComponentName
import android.content.ContentValues
import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import android.os.Bundle
import android.os.IBinder
import android.os.Message
import android.os.Messenger

class Launcher(private val context: Context) {
    private val cr get() = context.contentResolver

    data class Shape(val key: String, val title: String, val path: String, val current: Boolean)

    fun shapes(): List<Shape> = cr.query(uri("/shape_options"), null, null, null, null)?.use { c ->
        val key = c.getColumnIndexOrThrow("shape_key")
        val title = c.getColumnIndex("shape_title")
        val path = c.getColumnIndexOrThrow("path")
        val def = c.getColumnIndexOrThrow("is_default")
        buildList {
            while (c.moveToNext()) {
                add(Shape(c.getString(key), if (title >= 0) c.getString(title) ?: "" else "", c.getString(path),
                    c.getString(def).let { it == "1" || it == "true" }))
            }
        }
    } ?: emptyList()

    fun shape(): String? = shapes().firstOrNull { it.current }?.key

    fun minimal(): Boolean = bool("/icon_themed") ?: false

    /** The icon style, `default`, `minimal` or `pack:<package>`; null when the launcher has no /icon_theme. */
    fun iconTheme(): String? = runCatching {
        cr.query(uri("/icon_theme"), null, null, null, null)?.use { c ->
            if (c.moveToFirst()) c.getString(c.getColumnIndexOrThrow("value")) else null
        }
    }.getOrNull()

    fun setIconTheme(value: String) = update("/icon_theme", ContentValues().apply { put("value", value) })

    /** Names on the desktop; true when the launcher doesn't offer the switch. */
    fun names(): Boolean = bool("/workspace_items_label_hidden")?.not() ?: true

    fun setShape(key: String) = update("/shape", ContentValues().apply { put("shape_key", key) })

    fun setMinimal(on: Boolean) = update("/icon_themed", ContentValues().apply { put("boolean_value", on) })

    fun setNames(on: Boolean) =
        update("/workspace_items_label_hidden", ContentValues().apply { put("boolean_value", !on) })

    /** The taskbar's pinned apps in order, or empty when the launcher has no /pinned_apps. */
    fun pinnedApps(): List<ComponentName> = runCatching {
        cr.query(uri("/pinned_apps"), null, null, null, null)?.use { c ->
            val comp = c.getColumnIndexOrThrow("component")
            buildList { while (c.moveToNext()) ComponentName.unflattenFromString(c.getString(comp))?.let { add(it) } }
        }
    }.getOrNull().orEmpty()

    private fun bool(path: String): Boolean? = runCatching {
        cr.query(uri(path), null, null, null, null)?.use { c -> if (c.moveToFirst()) c.getInt(0) == 1 else null }
    }.getOrNull()

    private fun update(path: String, v: ContentValues): Boolean = cr.update(uri(path), v, null, null) == 1

    // ----- previews -----

    /** A request for one desk's layer 2: the desktop's own items, without the launcher's bottom row. */
    fun previewRequest(
        hostToken: IBinder?,
        width: Int,
        height: Int,
        displayId: Int,
        seed: Int,
        style: Int,
        dark: Boolean,
        shape: String,
        minimal: Boolean,
        names: Boolean,
    ) = Bundle().apply {
        putBinder("host_token", hostToken)
        putInt("width", width)
        putInt("height", height)
        putInt("display_id", displayId)
        putIntArray("seed_color_list", intArrayOf(seed))
        putInt("theme_style", style)
        putBoolean("use_dark_mode", dark)
        putBoolean("hide_bottom_row", true)
        putBoolean("workspace_items_label_hidden", !names)
        putString("shape_key", if (shape == dev.openbook.themes.model.Shapes.SYSTEM) "" else shape)
        putBoolean("icon_themed", minimal)
    }

    class Live(val surfacePackage: android.view.SurfaceControlViewHost.SurfacePackage, private val callback: Messenger?) {
        fun send(what: Int, data: Bundle) {
            runCatching { callback?.send(Message.obtain().apply { this.what = what; setData(data) }) }
        }

        fun shape(key: String) = send(MSG_COMMAND, Bundle().apply {
            putString("update_method", "/shape")
            putString("shape_key", if (key == dev.openbook.themes.model.Shapes.SYSTEM) "" else key)
        })

        fun minimal(on: Boolean) = send(MSG_COMMAND, Bundle().apply {
            putString("update_method", "/icon_themed")
            putBoolean("boolean_value", on)
            // OpenBook Launcher's named style: Default and Minimal replace an icon pack in the preview too.
            putString("openbook_icon_style", if (on) "minimal" else "default")
        })

        fun colour(seed: Int, style: Int, dark: Boolean) = send(MSG_COLOR, Bundle().apply {
            putIntArray("seed_color_list", intArrayOf(seed))
            putInt("theme_style", style)
            putBoolean("use_dark_mode", dark)
        })

        fun names(on: Boolean) = send(MSG_COMMAND, Bundle().apply {
            putString("update_method", "/set_workspace_items_label_hidden")
            putBoolean("boolean_value", !on)
        })

        /** An unknown message makes the launcher destroy this preview (PreviewLifecycleObserver). */
        fun release() = send(MSG_RELEASE, Bundle())
    }

    fun livePreview(request: Bundle): Live? = runCatching {
        val r = cr.call(AUTHORITY, "get_preview", null, request) ?: return null
        val pkg = r.getParcelable("surface_package", android.view.SurfaceControlViewHost.SurfacePackage::class.java)
            ?: return null
        Live(pkg, r.getParcelable("callback", Message::class.java)?.replyTo)
    }.getOrNull()

    fun previewBitmap(request: Bundle): Bitmap? = runCatching {
        cr.call(AUTHORITY, "get_preview_bitmap", null, request)?.getParcelable("image", Bitmap::class.java)
    }.getOrNull()

    private fun uri(path: String) = Uri.parse("content://$AUTH$path")

    companion object {
        const val AUTH = "com.android.launcher3.grid_control"
        val AUTHORITY: Uri = Uri.parse("content://$AUTH")
        private const val MSG_COLOR = 856
        private const val MSG_COMMAND = 512
        private const val MSG_RELEASE = 0x0B0B
    }
}
