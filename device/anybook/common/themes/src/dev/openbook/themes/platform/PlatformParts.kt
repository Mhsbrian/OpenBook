// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The parts of a look on the platform (docs/theme-engine.md §1, §4): each reads its value from the platform and
// writes through the platform's own knob. Readback is always from the platform in Themes's own context, never from a
// call returning: for colour that is the resolved palette, which only changes once SystemUI has applied it (§3.1).
package dev.openbook.themes.platform

import android.app.UiModeManager
import android.app.WallpaperManager
import android.content.Context
import android.content.om.FabricatedOverlay
import android.content.om.OverlayIdentifier
import android.content.om.OverlayManager
import android.content.om.OverlayManagerTransaction
import android.content.res.Configuration
import android.media.RingtoneManager
import android.net.Uri
import android.os.Process
import android.os.UserHandle
import android.os.UserManager
import android.provider.MediaStore
import android.provider.Settings
import android.util.Log
import android.util.TypedValue
import com.android.systemui.monet.ColorScheme
import com.google.ux.material.libmonet.dynamiccolor.MaterialDynamicColors
import dev.openbook.themes.engine.Part
import dev.openbook.themes.engine.PartId
import dev.openbook.themes.engine.Plan
import dev.openbook.themes.engine.PlanEnv
import dev.openbook.themes.engine.WriteAgain
import dev.openbook.themes.model.Json
import java.io.File
import java.io.FileInputStream
import java.time.LocalTime

private const val TAG = "ThemesParts"

/** The platform as Themes sees it: its parts, and what the plan needs to know. */
class Platform(private val context: Context, val store: Store) : PlanEnv {
    val launcher = Launcher(context)
    val wallpapers = Wallpapers(context, store)
    val userId: Int = UserHandle.myUserId()

    val parts: List<Part> = listOf(
        WallpaperPart(context, wallpapers, store),
        ModePart(context),
        ContrastPart(context),
        ColourPart(context),
        OverlayPart(context, userId),
        LauncherPart(launcher),
        PointerPart(context),
        SoundPart(context),
    )

    override val night: Boolean
        get() = (context.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) ==
            Configuration.UI_MODE_NIGHT_YES

    override fun shapePath(shape: String): String? = launcher.shapes().firstOrNull { it.key == shape }?.path

    override fun soundSpec(set: String): String? = Sounds.spec(context, set)

    /** The seed the platform takes from the home wallpaper now set, or null before its colours are known. */
    fun wallpaperSeed(): Int? = wallpaperSeed(context)

    /**
     * The system user's Themes removes a removed user's orphan overlay (§4.9): every user's overlay is registered
     * for all users, and only its own user's Themes otherwise touches it.
     */
    fun removeOrphanOverlays() {
        if (userId != UserHandle.USER_SYSTEM) return
        val om = context.getSystemService(OverlayManager::class.java) ?: return
        val um = context.getSystemService(UserManager::class.java) ?: return
        runCatching {
            om.getOverlayInfosForTarget("android", UserHandle.of(userId))
                .filter { it.packageName == context.packageName && it.isFabricated }
                .mapNotNull { info -> info.overlayName?.removePrefix(OverlayPart.PREFIX)?.toIntOrNull()?.let { info to it } }
                .filter { (_, u) -> u != userId && um.getUserSerialNumber(u) < 0 }
                .forEach { (info, u) ->
                    Log.i(TAG, "removing the overlay of removed user $u")
                    om.commit(OverlayManagerTransaction.Builder().unregisterFabricatedOverlay(info.overlayIdentifier).build())
                }
        }.onFailure { Log.w(TAG, "orphan overlays", it) }
    }
}

// ----- wallpaper -------------------------------------------------------------------------------------------------

/**
 * Value: `id=<n>`, or `default:id=<n>` when no wallpaper file is set and the image's default (Folio, light) shows.
 * Specs: `builtin:<name>`, `image:<sha256>`, `file:<kept copy>`, `default`. Home and lock are set together.
 */
