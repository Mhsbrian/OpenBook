// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The desk in miniature (docs/themes-design.md §3): five layers, back to front.
//   1. the wallpaper ............................ Themes
//   2. the desktop's own items .................. the launcher: the live preview in the editor (get_preview), a saved
//                                                 picture for a card (get_preview_bitmap), both without its bottom row
//   3. a window, its header in the theme's type . Themes
//   4. the glass taskbar with the pinned apps ... Themes, from the launcher's /pinned_apps, in the theme's shape and style
//   5. the pointer .............................. Themes, from OpenBook's pointer vector
// Colours come from the platform's own palette code (monet's ColorScheme) for the theme's seed, style and light or
// dark, so a desk, a proposal and the readback after an apply are one computation (docs/theme-engine.md §4.8).
package dev.openbook.themes.ui

import android.content.ComponentName
import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.PixelFormat
import android.graphics.PorterDuff
import android.graphics.PorterDuffColorFilter
import android.graphics.Rect
import android.graphics.RectF
import android.graphics.drawable.AdaptiveIconDrawable
import android.os.Binder
import android.util.PathParser
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.widget.FrameLayout
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.produceState
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.drawscope.DrawScope
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.drawIntoCanvas
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.nativeCanvas
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.drawText
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.rememberTextMeasurer
import androidx.compose.ui.unit.sp
import androidx.compose.ui.viewinterop.AndroidView
import com.android.systemui.monet.ColorScheme
import com.google.ux.material.libmonet.dynamiccolor.MaterialDynamicColors
import dev.openbook.themes.app.ThemesModel
import dev.openbook.themes.model.IconStyle
import dev.openbook.themes.model.Pointer
import dev.openbook.themes.model.Theme
import dev.openbook.themes.platform.ColourPart
import dev.openbook.themes.platform.Launcher
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File
import java.security.MessageDigest

/** The roles a desk is drawn in. */
data class DeskColours(
    val primary: Int,
    val onPrimary: Int,
    val surface: Int,
    val surfaceContainer: Int,
    val surfaceContainerHigh: Int,
    val onSurface: Int,
    val onSurfaceVariant: Int,
    val minimalBg: Int,
    val minimalFg: Int,
)

/** Everything a desk needs that isn't the theme: pictures, icons, colours. Built off the main thread. */
class DeskArt(
    val seed: Int,
    val wallpaper: Bitmap?,
    val colours: DeskColours,
    val icons: List<Bitmap>,
    val headerIcon: Bitmap?,
    val appName: String,
    val maskPath: android.graphics.Path,
)

object DeskPainter {
    val FILLS = intArrayOf(0xFF000000.toInt(), 0xFF1AA64A.toInt(), 0xFFF55E57.toInt(), 0xFFF94AAB.toInt(),
        0xFF009DC9.toInt(), 0xFFAD72FF.toInt())

    // OpenBook's arrow (assets/pointer/drawable/pointer_arrow_vector.xml), on a 24-unit viewport.
    private const val ARROW = "M4.33 4.07 Q4.33 3.07 5.02 3.79 L14.27 13.47 Q15.03 14.27 13.93 14.3 L12.77 14.32 " +
        "Q10.93 14.37 9.62 14.64 L8.91 14.79 Q8.03 14.97 7.36 15.57 L5.15 17.54 Q4.33 18.27 4.33 17.17 L4.33 4.07 Z"
    val arrow: android.graphics.Path by lazy { PathParser.createPathFromPathData(ARROW) }

