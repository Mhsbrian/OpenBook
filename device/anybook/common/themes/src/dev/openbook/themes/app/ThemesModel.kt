// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// What Themes shows and what a person can do in it (docs/themes-design.md §4, §5, §5.7): the gallery, the editor's
// draft and its starting point, the bar, and applying. Platform reads and every write run on the engine's thread; the
// state here is read by Compose on the main thread.
package dev.openbook.themes.app

import android.app.WallpaperManager
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Handler
import android.os.Looper
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import dev.openbook.themes.engine.Outcome
import dev.openbook.themes.engine.PartId
import dev.openbook.themes.engine.Plan
import dev.openbook.themes.model.BuiltIns
import dev.openbook.themes.model.Colour
import dev.openbook.themes.model.ColourStyle
import dev.openbook.themes.model.IconStyle
import dev.openbook.themes.model.Icons
import dev.openbook.themes.model.Mode
import dev.openbook.themes.model.Pointer
import dev.openbook.themes.model.Shapes
import dev.openbook.themes.model.SoundSets
import dev.openbook.themes.model.Theme
import dev.openbook.themes.model.Wallpaper
import dev.openbook.themes.model.WallpaperRef
import java.util.UUID

sealed class Bar {
    object None : Bar()
    data class Applied(val name: String, val previous: String?) : Bar()
    data class Undone(val name: String) : Bar()
    data class Dropped(val draft: Theme, val start: Theme) : Bar()
    data class Deleted(val theme: Theme) : Bar()
}

/** A failed apply, as the footer says it (§5.7). */
data class Failure(val theme: String, val part: PartId, val rolledBack: Boolean, val notRestored: List<PartId>)

data class EditorState(
    val draft: Theme,
    /** The starting point: what Changed, Reset and the bar compare with (§5.7). */
    val start: Theme,
    /** True for a theme that isn't saved yet: a new one, or a built-in's copy. */
    val isNew: Boolean,
    val tab: Tab = Tab.COLOUR,
    val focusName: Boolean = false,
)

enum class Tab { COLOUR, WALLPAPER, ICONS, POINTER, SOUND }

class ThemesModel(private val context: Context) {
    val engine = Engine.of(context)
    private val main = Handler(Looper.getMainLooper())

    var yours by mutableStateOf<List<Theme>>(emptyList()); private set
    /** The theme on the desk, or null when the desk shows a look that isn't a saved theme. */
    var onDesk by mutableStateOf<String?>(null); private set
    /** The look on the desk as a theme: the current, unsaved look when [onDesk] is null. */
    var current by mutableStateOf<Theme?>(null); private set
    /** Parts changed elsewhere since the last apply (§4.5). */
    var changedElsewhere by mutableStateOf<List<PartId>>(emptyList()); private set
    /** The theme the last apply put on the desk, for the banner's "Go back to". */
    var lastTheme by mutableStateOf<Theme?>(null); private set
    var editor by mutableStateOf<EditorState?>(null)
    var bar by mutableStateOf<Bar>(Bar.None)
    var applying by mutableStateOf<Pair<Int, Int>?>(null); private set
    var failure by mutableStateOf<Failure?>(null)
    var pinned by mutableStateOf<List<ComponentName>>(emptyList()); private set
    var loaded by mutableStateOf(false); private set

    val builtIns = BuiltIns.ALL

    fun all(): List<Theme> = builtIns + yours

    fun byId(id: String?): Theme? = id?.let { i -> all().firstOrNull { it.id == i } }