class WallpaperPart(private val context: Context, private val wallpapers: Wallpapers, private val store: Store) :
    Part {
    override val id = PartId.WALLPAPER
    private val wm get() = context.getSystemService(WallpaperManager::class.java)!!

    override fun read(): String {
        val id = wm.getWallpaperId(WallpaperManager.FLAG_SYSTEM)
        val set = runCatching { wm.getWallpaperFile(WallpaperManager.FLAG_SYSTEM, false)?.use { true } }
            .getOrNull() ?: false
        return if (set) "id=$id" else "default:id=$id"
    }

    override fun write(spec: String): String {
        val flags = WallpaperManager.FLAG_SYSTEM or WallpaperManager.FLAG_LOCK
        // Until WallpaperManagerService has cropped the new picture and extracted its colours, it still reports the
        // old wallpaper's colours. The colour part reads them next, and SystemUI drops a seed that isn't the new
        // wallpaper's, so wait for the platform's own colours-changed callback for the home screen.
        val arrived = java.util.concurrent.CountDownLatch(1)
        val listener = WallpaperManager.OnColorsChangedListener { _, which ->
            if (which and WallpaperManager.FLAG_SYSTEM != 0) {
                Log.i(TAG, "colour trace: the new wallpaper's colours arrived (which=$which)")
                arrived.countDown()
            }
        }
        wm.addOnColorsChangedListener(listener, callbacks)
        try {
            if (spec == DEFAULT) {
                wm.clear(flags)
            } else {
                wallpapers.open(spec).use { input -> if (wm.setStream(input, null, true, flags) <= 0) error("refused") }
            }
            if (!arrived.await(COLOURS_WAIT_MS, java.util.concurrent.TimeUnit.MILLISECONDS)) {
                android.util.Log.w("Themes", "no colours callback within $COLOURS_WAIT_MS ms after the wallpaper")
            }
        } finally {
            wm.removeOnColorsChangedListener(listener)
        }
        return read()
    }

    private val callbacks by lazy {
        android.os.Handler(android.os.HandlerThread("themes-wallpaper-colours").apply { start() }.looper)
    }

    override fun satisfies(current: String, spec: String) =
        current.startsWith("default:") && (spec == DEFAULT || spec == Wallpapers.IMAGE_DEFAULT)

    /**
     * A wallpaper write whose result the journal never recorded is Themes's only if the wallpaper now set is the
     * picture Themes was setting, byte for byte: WallpaperManager keeps the stream it was given as the original file.
     * Ids don't say who set a wallpaper, so a later one set in Wallpaper & style is left alone. The same picture set
     * again by hand can't be told apart from Themes's own write, and is put back.
     */
    override fun startedWrite(current: String, before: String, spec: String): Boolean {
        if (current == before) return false
        if (spec == DEFAULT) return current.startsWith("default:")
        if (current.startsWith("default:")) return false
        val want = runCatching { wallpapers.open(spec).use { sha256(it) } }.getOrNull() ?: return false
        val have = runCatching {
            wm.getWallpaperFile(WallpaperManager.FLAG_SYSTEM, false)?.use { pfd ->
                FileInputStream(pfd.fileDescriptor).use { sha256(it) }
            }
        }.getOrNull() ?: return false
        return want == have
    }

    private fun sha256(input: java.io.InputStream): String {
        val md = java.security.MessageDigest.getInstance("SHA-256")
        val buf = ByteArray(64 * 1024)
        while (true) {
            val n = input.read(buf)
            if (n < 0) break
            md.update(buf, 0, n)
        }
        return md.digest().joinToString("") { "%02x".format(it) }
    }

    override fun keep(value: String, slot: String): String {
        if (value.startsWith("default:")) return DEFAULT
        val dir = File(store.keptDir, slot).apply { mkdirs() }
        val out = File(dir, "wallpaper")
        wm.getWallpaperFile(WallpaperManager.FLAG_SYSTEM, false)?.use { pfd ->
            FileInputStream(pfd.fileDescriptor).use { input -> out.outputStream().use { input.copyTo(it); it.fd.sync() } }
        } ?: error("the current wallpaper can't be read")
        return "file:" + out.absolutePath
    }

    override fun drop(spec: String) {
        if (!spec.startsWith("file:")) return
        val f = File(spec.removePrefix("file:"))
        if (f.canonicalPath.startsWith(store.keptDir.canonicalPath + File.separator)) {
            f.delete()
            f.parentFile?.delete()
        }
    }

    companion object {
        const val DEFAULT = "default"
        const val COLOURS_WAIT_MS = 3_000L
    }
}