    fun colours(theme: Theme, seed: Int, dark: Boolean): DeskColours {
        val scheme = ColorScheme(seed, dark, ColourPart.styleInt(theme.colour.style.platformName),
            (theme.colour.contrast ?: 0f).toDouble())
        val m = scheme.materialScheme
        val d = MaterialDynamicColors()
        val light = ColorScheme(seed, false, ColourPart.styleInt(theme.colour.style.platformName))
        // Minimal icons: system_accent1_700 on accent1_100 in light, accent1_200 on accent2_800 in dark
        // (iconloaderlib values-v31 / values-night-v31).
        return DeskColours(
            primary = d.primary().getArgb(m),
            onPrimary = d.onPrimary().getArgb(m),
            surface = d.surface().getArgb(m),
            surfaceContainer = d.surfaceContainer().getArgb(m),
            surfaceContainerHigh = d.surfaceContainerHigh().getArgb(m),
            onSurface = d.onSurface().getArgb(m),
            onSurfaceVariant = d.onSurfaceVariant().getArgb(m),
            minimalBg = if (dark) light.accent2.s800 else light.accent1.s100,
            minimalFg = if (dark) light.accent1.s200 else light.accent1.s700,
        )
    }

    fun mask(path: String?): android.graphics.Path =
        runCatching { PathParser.createPathFromPathData(path ?: CIRCLE) }.getOrNull()
            ?: PathParser.createPathFromPathData(CIRCLE)

    private const val CIRCLE = "M50,0 A50,50 0 1,1 50,100 A50,50 0 1,1 50,0 Z"

    /** An app's icon as the theme draws it: its own art or Minimal, in the theme's shape (§3, `?stage=2`). */
    fun icon(context: Context, component: ComponentName?, mask: android.graphics.Path, minimal: Boolean,
             c: DeskColours, size: Int): Bitmap {
        val bm = Bitmap.createBitmap(size, size, Bitmap.Config.ARGB_8888)
        val canvas = Canvas(bm)
        val clip = android.graphics.Path(mask).apply {
            transform(android.graphics.Matrix().apply { setScale(size / 100f, size / 100f) })
        }
        val d = component?.let { runCatching { context.packageManager.getActivityIcon(it) }.getOrNull() }
        canvas.save()
        canvas.clipPath(clip)
        val layer = Rect(-size / 4, -size / 4, size * 5 / 4, size * 5 / 4)
        if (d is AdaptiveIconDrawable) {
            if (minimal) {
                canvas.drawColor(c.minimalBg)
                (d.monochrome ?: d.foreground)?.let { mono ->
                    mono.mutate()
                    mono.colorFilter = PorterDuffColorFilter(c.minimalFg, PorterDuff.Mode.SRC_IN)
                    mono.bounds = layer
                    mono.draw(canvas)
                }
            } else {
                d.background?.let { it.bounds = layer; it.draw(canvas) }
                d.foreground?.let { it.bounds = layer; it.draw(canvas) }
            }
        } else {
            canvas.drawColor(if (minimal) c.minimalBg else 0xFFFFFFFF.toInt())
            d?.let {
                it.mutate()
                if (minimal) it.colorFilter = PorterDuffColorFilter(c.minimalFg, PorterDuff.Mode.SRC_IN)
                val inset = size / 6
                it.setBounds(inset, inset, size - inset, size - inset)
                it.draw(canvas)
            }
        }
        canvas.restore()
        return bm
    }

    suspend fun art(context: Context, model: ThemesModel, theme: Theme, dark: Boolean, iconPx: Int): DeskArt =
        withContext(Dispatchers.Default) {
            val ref = theme.wallpaper.forNight(dark)
            val wallpapers = model.engine.platform.wallpapers
            val seed = theme.colour.seed ?: wallpapers.seed(ref)
            val c = colours(theme, seed, dark)
            val mask = mask(model.engine.platform.launcher.shapes().firstOrNull { it.key == theme.icons.shape }?.path)
            val minimal = theme.icons.style == IconStyle.MINIMAL
            val pins = model.pinned
            val icons = pins.take(7).map { icon(context, it, mask, minimal, c, iconPx) }
            val first = pins.firstOrNull()
            DeskArt(
                seed = seed,
                wallpaper = wallpapers.thumbnail(ref, 960),
                colours = c,
                icons = icons,
                // Until ANAL-490 the window header keeps the app's own art, in the theme's shape (§3, `?stage=2`).
                headerIcon = icon(context, first, mask, false, c, iconPx),
                appName = first?.let { cn ->
                    runCatching { context.packageManager.getActivityInfo(cn, 0).loadLabel(context.packageManager).toString() }
                        .getOrNull()
                } ?: "Files",
                maskPath = mask,
            )
        }
}