    /** Reads the platform and Themes's records; ends a stale Undo. */
    fun refresh(then: () -> Unit = {}) {
        engine.worker.execute {
            val c = engine.coordinator
            val look = runCatching { c.readAll() }.getOrElse { emptyMap() }
            val last = c.last()
            val themes = engine.store.themes()
            val undoValid = c.checkUndo()
            val undoRec = if (undoValid) c.undoRecord() else null
            val changed = if (last == null) emptyList()
            else look.keys.filter { p -> last.values[p]?.let { !c.part(p).same(look.getValue(p), it) } ?: false }
            val desk: String? = when {
                last == null -> if (pristine(look)) BuiltIns.FOLIO else null
                changed.isEmpty() && last.themeId.isNotEmpty() -> last.themeId
                else -> null
            }
            android.util.Log.i(TAG, "RESULT look on_desk=${desk ?: "-"} changed=${changed.joinToString(",") { it.key }} " +
                look.entries.joinToString(" ") { "${it.key.key}=${it.value}" } + " undo=$undoValid")
            val pins = engine.platform.launcher.pinnedApps().ifEmpty { firstApps() }
            val currentLook = lookAsTheme(look, last?.themeId, themes)
            main.post {
                yours = themes
                onDesk = desk?.takeIf { id -> (BuiltIns.ALL + themes).any { it.id == id } }
                changedElsewhere = changed
                lastTheme = last?.themeId?.let { id -> (BuiltIns.ALL + themes).firstOrNull { it.id == id } }
                current = if (onDesk != null) byId(onDesk) else currentLook
                pinned = pins
                if (!undoValid && bar is Bar.Applied) bar = Bar.None
                // After Themes or the laptop restarts, a valid Undo record is offered again (design §4.6).
                if (undoRec != null && bar is Bar.None) {
                    val all = BuiltIns.ALL + themes
                    bar = Bar.Applied(
                        all.firstOrNull { it.id == undoRec.themeId }?.name ?: "Your look",
                        all.firstOrNull { it.id == undoRec.previousThemeId }?.name,
                    )
                    android.util.Log.i(TAG, "RESULT bar undo offered again for ${undoRec.themeId.ifEmpty { "-" }}")
                }
                loaded = true
                then()
            }
        }
    }

    /**
     * A fresh install: Themes has written nothing, so the look is Folio's (design §9). The colour is Folio's when the
     * setting gives SystemUI's default colours, unset or written out (Plan.isDefaultColour). The light or dark mode
     * isn't compared: Folio is Automatic and writes none.
     */
    private fun pristine(look: Map<PartId, String>): Boolean =
        look[PartId.WALLPAPER]?.startsWith("default:") == true &&
            Plan.isDefaultColour(look[PartId.COLOUR]) { engine.platform.wallpaperSeed() } &&
            look[PartId.OVERLAY] == Plan.OVERLAY_NONE &&
            look[PartId.LAUNCHER] == Plan.launcherSpec(Shapes.CIRCLE, Plan.STYLE_DEFAULT, true) &&
            look[PartId.POINTER] == Plan.pointerSpec(0, 0, 1f)

    /** The look on the desk as a theme, for "Save as a theme" and New theme (§4). */
    private fun lookAsTheme(look: Map<PartId, String>, lastId: String?, themes: List<Theme>): Theme {
        val base = (BuiltIns.ALL + themes).firstOrNull { it.id == lastId } ?: BuiltIns.ALL[0]
        val colourSpec = look[PartId.COLOUR] ?: "{}"
        val source = runCatching { dev.openbook.themes.model.Json.obj(colourSpec)[Plan.KEY_SOURCE] }.getOrNull()
        val seed = if (source == Plan.SOURCE_PRESET) Plan.seedOfSpec(colourSpec) else null
        val launcher = Plan.fields(look[PartId.LAUNCHER] ?: "")
        val pointer = Plan.fields(look[PartId.POINTER] ?: "")
        val (p, _) = Pointer.forSave(pointer["fill"]?.toIntOrNull() ?: 0, pointer["outline"]?.toIntOrNull() ?: 0,
            pointer["scale"]?.toFloatOrNull() ?: 1f)
        val wallpaperSame = look[PartId.WALLPAPER]?.let { v ->
            v.startsWith("default:") || engine.coordinator.last()?.values?.get(PartId.WALLPAPER) == v
        } ?: false
        val wallpaper = when {
            look[PartId.WALLPAPER]?.startsWith("default:") == true -> BuiltIns.ALL[0].wallpaper
            wallpaperSame -> base.wallpaper
            else -> currentWallpaperAsImage()?.let { Wallpaper(it) } ?: base.wallpaper
        }
        return Theme(
            id = "",
            name = "Your desk",
            builtIn = false,
            colour = Colour(seed, Plan.styleOfSpec(colourSpec), Mode.AUTO, null),
            wallpaper = wallpaper,
            icons = Icons(launcher["shape"]?.takeIf { it in Shapes.ALL } ?: Shapes.CIRCLE,
                // A pack isn't a style a theme carries until Themes offers packs: saved, it is App icons.
                if (launcher["style"] == Plan.STYLE_MINIMAL) IconStyle.MINIMAL else IconStyle.DEFAULT,
                launcher["names"] != "0"),
            pointer = p,
            sound = SoundSets.OPENBOOK,
        )
    }