// ----- light or dark, contrast -------------------------------------------------------------------------------------

/** Value: `night=<UiModeManager mode>`, with the custom schedule when the mode is custom. */
class ModePart(private val context: Context) : Part {
    override val id = PartId.MODE
    private val um get() = context.getSystemService(UiModeManager::class.java)!!

    override fun read(): String {
        val mode = um.nightMode
        return if (mode == Plan.MODE_NIGHT_CUSTOM) {
            Plan.modeSpec(mode, um.customNightModeStart.toSecondOfDay().toLong(),
                um.customNightModeEnd.toSecondOfDay().toLong())
        } else Plan.modeSpec(mode)
    }

    override fun write(spec: String): String {
        val f = Plan.fields(spec)
        val mode = f["night"]?.toIntOrNull() ?: error("bad mode")
        if (mode == Plan.MODE_NIGHT_CUSTOM) {
            f["start"]?.toLongOrNull()?.let { um.customNightModeStart = LocalTime.ofSecondOfDay(it) }
            f["end"]?.toLongOrNull()?.let { um.customNightModeEnd = LocalTime.ofSecondOfDay(it) }
        }
        um.nightMode = mode
        return spec
    }
}

class ContrastPart(private val context: Context) : Part {
    override val id = PartId.CONTRAST

    override fun read() = Plan.contrastSpec(
        Settings.Secure.getFloat(context.contentResolver, Settings.Secure.CONTRAST_LEVEL, 0f))

    override fun write(spec: String): String {
        val v = Plan.fields(spec)["contrast"]?.toFloatOrNull() ?: error("bad contrast")
        if (!Settings.Secure.putFloat(context.contentResolver, Settings.Secure.CONTRAST_LEVEL, v)) error("refused")
        return spec
    }
}

// ----- colour ------------------------------------------------------------------------------------------------------

/**
 * Value: the theme setting, canonical (Plan.canonicalColour). A `from-wallpaper:<style>` spec is resolved at write
 * time with the seed WallpaperManager reports for the wallpaper now set. Readback: the setting, and the framework's
 * colours resolved in Themes's own context matching the palette computed for that seed, style, contrast and both
 * light and dark, as SystemUI checks its own work (ThemeOverlayController.colorSchemeIsApplied). When SystemUI's
 * handling of a wallpaper change overtakes the write, the value is written again (engine/WriteAgain.kt, ANAL-533).
 */
class ColourPart(private val context: Context) : Part {
    override val id = PartId.COLOUR

    init {
        // Every change to the setting, whoever makes it, so a colour that doesn't read back can be traced to the
        // write that replaced Themes's (ANAL-533: SystemUI's own rewrite after a wallpaper change).
        val thread = android.os.HandlerThread("themes-colour-trace").apply { start() }
        context.contentResolver.registerContentObserver(Settings.Secure.getUriFor(SETTING), false,
            object : android.database.ContentObserver(android.os.Handler(thread.looper)) {
                override fun onChange(selfChange: Boolean) {
                    Log.i(TAG, "colour trace: the setting is now ${providerSetting()}")
                }
            })
    }

    /**
     * The setting as the provider holds it now, past this process's settings cache (ANAL-533). SettingsProvider reads a
     * value and its generation under two separate holds of its lock, so a read that straddles a write can leave the old
     * value cached as current until the setting next changes, and the readback would never see Themes's write. The
     * cached read is only the fallback when the call fails.
     */
    private fun setting(): String? =
        runCatching { providerRead() }.getOrElse { Settings.Secure.getString(context.contentResolver, SETTING) }