enum class DeskSize(val units: Float, val taskbar: Float, val pinned: Int, val icon: Float, val winW: Float,
                    val winH: Float, val header: Float, val title: Float) {
    CARD(60f, 5.4f, 6, 4f, 30f, 22f, 4.4f, 2f),
    EDITOR(100f, 6.2f, 7, 4.5f, 44f, 30f, 4.6f, 1.85f),
}

/** Layers 3 to 5, on top of whatever draws layers 1 and 2. */
@Composable
fun DeskLayers(theme: Theme, art: DeskArt?, size: DeskSize, modifier: Modifier = Modifier, drawWallpaper: Boolean) {
    val measurer = rememberTextMeasurer()
    val today = remember {
        java.time.LocalDate.now().dayOfWeek.getDisplayName(java.time.format.TextStyle.FULL, java.util.Locale.getDefault())
    }
    Canvas(modifier) {
        val a = art ?: return@Canvas
        val u = this.size.width / size.units
        if (drawWallpaper) a.wallpaper?.let { drawCover(it) }
        val c = a.colours
        // 3. The window: header with the app's icon and name in the theme's type, then a headline, text and a button.
        val winW = size.winW * u
        val winH = size.winH * u
        val wx = (this.size.width - winW) / 2
        val wy = this.size.height * 0.14f
        drawRoundRect(Color(c.surface), Offset(wx, wy), Size(winW, winH), CornerRadius(1.2f * u))
        drawRoundRect(Color(c.surfaceContainerHigh), Offset(wx, wy), Size(winW, size.header * u), CornerRadius(1.2f * u))
        drawRect(Color(c.surfaceContainerHigh), Offset(wx, wy + size.header * u / 2), Size(winW, size.header * u / 2))
        a.headerIcon?.let { ic ->
            val s = size.header * u * 0.62f
            drawImageRect(ic, Offset(wx + 1.2f * u, wy + (size.header * u - s) / 2), s)
        }
        val title = measurer.measure(a.appName, TextStyle(color = Color(c.onSurface), fontSize = (size.title * u).toSp(),
            fontWeight = FontWeight.Medium))
        drawText(title, topLeft = Offset(wx + 1.2f * u + size.header * u * 0.62f + 0.8f * u,
            wy + (size.header * u - title.size.height) / 2))
        val bx = wx + 2f * u
        var by = wy + size.header * u + 2f * u
        // The headline is real text in the theme's headline face, so type and colour are seen together (§3).
        val headline = measurer.measure(today, TextStyle(color = Color(c.onSurface), fontSize = (size.title * 1.6f * u).toSp()))
        drawText(headline, topLeft = Offset(bx, by - 0.4f * u))
        by += headline.size.height + 0.6f * u
        for (w in listOf(0.75f, 0.6f)) {
            drawRoundRect(Color(c.onSurfaceVariant).copy(alpha = 0.55f), Offset(bx, by), Size(winW * w, 0.8f * u),
                CornerRadius(0.4f * u))
            by += 1.8f * u
        }
        if (size == DeskSize.EDITOR) {
            drawRoundRect(Color(c.primary), Offset(bx, by + 1f * u), Size(9f * u, 3f * u), CornerRadius(1.5f * u))
        }
        // 4. The glass taskbar: the apps pill, the pinned apps in the theme's shape and style, the front app's line.
        val n = a.icons.size.coerceAtMost(size.pinned)
        val iconS = size.icon * u
        val gap = 1.1f * u
        val barH = size.taskbar * u
        // The taskbar is a glass strip across the desk's bottom edge, the pinned apps centred on it (§3).
        val rowW = (n + 1) * iconS + n * gap
        val barY = this.size.height - barH
        drawRect(Color(c.surfaceContainer).copy(alpha = 0.8f), Offset(0f, barY), Size(this.size.width, barH))
        var x = (this.size.width - rowW) / 2
        val iy = barY + (barH - iconS) / 2
        drawRoundRect(Color(c.onSurface).copy(alpha = 0.10f), Offset(x, iy), Size(iconS, iconS), CornerRadius(iconS / 2))
        for (dx in 0..1) for (dy in 0..1) {
            drawCircle(Color(c.onSurface), radius = 0.32f * u,
                center = Offset(x + iconS * (0.38f + 0.24f * dx), iy + iconS * (0.38f + 0.24f * dy)))
        }
        x += iconS + gap
        a.icons.take(n).forEachIndexed { i, ic ->
            drawImageRect(ic, Offset(x, iy), iconS)
            if (i == 0) {
                drawRoundRect(Color(c.primary), Offset(x + iconS * 0.3f, iy + iconS + 0.35f * u), Size(iconS * 0.4f, 0.3f * u),
                    CornerRadius(0.15f * u))
            }
            x += iconS + gap
        }
        // 5. The pointer, in the theme's fill, outline and size.
        val p = theme.pointer
        val scale = u * 0.42f * p.scale
        translate(wx + winW * 0.78f, wy + winH * 0.82f) {
            drawIntoCanvas { cv ->
                val path = android.graphics.Path(DeskPainter.arrow).apply {
                    transform(android.graphics.Matrix().apply { setScale(scale, scale) })
                }
                val paint = Paint(Paint.ANTI_ALIAS_FLAG)
                paint.style = Paint.Style.STROKE
                paint.strokeWidth = 1.6f * scale
                paint.strokeJoin = Paint.Join.ROUND
                paint.color = if (p.outline == Pointer.OUTLINE_BLACK) 0xFF000000.toInt() else 0xFFFFFFFF.toInt()
                cv.nativeCanvas.drawPath(path, paint)
                paint.style = Paint.Style.FILL
                paint.color = DeskPainter.FILLS[p.fill.coerceIn(0, 5)]
                cv.nativeCanvas.drawPath(path, paint)
            }
        }
    }
}