    /** The current wallpaper, kept in Themes's pictures so a saved look can name it. */
    private fun currentWallpaperAsImage(): WallpaperRef? = runCatching {
        val wm = context.getSystemService(WallpaperManager::class.java)!!
        wm.getWallpaperFile(WallpaperManager.FLAG_SYSTEM, false)?.use { pfd ->
            val bytes = java.io.FileInputStream(pfd.fileDescriptor).use { it.readBytes() }
            if (bytes.size > 24 * 1024 * 1024) null else WallpaperRef(WallpaperRef.IMAGE + engine.store.addImage(bytes))
        }
    }.getOrNull()

    /** Without the launcher's /pinned_apps: the first apps of the app list (design §9, fallback 6). */
    private fun firstApps(): List<ComponentName> =
        context.packageManager.queryIntentActivities(
            Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER), PackageManager.ResolveInfoFlags.of(0))
            .map { ComponentName(it.activityInfo.packageName, it.activityInfo.name) }
            .filter { it.packageName != context.packageName }
            .sortedBy { it.packageName }
            .take(7)

    // ----- the editor -----

    fun open(theme: Theme, focusName: Boolean = false) {
        failure = null
        editor = EditorState(theme, theme, isNew = false, focusName = focusName)
    }

    /** New theme starts from the desk as it is (§4). */
    fun newTheme() {
        val look = current ?: BuiltIns.ALL[0]
        val t = look.copy(id = newId(), name = "My theme", builtIn = false)
        failure = null
        editor = EditorState(t, t, isNew = true, focusName = true)
    }

    fun edit(change: (Theme) -> Theme) {
        val e = editor ?: return
        editor = e.copy(draft = change(e.draft))
    }

    fun changed(): List<String> {
        val e = editor ?: return emptyList()
        val a = e.start
        val b = e.draft
        return buildList {
            if (a.colour != b.colour) add("Colour")
            if (a.wallpaper != b.wallpaper) add("Wallpaper")
            if (a.icons != b.icons) add("Icons")
            if (a.pointer != b.pointer) add("Pointer")
            if (a.sound != b.sound) add("Sound")
            if (a.name != b.name) add("Name")
        }
    }

    fun reset() {
        editor = editor?.let { it.copy(draft = it.start) }
    }

    /** Leaving the editor drops its changes at once; the bar brings them back (§5.7). */
    fun leaveEditor() {
        val e = editor ?: return
        if (e.draft != e.start || e.isNew) bar = Bar.Dropped(e.draft, e.start)
        editor = null
    }

    fun bringBack(d: Bar.Dropped) {
        bar = Bar.None
        editor = EditorState(d.draft, d.start, isNew = d.start.id !in all().map { it.id } || d.start.builtIn)
    }

    /** Save: the person's own theme in place; a built-in or a new one becomes a new theme of theirs. */
    fun save(asNew: Boolean) {
        val e = editor ?: return
        val t = if (asNew || e.draft.builtIn || e.isNew && e.draft.id.isEmpty()) {
            val base = e.draft
            base.copy(id = newId(), builtIn = false, name = if (base.builtIn) base.name + ", mine" else base.name)
        } else e.draft.copy(builtIn = false)
        if (t.problems().isNotEmpty()) return
        engine.worker.execute {
            engine.store.save(t)
            main.post {
                editor = EditorState(t, t, isNew = false, tab = e.tab, focusName = asNew || e.draft.builtIn)
                refresh()
            }
        }
    }

    fun delete(theme: Theme) {
        if (theme.builtIn) return
        engine.worker.execute {
            engine.store.delete(theme)
            main.post {
                bar = Bar.Deleted(theme)
                refresh()
            }
        }
    }

    fun restore(theme: Theme) {
        engine.worker.execute {
            engine.store.save(theme)
            main.post { bar = Bar.None; refresh() }
        }
    }

    fun duplicate(theme: Theme) {
        val t = theme.copy(id = newId(), builtIn = false, name = theme.name + " copy")
        engine.worker.execute { engine.store.save(t); main.post { refresh() } }
    }

    // ----- apply and undo -----

    /** Applies the editor's draft (§5.7). The theme counts as on the desk only if it is saved as it is applied. */
    fun apply() {
        val e = editor ?: return
        if (applying != null) return
        val draft = e.draft
        val saved = byId(draft.id)
        val id = if (saved != null && saved.look() == draft.look()) draft.id else ""
        val previous = onDesk ?: ""
        val previousName = byId(onDesk)?.name
        failure = null
        applying = 0 to 0
        android.util.Log.i(TAG, "timing apply ${draft.id}: requested")
        engine.worker.execute {
            val out = engine.apply(draft, previous) { done, total, _ -> main.post { applying = done to total } }
            // An unsaved look is recorded as no theme, so the gallery shows it as the current look.
            if (out is Outcome.Done && id.isEmpty()) engine.coordinator.last()?.let { last ->
                engine.store.write(dev.openbook.themes.engine.RecordStore.LAST, last.copy(themeId = "").toJson())
            }
            main.post {
                applying = null
                when (out) {
                    is Outcome.Done -> {
                        editor = null
                        bar = if (out.written.isEmpty()) Bar.None else Bar.Applied(draft.name, previousName)
                        refresh()
                    }
                    is Outcome.Failed -> {
                        failure = Failure(draft.name, out.failed, out.rolledBack, out.notRestored)
                        refresh()
                    }
                    Outcome.Stale -> refresh()
                }
            }
        }
    }

    fun undo() {
        if (applying != null) return
        applying = 0 to 0
        engine.worker.execute {
            val rec = engine.coordinator.undoRecord()
            val name = rec?.previousThemeId?.let { id -> byIdBlocking(id)?.name } ?: "Your look"
            val out = engine.undo { done, total, _ -> main.post { applying = done to total } }
            main.post {
                applying = null
                bar = if (out is Outcome.Done) Bar.Undone(name) else Bar.None
                if (out is Outcome.Done) main.postDelayed({ if (bar is Bar.Undone) bar = Bar.None }, 4_000)
                refresh()
            }
        }
    }

    private fun byIdBlocking(id: String) = (BuiltIns.ALL + engine.store.themes()).firstOrNull { it.id == id }

    companion object {
        fun newId() = UUID.randomUUID().toString().substring(0, 13)

        @Volatile private var instance: ThemesModel? = null
        fun of(context: Context) = instance ?: synchronized(this) {
            instance ?: ThemesModel(context.applicationContext).also { instance = it }
        }
    }
}