    private fun providerSetting(): String? = runCatching { providerRead() }.getOrNull()

    private fun providerRead(): String? =
        context.contentResolver.call(Settings.Secure.CONTENT_URI, Settings.CALL_METHOD_GET_SECURE, SETTING, null)
            ?.getString(Settings.NameValueTable.VALUE)

    override fun read() = Plan.canonicalColour(setting())

    override fun same(a: String, b: String) = Plan.sameColour(a, b)

    /** A colour that follows the wallpaper, with or without a seed, is written again whenever the wallpaper is. */
    override fun dependsOn(spec: String) =
        if (spec.startsWith(Plan.FROM_WALLPAPER) || Plan.isSeedlessWallpaper(spec)) setOf(PartId.WALLPAPER)
        else emptySet()

    override fun satisfies(current: String, spec: String) =
        runCatching { same(current, resolve(spec)) }.getOrDefault(false)

    /** The rule for writing the value last written again while its readback waits (ANAL-533). */
    private var again: WriteAgain? = null

    override fun write(spec: String): String {
        val value = resolve(spec, waitMs = 4_000)
        val over = put(value)
        again = WriteAgain(value, android.os.SystemClock.uptimeMillis())
        traceSeeds = listOfNotNull(Plan.seedOfSpec(value), Plan.seedOfSpec(Plan.canonicalColour(over)))
        tracePalette = null
        return value
    }

    /** Writes [value] with a new timestamp; returns the setting it replaced. */
    private fun put(value: String): String? {
        val m = LinkedHashMap(Json.obj(value).mapValues { it.value })
        // A new timestamp makes the write a change even when the colours are the same, as Wallpaper & style does.
        m[Plan.KEY_TIMESTAMP] = System.currentTimeMillis()
        val text = Json.write(m)
        val over = providerSetting()
        Log.i(TAG, "colour trace: writing $text over $over")
        if (!Settings.Secure.putString(context.contentResolver, SETTING, text)) error("refused")
        Log.i(TAG, "colour trace: written")
        return over
    }

    override fun applied(value: String): Boolean {
        tracePalette()
        val now = setting()
        if (same(Plan.canonicalColour(now), value) && paletteIs(value)) return true
        // SystemUI's handling of the wallpaper change overtook the write: its rewrite replaced the value, or it left
        // another palette. A new write makes it evaluate the setting again (WriteAgain); the readback rule is unchanged.
        again?.takeIf { it.written == value }?.due(android.os.SystemClock.uptimeMillis(), now)?.let { why ->
            Log.i(TAG, "colour: writing again ($why, ${again?.count} of ${WriteAgain.MAX}); the setting is $now")
            runCatching { put(value) }.onFailure { Log.w(TAG, "colour: writing again failed", it) }
        }
        return false
    }

    private fun paletteIs(value: String): Boolean {
        val seed = Plan.seedOfSpec(value) ?: wallpaperSeed() ?: return true
        val style = styleInt(Plan.styleOfSpec(value).platformName)
        val contrast = context.getSystemService(UiModeManager::class.java)?.contrast?.toDouble() ?: 0.0
        return Palette.applied(context, seed, style, contrast)
    }

    // The palette Themes's own resources show, logged each time it changes while a readback waits, as the seed and
    // style it was made from: SystemUI's DEBUG logging is compiled out, so this is how its applies are traced (ANAL-533).
    private var traceSeeds: List<Int> = emptyList()
    private var tracePalette: List<Int>? = null

    private fun tracePalette() {
        val now = Palette.tones(context)
        if (now == tracePalette) return
        tracePalette = now
        val seeds = (traceSeeds + listOfNotNull(wallpaperSeed())).distinct()
        val contrast = context.getSystemService(UiModeManager::class.java)?.contrast?.toDouble() ?: 0.0
        Log.i(TAG, "colour trace: the palette is now ${Palette.describe(context, seeds, contrast)}")
    }