private fun DrawScope.drawCover(bm: Bitmap) {
    val scale = maxOf(size.width / bm.width, size.height / bm.height)
    val w = bm.width * scale
    val h = bm.height * scale
    drawIntoCanvas { cv ->
        cv.nativeCanvas.drawBitmap(bm, null, RectF((size.width - w) / 2, (size.height - h) / 2,
            (size.width + w) / 2, (size.height + h) / 2), Paint(Paint.FILTER_BITMAP_FLAG))
    }
}

private fun DrawScope.drawImageRect(bm: Bitmap, at: Offset, s: Float) {
    drawIntoCanvas { cv ->
        cv.nativeCanvas.drawBitmap(bm, null, RectF(at.x, at.y, at.x + s, at.y + s), Paint(Paint.FILTER_BITMAP_FLAG))
    }
}

/** A saved card: layers 1, 3, 4, 5 drawn here and layer 2 the launcher's saved picture (§3, §4.8). */
@Composable
fun DeskCard(theme: Theme, model: ThemesModel, dark: Boolean, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val art by produceState<DeskArt?>(null, theme.look(), dark, model.pinned) {
        value = DeskPainter.art(context, model, theme, dark, 96)
    }
    val items by produceState<Bitmap?>(null, theme.look(), dark) {
        // Provider calls and a PNG encode: never on the main thread.
        value = withContext(Dispatchers.IO) { CardPictures.get(context, model, theme, dark) }
    }
    Box(modifier.clip(Radius.card)) {
        Canvas(Modifier.fillMaxSize()) { art?.wallpaper?.let { drawCover(it) } }
        items?.let { Image(it.asImageBitmap(), null, Modifier.fillMaxSize(), contentScale = ContentScale.FillBounds) }
        DeskLayers(theme, art, DeskSize.CARD, Modifier.fillMaxSize(), drawWallpaper = false)
    }
}