/** Recipe line: colour style · shape · icon style · type (§4). */
fun recipe(t: Theme): String {
    val style = when (t.colour.style) {
        ColourStyle.TONAL_SPOT -> "Tonal spot"
        ColourStyle.VIBRANT -> "Vibrant"
        ColourStyle.EXPRESSIVE -> "Expressive"
        ColourStyle.SPRITZ -> "Spritz"
        ColourStyle.RAINBOW -> "Rainbow"
        ColourStyle.FRUIT_SALAD -> "Fruit salad"
        ColourStyle.MONOCHROMATIC -> "Monochrome"
    }
    return listOf(style, shapeName(t.icons.shape), if (t.icons.style == IconStyle.MINIMAL) "Minimal" else "App icons",
        "Standard type").joinToString(" · ")
}

fun shapeName(key: String) = when (key) {
    Shapes.CIRCLE -> "Circle"
    Shapes.SQUARE -> "Square"
    Shapes.FOUR_SIDED_COOKIE -> "4-sided cookie"
    Shapes.SEVEN_SIDED_COOKIE -> "7-sided cookie"
    Shapes.ARCH -> "Arch"
    else -> key
}

fun partName(p: PartId) = when (p) {
    PartId.WALLPAPER -> "wallpaper"
    PartId.MODE -> "light or dark setting"
    PartId.CONTRAST -> "contrast"
    PartId.COLOUR -> "colours"
    PartId.OVERLAY -> "icon shape"
    PartId.LAUNCHER -> "icons"
    PartId.POINTER -> "pointer"
    PartId.SOUND -> "sounds"
}