    /**
     * The value to write for [spec], with the wallpaper's seed written out when the spec follows the wallpaper: a
     * `from-wallpaper:` spec, or a seedless value that Undo or a rollback puts back (ANAL-533: SystemUI colours a
     * seedless one from wallpaper colours that lag while it defers the new wallpaper's).
     */
    private fun resolve(spec: String, waitMs: Long = 0): String {
        val seedless = Plan.isSeedlessWallpaper(spec)
        if (!spec.startsWith(Plan.FROM_WALLPAPER) && !seedless) return spec
        // WallpaperManagerService computes a new wallpaper's colours after the set returns: wait for them.
        val deadline = android.os.SystemClock.uptimeMillis() + waitMs
        var seed = wallpaperSeed()
        while (seed == null && android.os.SystemClock.uptimeMillis() < deadline) {
            Thread.sleep(20)
            seed = wallpaperSeed()
        }
        // A seedless value whose wallpaper has no colours yet is put back as it was.
        if (seedless) return seed?.let { Plan.withWallpaperSeed(spec, it) } ?: spec
        return Plan.colourSpec(seed ?: error("the wallpaper has no colours yet"), Plan.styleOfSpec(spec),
            fromWallpaper = true)
    }

    private fun wallpaperSeed(): Int? = wallpaperSeed(context)

    companion object {
        const val SETTING = "theme_customization_overlay_packages"

        fun styleInt(name: String): Int = runCatching { android.content.theming.ThemeStyle.valueOf(name) }
            .getOrDefault(android.content.theming.ThemeStyle.TONAL_SPOT)
    }
}

/** The home wallpaper's seed as SystemUI takes it: the first of WallpaperManager's colours, ranked by ColorScheme. */
private fun wallpaperSeed(context: Context): Int? =
    context.getSystemService(WallpaperManager::class.java)?.getWallpaperColors(WallpaperManager.FLAG_SYSTEM)
        ?.let { ColorScheme.getSeedColors(it).firstOrNull() }

object Palette {
    /** The five tones the readback compares first, as Themes's resources show them now. */
    fun tones(context: Context): List<Int> = listOf(android.R.color.system_accent1_500,
        android.R.color.system_accent2_500, android.R.color.system_accent3_500, android.R.color.system_neutral1_500,
        android.R.color.system_neutral2_500).map { context.resources.getColor(it, null) }

    /** Trace only: which of [seeds] and which style the palette now shown was made from, or its first tone. */
    fun describe(context: Context, seeds: List<Int>, contrast: Double): String {
        val now = tones(context)
        val night = (context.resources.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) ==
            Configuration.UI_MODE_NIGHT_YES
        for (seed in seeds) for (style in dev.openbook.themes.model.ColourStyle.entries) {
            val s = ColorScheme(seed, night, ColourPart.styleInt(style.platformName), contrast)
            if (listOf(s.accent1.s500, s.accent2.s500, s.accent3.s500, s.neutral1.s500, s.neutral2.s500) == now) {
                return "seed=%06X style=%s".format(seed and 0xFFFFFF, style.platformName)
            }
        }
        return "unknown (accent1_500=%06X; seeds tried %s)".format(now[0] and 0xFFFFFF,
            seeds.joinToString(",") { "%06X".format(it and 0xFFFFFF) })
    }

    /** SystemUI's own check of its work, with Themes's context: the five palettes and three roles. */
    fun applied(context: Context, seed: Int, style: Int, contrast: Double): Boolean {
        val res = context.resources
        val night = (res.configuration.uiMode and Configuration.UI_MODE_NIGHT_MASK) == Configuration.UI_MODE_NIGHT_YES
        val dark = ColorScheme(seed, true, style, contrast)
        val light = ColorScheme(seed, false, style, contrast)
        val now = if (night) dark else light
        val dc = MaterialDynamicColors()
        fun c(id: Int) = res.getColor(id, null)
        return c(android.R.color.system_accent1_500) == now.accent1.s500 &&
            c(android.R.color.system_accent2_500) == now.accent2.s500 &&
            c(android.R.color.system_accent3_500) == now.accent3.s500 &&
            c(android.R.color.system_neutral1_500) == now.neutral1.s500 &&
            c(android.R.color.system_neutral2_500) == now.neutral2.s500 &&
            c(android.R.color.system_primary_container_dark) == dc.primaryContainer().getArgb(dark.materialScheme) &&
            c(android.R.color.system_primary_container_light) == dc.primaryContainer().getArgb(light.materialScheme)
    }
}