/**
 * The editor's desk: one live launcher preview (layer 2) between Themes's wallpaper surface (layer 1) and the window
 * (layers 3 to 5). Requested when the editor opens, edited through its message channel as the draft changes, and
 * released when the editor closes (docs/theme-engine.md §4.8). Nothing it does reaches the real desktop.
 */
@Composable
fun LiveDesk(theme: Theme, model: ThemesModel, dark: Boolean, modifier: Modifier = Modifier) {
    val context = LocalContext.current
    val art by produceState<DeskArt?>(null, theme.look(), dark, model.pinned) {
        value = DeskPainter.art(context, model, theme, dark, 128)
    }
    val host = remember { LiveHost(context, model.engine.platform.launcher) }
    DisposableEffect(host) { onDispose { host.release() } }
    host.update(theme, art, dark)
    Box(modifier.clip(Radius.desk)) {
        AndroidView({ host.root }, Modifier.fillMaxSize())
        DeskLayers(theme, art, DeskSize.EDITOR, Modifier.fillMaxSize(), drawWallpaper = false)
    }
}

class LiveHost(context: Context, private val launcher: Launcher) {
    private val wallpaperView = SurfaceView(context)
    private val previewView = SurfaceView(context).apply {
        setZOrderMediaOverlay(true)
        holder.setFormat(PixelFormat.TRANSLUCENT)
    }
    val root = FrameLayout(context).apply {
        addView(wallpaperView, FrameLayout.LayoutParams(-1, -1))
        addView(previewView, FrameLayout.LayoutParams(-1, -1))
    }
    private var live: Launcher.Live? = null
    private var theme: Theme? = null
    private var art: DeskArt? = null
    private var dark = false

    init {
        wallpaperView.holder.addCallback(object : SurfaceHolder.Callback {
            override fun surfaceCreated(h: SurfaceHolder) = drawWallpaper()
            override fun surfaceChanged(h: SurfaceHolder, f: Int, w: Int, ht: Int) = drawWallpaper()
            override fun surfaceDestroyed(h: SurfaceHolder) {}
        })
        previewView.holder.addCallback(object : SurfaceHolder.Callback {
            override fun surfaceCreated(h: SurfaceHolder) {}
            override fun surfaceChanged(h: SurfaceHolder, f: Int, w: Int, ht: Int) { if (live == null) request() }
            override fun surfaceDestroyed(h: SurfaceHolder) {}
        })
    }

    private val sync = dev.openbook.themes.engine.PreviewSync()

    private fun inputsOf(t: Theme, d: Boolean) = dev.openbook.themes.engine.PreviewInputs(t.icons.shape,
        t.icons.style == IconStyle.MINIMAL, t.icons.names, seedOf(t), ColourPart.styleInt(t.colour.style.platformName), d)

    /**
     * Sends the preview every input of the draft that changed since it was last told: shape, style, names, and the
     * colour with the seed resolved (a new wallpaper changes the seed of a theme coloured from it).
     */
    fun update(t: Theme, a: DeskArt?, d: Boolean) {
        val wallpaperChanged = a?.wallpaper !== art?.wallpaper
        theme = t; art = a; dark = d
        if (wallpaperChanged) drawWallpaper()
        val l = live ?: return
        tell(l, inputsOf(t, d), sync.update(inputsOf(t, d)))
    }