// ----- shape and type: one fabricated overlay per user -------------------------------------------------------------

/**
 * Value: `none` when this user's overlay is off, else `on:[mask, headline, headline medium, body, body medium]` as
 * resolved in Themes's own context (never Resources.getSystem(), §3.6). The overlay is `theme_u<userId>`, owned by
 * Themes, on `android`, with those five values and no others (§4.9, §7).
 */
class OverlayPart(private val context: Context, private val userId: Int) : Part {
    override val id = PartId.OVERLAY
    private val om get() = context.getSystemService(OverlayManager::class.java)!!
    private val name = PREFIX + userId
    private val identifier get() = OverlayIdentifier(context.packageName, name)

    override fun read(): String {
        val info = runCatching { om.getOverlayInfo(identifier, UserHandle.of(userId)) }.getOrNull()
        if (info == null || !info.isEnabled) return Plan.OVERLAY_NONE
        return Plan.overlayOn(resolved(KEYS[0]), KEYS.drop(1).map { resolved(it) })
    }

    private fun resolved(key: String): String {
        val res = context.resources
        return res.getString(res.getIdentifier(key, "string", "android"))
    }

    override fun write(spec: String): String {
        val values = Plan.overlayValues(spec)
        val tx = OverlayManagerTransaction.Builder()
        if (values == null) {
            tx.unregisterFabricatedOverlay(identifier)
        } else {
            val b = FabricatedOverlay.Builder(context.packageName, name, "android")
            KEYS.forEachIndexed { i, key ->
                b.setResourceValue("android:string/$key", TypedValue.TYPE_STRING, values[i], null)
            }
            val overlay = b.build()
            tx.registerFabricatedOverlay(overlay).setEnabled(overlay.identifier, true, userId)
        }
        om.commit(tx.build())
        return spec
    }

    companion object {
        const val PREFIX = "theme_u"
        val KEYS = listOf("config_icon_mask", "config_headlineFontFamily", "config_headlineFontFamilyMedium",
            "config_bodyFontFamily", "config_bodyFontFamilyMedium")
    }
}

// ----- the launcher ------------------------------------------------------------------------------------------------

/**
 * Value: `shape=<key>;style=<default|minimal|pack:<package>>;names=<0|1>`, read from the launcher's provider. The style
 * is `/icon_theme`, so an icon pack chosen in Wallpaper & style is part of the look; a launcher without it is read
 * through `/icon_themed`.
 */
class LauncherPart(private val launcher: Launcher) : Part {
    override val id = PartId.LAUNCHER

    override fun read() = Plan.launcherSpec(launcher.shape() ?: "",
        launcher.iconTheme() ?: if (launcher.minimal()) Plan.STYLE_MINIMAL else Plan.STYLE_DEFAULT, launcher.names())

    override fun fields(value: String) = Plan.fields(value)

    override fun write(spec: String): String {
        val f = Plan.fields(spec)
        val shape = f["shape"] ?: error("bad launcher spec")
        // The circle is the system's shape: no pick, so the launcher follows the system mask as on a fresh install.
        if (!launcher.setShape(if (shape == dev.openbook.themes.model.Shapes.SYSTEM) "" else shape)) error("shape refused")
        dev.openbook.themes.engine.DebugHooks.inside(id)
        val style = f["style"] ?: error("bad launcher spec")
        val ok = if (launcher.iconTheme() != null) launcher.setIconTheme(style)
        else style != Plan.STYLE_DEFAULT && style != Plan.STYLE_MINIMAL || launcher.setMinimal(style == Plan.STYLE_MINIMAL)
        if (!ok) error("style refused")
        launcher.setNames(f["names"] != "0")
        return spec
    }
}

// ----- pointer and sound -------------------------------------------------------------------------------------------

class PointerPart(private val context: Context) : Part {
    override val id = PartId.POINTER
    private val cr get() = context.contentResolver

    override fun read() = Plan.pointerSpec(
        Settings.System.getInt(cr, FILL, 0),
        Settings.System.getInt(cr, STROKE, 0),
        Settings.System.getFloat(cr, SCALE, 1f),
    )

    override fun fields(value: String) = Plan.fields(value)

    override fun write(spec: String): String {
        val f = Plan.fields(spec)
        var ok = Settings.System.putInt(cr, FILL, f["fill"]!!.toInt())
        dev.openbook.themes.engine.DebugHooks.inside(id)
        ok = ok && Settings.System.putInt(cr, STROKE, f["outline"]!!.toInt()) &&
            Settings.System.putFloat(cr, SCALE, f["scale"]!!.toFloat())
        if (!ok) error("refused")
        return spec
    }

    companion object {
        const val FILL = "pointer_fill_style"
        const val STROKE = "pointer_stroke_style"
        const val SCALE = "pointer_scale"
    }
}

/** Value: `ringtone=<uri>;notification=<uri>;alarm=<uri>`, the default sounds, without their query parameters. */
class SoundPart(private val context: Context) : Part {
    override val id = PartId.SOUND

    override fun read() = Sounds.TYPES.joinToString(";") { (key, type) ->
        key + "=" + Sounds.strip(RingtoneManager.getActualDefaultRingtoneUri(context, type))
    }

    override fun fields(value: String) = Plan.fields(value)

    override fun write(spec: String): String {
        val f = Plan.fields(spec)
        for ((i, pair) in Sounds.TYPES.withIndex()) {
            val (key, type) = pair
            val uri = f[key]?.takeIf { it.isNotEmpty() && it != "null" }?.let { Uri.parse(it) }
            RingtoneManager.setActualDefaultRingtoneUri(context, type, uri)
            if (i == 0) dev.openbook.themes.engine.DebugHooks.inside(id)
        }
        return spec
    }
}

object Sounds {
    val TYPES = listOf(
        "ringtone" to RingtoneManager.TYPE_RINGTONE,
        "notification" to RingtoneManager.TYPE_NOTIFICATION,
        "alarm" to RingtoneManager.TYPE_ALARM,
    )

    /** The image's sound sets: OpenBook's (device/anybook/common/branding/branding.mk). */
    private val SETS = mapOf(
        "openbook" to listOf("OpenBook_Pages.ogg", "OpenBook_Spark.ogg", "OpenBook_FirstLight.ogg"),
    )

    fun strip(uri: Uri?): String = uri?.buildUpon()?.clearQuery()?.build()?.toString() ?: "null"

    fun spec(context: Context, set: String): String? {
        val names = SETS[set] ?: return null
        val uris = names.map { name -> find(context, name) ?: return null }
        return TYPES.indices.joinToString(";") { i -> TYPES[i].first + "=" + uris[i] }
    }

    private fun find(context: Context, displayName: String): String? = runCatching {
        context.contentResolver.query(MediaStore.Audio.Media.INTERNAL_CONTENT_URI,
            arrayOf(MediaStore.Audio.Media._ID), "${MediaStore.Audio.Media.DISPLAY_NAME} = ?", arrayOf(displayName),
            null)?.use { c ->
            if (c.moveToFirst()) MediaStore.Audio.Media.INTERNAL_CONTENT_URI.buildUpon()
                .appendPath(c.getLong(0).toString()).build().toString() else null
        }
    }.getOrNull()
}

/** Who Themes runs as, for the record: the uid, user and SELinux domain. */
fun identity(context: Context): String =
    "uid=${Process.myUid()} user=${UserHandle.myUserId()} selinux=${android.os.SELinux.getContext()} " +
        "privileged=${context.applicationInfo.isPrivilegedApp} platformSigned=${context.applicationInfo.isSignedWithPlatformKey}"