    private fun tell(l: Launcher.Live, now: dev.openbook.themes.engine.PreviewInputs, told: List<String>) {
        if (told.isEmpty()) return
        if ("shape" in told) l.shape(now.shape)
        if ("style" in told) l.minimal(now.minimal)
        if ("names" in told) l.names(now.names)
        if ("colour" in told) l.colour(now.seed, now.style, now.dark)
        android.util.Log.i(dev.openbook.themes.app.TAG, "RESULT preview told ${told.joinToString(",")}")
    }

    private fun seedOf(t: Theme) = t.colour.seed ?: art?.seed ?: dev.openbook.themes.platform.Wallpapers.GOOGLE_BLUE

    private fun request() {
        val t = theme ?: return
        if (previewView.width == 0) return
        // The inputs the preview is made from, taken once, before the request goes out: the callback below uses this
        // snapshot, so artwork or edits that arrive while the request is outstanding are sent once it is live.
        val madeFrom = inputsOf(t, dark)
        val req = launcher.previewRequest(previewView.hostToken, previewView.width, previewView.height,
            previewView.display.displayId, madeFrom.seed, madeFrom.style, madeFrom.dark,
            madeFrom.shape, madeFrom.minimal, madeFrom.names)
        Thread {
            val l = launcher.livePreview(req) ?: return@Thread
            previewView.post {
                live = l
                previewView.setChildSurfacePackage(l.surfacePackage)
                val latest = theme?.let { inputsOf(it, dark) }
                if (latest != null) tell(l, latest, sync.arrived(madeFrom, latest)) else sync.arrived(madeFrom, null)
            }
        }.start()
    }

    private fun drawWallpaper() {
        val bm = art?.wallpaper ?: return
        val h = wallpaperView.holder
        if (!h.surface.isValid) return
        val c = h.lockCanvas() ?: return
        try {
            val scale = maxOf(c.width.toFloat() / bm.width, c.height.toFloat() / bm.height)
            val w = bm.width * scale
            val ht = bm.height * scale
            c.drawBitmap(bm, null, RectF((c.width - w) / 2, (c.height - ht) / 2, (c.width + w) / 2, (c.height + ht) / 2),
                Paint(Paint.FILTER_BITMAP_FLAG))
        } finally {
            h.unlockCanvasAndPost(c)
        }
    }

    fun release() {
        live?.release()
        live = null
        sync.released()
    }
}

/**
 * Saved card pictures (layer 2): made once by the launcher's get_preview_bitmap with the theme's shape and style, and
 * kept until the theme's look, light or dark, or the pinned apps change. Made one at a time, off the main thread.
 */
object CardPictures {
    private val lock = Any()

    fun get(context: Context, model: ThemesModel, theme: Theme, dark: Boolean): Bitmap? = synchronized(lock) {
        if (model.applying != null) return null
        val key = MessageDigest.getInstance("SHA-256").digest(
            (dev.openbook.themes.model.ThemeCodec.write(theme.look()) + dark + model.pinned.joinToString()).toByteArray())
            .take(12).joinToString("") { "%02x".format(it) }
        val f = File(model.engine.store.cardsDir, "$key.png")
        if (f.exists()) return android.graphics.BitmapFactory.decodeFile(f.absolutePath)
        val l = model.engine.platform.launcher
        val seed = theme.colour.seed ?: model.engine.platform.wallpapers.seed(theme.wallpaper.forNight(dark))
        val req = l.previewRequest(Binder(), 652, 408, android.view.Display.DEFAULT_DISPLAY, seed,
            ColourPart.styleInt(theme.colour.style.platformName), dark, theme.icons.shape,
            theme.icons.style == IconStyle.MINIMAL, theme.icons.names)
        val bm = l.previewBitmap(req) ?: return null
        val sw = bm.copy(Bitmap.Config.ARGB_8888, false)
        runCatching { f.outputStream().use { sw.compress(Bitmap.CompressFormat.PNG, 100, it) } }
        sw
    }
}
