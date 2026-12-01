// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The gallery, the editor and the bar (docs/themes-design.md §4, §5, §5.7, §11), in the first build's form
// (`?stage=2`): no Type tab, no packs or per-app icons, no From a picture or Import, and the day-and-night fallback.
package dev.openbook.themes.ui

import android.media.MediaPlayer
import android.net.Uri
import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.focusable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.ErrorOutline
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material.icons.filled.PlayArrow
import androidx.compose.material.icons.filled.Stop
import androidx.compose.material.icons.outlined.Image
import androidx.compose.material.icons.outlined.Mouse
import androidx.compose.material.icons.outlined.Palette
import androidx.compose.material.icons.outlined.Apps
import androidx.compose.material.icons.outlined.MusicNote
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Slider
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.input.key.Key
import androidx.compose.ui.input.key.KeyEventType
import androidx.compose.ui.input.key.isShiftPressed
import androidx.compose.ui.input.key.key
import androidx.compose.ui.input.key.onKeyEvent
import androidx.compose.ui.input.key.onPreviewKeyEvent
import androidx.compose.ui.input.key.type
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.TextRange
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.TextFieldValue
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.unit.dp
import dev.openbook.themes.app.Bar
import dev.openbook.themes.app.EditorState
import dev.openbook.themes.app.Tab
import dev.openbook.themes.app.ThemesModel
import dev.openbook.themes.app.partName
import dev.openbook.themes.app.recipe
import dev.openbook.themes.app.shapeName
import dev.openbook.themes.model.ColourStyle
import dev.openbook.themes.model.Contrast
import dev.openbook.themes.model.IconStyle
import dev.openbook.themes.model.Mode
import dev.openbook.themes.model.Pointer
import dev.openbook.themes.model.Shapes
import dev.openbook.themes.model.Theme
import dev.openbook.themes.model.ThemeCodec
import dev.openbook.themes.model.Wallpaper
import dev.openbook.themes.model.WallpaperRef
import dev.openbook.themes.platform.Sounds
import dev.openbook.themes.platform.Wallpapers

@Composable
fun ThemesRoot(model: ThemesModel, pickPicture: () -> Unit) {
    val (scheme, dark) = themesColours()
    val m = remember(scheme, dark) { Material(scheme, dark) }
    Box(
        Modifier
            .fillMaxSize()
            .background(m.window)
            .onPreviewKeyEvent { e ->
                if (e.type == KeyEventType.KeyDown && e.key == Key.Escape && model.editor != null) {
                    model.leaveEditor(); true
                } else false
            },
    ) {
        Column(Modifier.fillMaxSize()) {
            Header(model, m)
            val e = model.editor
            if (e == null) Gallery(model, m, dark) else Editor(model, e, m, dark, pickPicture)
        }
        BarView(model, m, Modifier.align(Alignment.BottomCenter).padding(bottom = 24.dp))
    }
}

@Composable
private fun Header(model: ThemesModel, m: Material) {
    Row(Modifier.fillMaxWidth().height(64.dp).padding(horizontal = 20.dp), verticalAlignment = Alignment.CenterVertically) {
        val e = model.editor
        if (e != null) {
            IconAction(Icons.AutoMirrored.Filled.ArrowBack, "Back to Themes", m) { model.leaveEditor() }
            Spacer(Modifier.width(8.dp))
            Text("Themes", style = Type.name, color = m.softInk)
            Text("  ›  ", style = Type.name, color = m.softInk)
            Text(e.draft.name, style = Type.name, color = m.ink)
        } else {
            Text("Themes", style = Type.name, color = m.ink, modifier = Modifier.padding(start = 12.dp))
        }
    }
}

// ----- gallery -----------------------------------------------------------------------------------------------------

@Composable
private fun Gallery(model: ThemesModel, m: Material, dark: Boolean) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val cols = if (maxWidth >= 1380.dp) 4 else 3
        val cardW = (maxWidth - 64.dp - 24.dp * (cols - 1)) / cols
        val first = remember { FocusRequester() }
        Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 32.dp)) {
            Text("Themes", style = Type.title, color = m.ink)
            Text("A theme dresses your desk: colour, wallpaper, icons, pointer and sound. Open one to see it large " +
                "and change any part.", style = Type.lead,
                color = m.softInk, modifier = Modifier.padding(top = 4.dp, bottom = 20.dp))
            val current = model.current
            if (model.loaded && model.onDesk == null && current != null) {
                Banner(model, m)
                Spacer(Modifier.height(20.dp))
            }
            Text("OpenBook's", style = Type.section, color = m.ink)
            Spacer(Modifier.height(12.dp))
            Grid(cols) {
                model.builtIns.forEachIndexed { i, t ->
                    item {
                        Card(model, t, m, dark, cardW, if (i == 0) Modifier.focusRequester(first) else Modifier)
                    }
                }
            }
            Spacer(Modifier.height(28.dp))
            Text("Yours · ${model.yours.size}", style = Type.section, color = m.ink)
            Spacer(Modifier.height(12.dp))
            Grid(cols) {
                if (model.loaded && model.onDesk == null && current != null) {
                    item { Card(model, current, m, dark, cardW, Modifier, unsaved = true) }
                }
                model.yours.forEach { t -> item { Card(model, t, m, dark, cardW, Modifier) } }
                item { NewTheme(model, m, cardW) }
            }
            if (model.yours.isEmpty()) {
                Text("Themes you save show up here.", style = Type.meta, color = m.softInk,
                    modifier = Modifier.padding(top = 8.dp))
            }
            Spacer(Modifier.height(120.dp))
        }
        val windowFocused = androidx.compose.ui.platform.LocalWindowInfo.current.isWindowFocused
        var placed by remember { mutableStateOf(false) }
        LaunchedEffect(model.loaded, windowFocused) {
            if (!model.loaded || !windowFocused || placed || model.bar !is Bar.None) return@LaunchedEffect
            placed = true
            kotlinx.coroutines.delay(50)
            runCatching { first.requestFocus() }
        }
    }
}

private class GridScope { val items = ArrayList<@Composable () -> Unit>(); fun item(c: @Composable () -> Unit) { items.add(c) } }

@Composable
private fun Grid(cols: Int, content: GridScope.() -> Unit) {
    val s = GridScope().apply(content)
    Column(verticalArrangement = Arrangement.spacedBy(24.dp)) {
        s.items.chunked(cols).forEach { row ->
            Row(horizontalArrangement = Arrangement.spacedBy(24.dp)) { row.forEach { it() } }
        }
    }
}

@Composable
private fun Banner(model: ThemesModel, m: Material) {
    val last = model.lastTheme
    Row(
        Modifier.fillMaxWidth().clip(Radius.card).background(m.paper).padding(horizontal = 20.dp, vertical = 14.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(if (last != null) "Your desk has changed since ${last.name} was applied." else "Your desk isn't one of your themes.",
                style = Type.menu, color = m.ink)
            if (model.changedElsewhere.isNotEmpty()) {
                Text("Changed: " + model.changedElsewhere.joinToString(", ") { partName(it) } + ". Themes keeps it as it is.",
                    style = Type.meta, color = m.softInk)
            }
        }
        if (last != null) {
            TextButton("Go back to ${last.name}", m) { model.open(last) }
            Spacer(Modifier.width(8.dp))
        }
        TonalButton("Save as a theme", m) {
            model.current?.let { cur ->
                model.editor = EditorState(cur.copy(id = ThemesModel.newId(), name = "My theme"), cur, isNew = true,
                    focusName = true)
            }
        }
    }
}

@Composable
private fun Card(model: ThemesModel, t: Theme, m: Material, dark: Boolean, width: androidx.compose.ui.unit.Dp,
                 extra: Modifier, unsaved: Boolean = false) {
    var menu by remember { mutableStateOf(false) }
    val onDesk = !unsaved && model.onDesk == t.id
    Column(
        Modifier
            .width(width)
            .then(extra)
            .focusRing(Radius.card, 8.dp)
            .clickable { model.open(t) }
            .onKeyEvent { e ->
                if (e.type != KeyEventType.KeyDown) return@onKeyEvent false
                when {
                    e.key == Key.F10 && e.isShiftPressed || e.key == Key.Menu -> { menu = true; true }
                    e.key == Key.F2 && !t.builtIn && !unsaved -> { model.open(t, focusName = true); true }
                    e.key == Key.Delete && !t.builtIn && !unsaved -> { model.delete(t); true }
                    else -> false
                }
            }
            .semantics { contentDescription = t.name + if (onDesk) ", on your desk" else "" },
    ) {
        DeskCard(t, model, dark, Modifier.fillMaxWidth().aspectRatio(326f / 204f))
        Row(Modifier.padding(top = 12.dp), verticalAlignment = Alignment.CenterVertically) {
            Text(t.name, style = Type.name, color = m.ink, modifier = Modifier.weight(1f))
            when {
                onDesk -> Chip("On your desk", m.s.primaryContainer, m.s.onPrimaryContainer, Icons.Filled.Check)
                unsaved -> Chip("Not saved", m.s.tertiaryContainer, m.s.onTertiaryContainer, null)
            }
            Box {
                IconAction(Icons.Filled.MoreVert, "More for ${t.name}", m) { menu = true }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }) {
                    DropdownMenuItem(text = { Text("Open") }, onClick = { menu = false; model.open(t) })
                    if (!t.builtIn && !unsaved) {
                        DropdownMenuItem(text = { Text("Rename") }, onClick = { menu = false; model.open(t, focusName = true) })
                    }
                    if (!unsaved) DropdownMenuItem(text = { Text("Duplicate") }, onClick = { menu = false; model.duplicate(t) })
                    if (!t.builtIn && !unsaved) {
                        DropdownMenuItem(text = { Text("Delete") }, onClick = { menu = false; model.delete(t) })
                    }
                }
            }
        }
        Text(recipe(t), style = Type.meta, color = m.softInk)
    }
}

@Composable
private fun NewTheme(model: ThemesModel, m: Material, width: androidx.compose.ui.unit.Dp) {
    Column(
        Modifier
            .width(width)
            .aspectRatio(326f / 204f)
            .focusRing(Radius.card, 8.dp)
            .clip(Radius.card)
            .background(m.paper)
            .clickable { model.newTheme() },
        horizontalAlignment = Alignment.CenterHorizontally,
        verticalArrangement = Arrangement.Center,
    ) {
        Icon(Icons.Filled.Add, null, tint = m.ink)
        Text("New theme", style = Type.name, color = m.ink)
        Text("Starts from your desk as it is now", style = Type.meta, color = m.softInk)
    }
}

// ----- editor ------------------------------------------------------------------------------------------------------

@Composable
private fun Editor(model: ThemesModel, e: EditorState, m: Material, dark: Boolean, pickPicture: () -> Unit) {
    val t = e.draft
    var showNight by remember(e.start.id) { mutableStateOf(dark) }
    val applyFocus = remember { FocusRequester() }
    val focusedTarget = remember { mutableStateOf<String?>(null) }
    val firstTab = remember { FocusRequester() }
    val nameFocus = remember { FocusRequester() }
    val onDesk = model.onDesk == t.id && model.byId(t.id)?.look() == t.look()
    Column(Modifier.fillMaxSize()) {
        BoxWithConstraints(Modifier.weight(1f).fillMaxWidth()) {
            val deskW = if (maxWidth >= 1380.dp) 704.dp else 448.dp
            Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(horizontal = 32.dp)) {
                // The desk in the middle; the theme's name, chips and changes at its left; how to show it at its right.
                Row(Modifier.fillMaxWidth()) {
                    Column(Modifier.weight(1f).padding(end = 24.dp)) {
                        if (t.builtIn) {
                            Text(t.name, style = Type.title, color = m.ink)
                        } else {
                            NameField(t.name, m, Modifier.focusRequester(nameFocus).onFocusChanged { f ->
                                if (f.isFocused) focusedTarget.value = "name"
                            }) { n -> model.edit { it.copy(name = n) } }
                        }
                        Spacer(Modifier.height(8.dp))
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            if (t.builtIn) Chip("OpenBook's", m.paper, m.ink, null)
                            if (onDesk) Chip("On your desk", m.s.primaryContainer, m.s.onPrimaryContainer, Icons.Filled.Check)
                            if (e.isNew) Chip("Not saved", m.s.tertiaryContainer, m.s.onTertiaryContainer, null)
                        }
                        val changed = model.changed()
                        if (changed.isNotEmpty()) {
                            Text("Changed: " + changed.joinToString(", "), style = Type.meta, color = m.softInk,
                                modifier = Modifier.padding(top = 12.dp))
                            TextButton("Reset", m) { model.reset() }
                        }
                    }
                    LiveDesk(t, model, showNight, Modifier.width(deskW).aspectRatio(1.6f))
                    Column(Modifier.weight(1f).padding(start = 32.dp)) {
                        Text("Show the desk", style = Type.section, color = m.ink)
                        Spacer(Modifier.height(8.dp))
                        Segmented(listOf("Day", "Night"), if (showNight) 1 else 0, m) { showNight = it == 1 }
                        Text("Your own desk, as this theme would dress it.", style = Type.meta, color = m.softInk,
                            modifier = Modifier.padding(top = 12.dp))
                    }
                }
                Spacer(Modifier.height(20.dp))
                Tabs(e, model, m, firstTab, focusedTarget)
                Spacer(Modifier.height(16.dp))
                Box(Modifier.fillMaxWidth().clip(Radius.card).background(m.paper).padding(20.dp)) {
                    when (e.tab) {
                        Tab.COLOUR -> ColourPanel(model, t, m)
                        Tab.WALLPAPER -> WallpaperPanel(model, t, m, pickPicture)
                        Tab.ICONS -> IconsPanel(model, t, m)
                        Tab.POINTER -> PointerPanel(model, t, m)
                        Tab.SOUND -> SoundPanel(t, m)
                    }
                }
                Spacer(Modifier.height(100.dp))
            }
        }
        Footer(model, e, m, onDesk, applyFocus, focusedTarget)
    }
    // Initial focus once per opened theme, and only once the window has focus: a request made before that is lost,
    // and the first key press would then land on the first control instead (§11).
    val windowFocused = androidx.compose.ui.platform.LocalWindowInfo.current.isWindowFocused
    var placed by remember(e.start.id, e.focusName) { mutableStateOf(false) }
    // In touch mode nothing clickable takes focus; place it when the window is in keyboard mode, as it is for anyone
    // who opened the theme from the keyboard.
    val keyboard = androidx.compose.ui.platform.LocalInputModeManager.current.inputMode ==
        androidx.compose.ui.input.InputMode.Keyboard
    LaunchedEffect(e.start.id, e.focusName, windowFocused, keyboard) {
        if (!windowFocused || placed) return@LaunchedEffect
        if (!keyboard) {
            android.util.Log.i(dev.openbook.themes.app.TAG, "RESULT editor ${t.id} focus=deferred (touch mode)")
            return@LaunchedEffect
        }
        placed = true
        kotlinx.coroutines.delay(50)
        val target = when {
            e.focusName && !t.builtIn -> "name"
            onDesk -> "tabs"
            else -> "apply"
        }
        val requester = when (target) {
            "name" -> nameFocus
            "tabs" -> firstTab
            else -> applyFocus
        }
        // A request can report success and still not hold (seen after a reboot: the first key then moved focus to
        // the first control). Ask again until the control really has focus.
        var tries = 0
        while (focusedTarget.value != target && tries < 20) {
            runCatching { requester.requestFocus() }
            tries++
            kotlinx.coroutines.delay(100)
        }
        android.util.Log.i(dev.openbook.themes.app.TAG,
            "RESULT editor ${t.id} focus=$target held=${focusedTarget.value == target} tries=$tries")
    }
}

@Composable
private fun NameField(name: String, m: Material, modifier: Modifier, onChange: (String) -> Unit) {
    var v by remember { mutableStateOf(TextFieldValue(name, TextRange(0, name.length))) }
    if (v.text != name) v = TextFieldValue(name, TextRange(name.length))
    BasicTextField(
        value = v,
        onValueChange = { nv -> v = nv; if (nv.text.length <= 64) onChange(nv.text) },
        singleLine = true,
        textStyle = Type.title.copy(color = m.ink),
        cursorBrush = SolidColor(m.s.primary),
        modifier = modifier
            .focusRing(Radius.row, 2.dp)
            .clip(Radius.row)
            .background(m.field)
            .padding(horizontal = 12.dp, vertical = 6.dp)
            .fillMaxWidth()
            .semantics { contentDescription = "Theme name" },
    )
}

@Composable
private fun Tabs(e: EditorState, model: ThemesModel, m: Material, firstTab: FocusRequester,
                 focusedTarget: androidx.compose.runtime.MutableState<String?>) {
    val t = e.draft
    val tabs = listOf(
        Triple(Tab.COLOUR, Icons.Outlined.Palette, "Colour" to (styleName(t.colour.style) + " · " +
            if (t.colour.fromWallpaper) "the wallpaper" else "a colour")),
        Triple(Tab.WALLPAPER, Icons.Outlined.Image, "Wallpaper" to wallpaperName(t.wallpaper.day)),
        Triple(Tab.ICONS, Icons.Outlined.Apps, "Icons" to (shapeName(t.icons.shape) + " · " +
            if (t.icons.style == IconStyle.MINIMAL) "Minimal" else "App icons")),
        Triple(Tab.POINTER, Icons.Outlined.Mouse, "Pointer" to (fillName(t.pointer.fill) + ", " +
            if (t.pointer.outline == Pointer.OUTLINE_BLACK) "black outline" else "white outline")),
        Triple(Tab.SOUND, Icons.Outlined.MusicNote, "Sound" to "OpenBook"),
    )
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        tabs.forEachIndexed { i, (tab, icon, label) ->
            val chosen = e.tab == tab
            Row(
                Modifier
                    .weight(1f)
                    .then(if (i == 0) Modifier.focusRequester(firstTab).onFocusChanged { f ->
                        if (f.isFocused) focusedTarget.value = "tabs"
                    } else Modifier)
                    .focusRing(Radius.card)
                    .clip(Radius.card)
                    .background(if (chosen) m.chosen else m.paper)
                    .clickable { model.editor = e.copy(tab = tab) }
                    .height(56.dp)
                    .padding(horizontal = 16.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(icon, null, Modifier.size(20.dp), tint = if (chosen) m.onChosen else m.ink)
                Spacer(Modifier.width(10.dp))
                Column {
                    Text(label.first, style = Type.tab, color = if (chosen) m.onChosen else m.ink)
                    Text(label.second, style = Type.meta, color = if (chosen) m.onChosen else m.softInk)
                }
            }
        }
    }
}

@Composable
private fun Footer(model: ThemesModel, e: EditorState, m: Material, onDesk: Boolean, applyFocus: FocusRequester,
                   focusedTarget: androidx.compose.runtime.MutableState<String?>) {
    val applying = model.applying
    val f = model.failure
    val changed = e.draft != e.start
    Row(
        Modifier.fillMaxWidth().height(72.dp).padding(horizontal = 32.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (f != null) {
            Icon(Icons.Filled.ErrorOutline, null, tint = m.s.error, modifier = Modifier.size(20.dp))
            Spacer(Modifier.width(8.dp))
            Text(buildAnnotatedString {
                withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append("${f.theme} wasn't applied. ") }
                append(if (f.rolledBack) "The ${partName(f.part)} couldn't be set, so nothing on your desk was changed."
                else "The ${partName(f.part)} couldn't be set, and Themes couldn't put back the " +
                    f.notRestored.joinToString(", ") { partName(it) } + ".")
            }, style = Type.menu, color = m.ink, modifier = Modifier.weight(1f))
        } else {
            Text("Nothing changes on your desk until you apply.", style = Type.meta, color = m.softInk,
                modifier = Modifier.weight(1f))
        }
        val busy = applying != null
        TextButton("Cancel", m, enabled = !busy) { model.leaveEditor() }
        Spacer(Modifier.width(8.dp))
        if (changed || e.isNew) {
            val own = !e.draft.builtIn && !e.isNew
            TonalButton(if (own) "Save" else "Save as…", m, enabled = !busy && e.draft.name.isNotBlank()) {
                model.save(asNew = !own)
            }
            Spacer(Modifier.width(8.dp))
        }
        val label = when {
            applying != null -> if (applying.second == 0) "Applying" else "Applying ${applying.first} of ${applying.second}"
            f != null -> "Try again"
            onDesk && !changed -> "On your desk"
            else -> "Apply"
        }
        FilledButton(label, m, enabled = !busy && !(onDesk && !changed), busy = busy,
            modifier = Modifier.focusRequester(applyFocus).onFocusChanged { f ->
                if (f.isFocused) focusedTarget.value = "apply" else if (focusedTarget.value == "apply") focusedTarget.value = null
            }) { model.apply() }
    }
}

// ----- the parts ---------------------------------------------------------------------------------------------------

private val PRESETS = listOf(
    "Indigo" to 0xFF4355B9.toInt(), "Violet" to 0xFF7A4CE0.toInt(), "Rose" to 0xFFFF7A9C.toInt(),
    "Amber" to 0xFFFFB38A.toInt(), "Teal" to 0xFF1F9E96.toInt(), "Moss" to 0xFF5B8C4A.toInt(),
)

fun styleName(s: ColourStyle) = recipe(dev.openbook.themes.model.BuiltIns.ALL[0].copy(
    colour = dev.openbook.themes.model.BuiltIns.ALL[0].colour.copy(style = s))).substringBefore(" · ")

fun wallpaperName(r: WallpaperRef) =
    r.builtinName?.substringBefore('-')?.replaceFirstChar { it.uppercase() } ?: "Your picture"

fun fillName(f: Int) = listOf("Black", "Green", "Red", "Pink", "Blue", "Purple").getOrElse(f) { "Black" }

@Composable
private fun ColourPanel(model: ThemesModel, t: Theme, m: Material) {
    Row {
        Column(Modifier.width(260.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Label("Colour from", m)
            Choice("The wallpaper", t.colour.fromWallpaper, m) { model.edit { it.copy(colour = it.colour.copy(seed = null)) } }
            Text("A colour", style = Type.menu, color = m.ink)
            Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                PRESETS.forEach { (name, seed) ->
                    Swatch(name, Color(seed), t.colour.seed == seed, m) {
                        model.edit { it.copy(colour = it.colour.copy(seed = seed)) }
                    }
                }
            }
        }
        Column(Modifier.weight(1f).padding(horizontal = 24.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Label("Style", m)
            // Each style's four colours for this theme's seed, from the platform's own palette code.
            val seed by androidx.compose.runtime.produceState(t.colour.seed ?: 0, t.colour.seed, t.wallpaper.day) {
                value = t.colour.seed ?: kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.Default) {
                    model.engine.platform.wallpapers.seed(t.wallpaper.day)
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                ColourStyle.entries.forEach { s ->
                    StyleTile(styleName(s), styleColours(seed, s), t.colour.style == s, m) {
                        model.edit { it.copy(colour = it.colour.copy(style = s)) }
                    }
                }
            }
            Text("These colours are a prediction. The laptop works out the real ones when you apply.", style = Type.meta,
                color = m.softInk)
        }
        Column(Modifier.width(260.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
            Label("Light and dark", m)
            Segmented(listOf("Light", "Dark", "Automatic"), t.colour.mode.ordinal, m) { i ->
                model.edit { it.copy(colour = it.colour.copy(mode = Mode.entries[i])) }
            }
            Label("Contrast", m)
            val levels = listOf(Contrast.DEFAULT, Contrast.MEDIUM, Contrast.HIGH)
            Segmented(listOf("Default", "Medium", "High"), levels.indexOf(t.colour.contrast), m) { i ->
                model.edit { it.copy(colour = it.colour.copy(contrast = levels[i])) }
            }
            if (t.colour.contrast == null) {
                Text("This theme leaves your contrast as it is.", style = Type.meta, color = m.softInk)
            }
        }
    }
}

/** Four colours of a style for a seed: primary, secondary and tertiary containers and the surface, light. */
private fun styleColours(seed: Int, style: ColourStyle): List<Color> {
    if (seed == 0) return List(4) { Color.LightGray }
    val scheme = com.android.systemui.monet.ColorScheme(seed, false,
        dev.openbook.themes.platform.ColourPart.styleInt(style.platformName), 0.0).materialScheme
    val d = com.google.ux.material.libmonet.dynamiccolor.MaterialDynamicColors()
    return listOf(d.primary(), d.primaryContainer(), d.tertiaryContainer(), d.surfaceContainerHigh())
        .map { Color(it.getArgb(scheme)) }
}

@Composable
private fun StyleTile(name: String, colours: List<Color>, chosen: Boolean, m: Material, onClick: () -> Unit) {
    Column(
        Modifier
            .width(84.dp)
            .focusRing(Radius.tile)
            .clip(Radius.tile)
            .background(if (chosen) m.chosen else m.paper)
            .border(if (chosen) 2.dp else 1.dp, if (chosen) m.s.primary else m.s.outlineVariant, Radius.tile)
            .clickable(onClick = onClick)
            .semantics { contentDescription = name }
            .padding(vertical = 10.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        androidx.compose.foundation.Canvas(Modifier.size(36.dp)) {
            colours.forEachIndexed { i, c ->
                drawArc(c, startAngle = -90f + 90f * i, sweepAngle = 90f, useCenter = true)
            }
        }
        Spacer(Modifier.height(6.dp))
        Text(name, style = Type.meta, color = if (chosen) m.onChosen else m.ink)
    }
}

@Composable
private fun WallpaperPanel(model: ThemesModel, t: Theme, m: Material, pickPicture: () -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Label("On your desk", m)
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Well("Day", t.wallpaper.day, model, m)
            Well("Night", t.wallpaper.night, model, m)
        }
        Text("The wallpaper changes when you apply the theme, not when dark theme turns on.", style = Type.meta,
            color = m.softInk)
        Label("OpenBook's", m)
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            Wallpapers.BUILTIN.forEach { name ->
                val pair = Wallpaper(WallpaperRef.builtin("$name-light"), WallpaperRef.builtin("$name-dark"))
                PictureTile(name.replaceFirstChar { it.uppercase() }, pair.day, t.wallpaper == pair, model, m) {
                    model.edit { it.copy(wallpaper = pair) }
                }
            }
        }
        Label("Yours", m)
        Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            val own = listOf(t.wallpaper.day, t.wallpaper.night).filter { !it.isBuiltin }.distinct()
            own.forEach { r -> PictureTile("Your picture", r, true, model, m) {} }
            TonalButton("Choose a picture…", m) { pickPicture() }
        }
    }
}

@Composable
private fun IconsPanel(model: ThemesModel, t: Theme, m: Material) {
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Label("Style", m)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Choice("App icons", t.icons.style == IconStyle.DEFAULT, m) {
                model.edit { it.copy(icons = it.icons.copy(style = IconStyle.DEFAULT)) }
            }
            Choice("Minimal", t.icons.style == IconStyle.MINIMAL, m) {
                model.edit { it.copy(icons = it.icons.copy(style = IconStyle.MINIMAL)) }
            }
        }
        Label("Shape", m)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Shapes.ALL.forEach { s ->
                Choice(shapeName(s), t.icons.shape == s, m) { model.edit { it.copy(icons = it.icons.copy(shape = s)) } }
            }
        }
        // The whole row is the switch: one stop for the keyboard, and the label toggles it too.
        Row(
            Modifier
                .focusRing(Radius.row)
                .clip(Radius.row)
                .toggleable(value = t.icons.names, role = androidx.compose.ui.semantics.Role.Switch) { on ->
                    model.edit { it.copy(icons = it.icons.copy(names = on)) }
                }
                .padding(vertical = 4.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text("Show app names", style = Type.menu, color = m.ink, modifier = Modifier.weight(1f))
            Switch(t.icons.names, onCheckedChange = null)
        }
    }
}

@Composable
private fun PointerPanel(model: ThemesModel, t: Theme, m: Material) {
    val p = t.pointer
    Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
        Label("Fill", m)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Pointer.FILLS.forEach { f ->
                val offered = Pointer.offered(f, p.outline)
                Swatch(fillName(f) + if (!offered) ": needs the white outline" else "", Color(DeskPainter.FILLS[f]),
                    p.fill == f, m, enabled = offered) {
                    model.edit { it.copy(pointer = it.pointer.copy(fill = f)) }
                }
            }
        }
        Label("Outline", m)
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            listOf(Pointer.OUTLINE_WHITE to "White", Pointer.OUTLINE_BLACK to "Black").forEach { (o, name) ->
                val offered = Pointer.offered(p.fill, o)
                Choice(name, p.outline == o, m, enabled = offered,
                    description = if (!offered) "$name: not with the black fill" else name) {
                    model.edit { it.copy(pointer = it.pointer.copy(outline = o)) }
                }
            }
        }
        Label("Size", m)
        Slider(p.scale, { v -> model.edit { it.copy(pointer = it.pointer.copy(scale = (v * 4).toInt() / 4f)) } },
            valueRange = Pointer.MIN_SCALE..Pointer.MAX_SCALE, steps = 5, modifier = Modifier.widthIn(max = 420.dp))
    }
}

@Composable
private fun SoundPanel(t: Theme, m: Material) {
    val context = LocalContext.current
    var playing by remember { mutableStateOf<String?>(null) }
    val player = remember { arrayOfNulls<MediaPlayer>(1) }
    DisposableEffect(Unit) { onDispose { player[0]?.release() } }
    val spec = remember(t.sound) { Sounds.spec(context, t.sound) }
    val uris = spec?.let { dev.openbook.themes.engine.Plan.fields(it) } ?: emptyMap()
    Column(Modifier.clip(Radius.tile).background(m.chosen).padding(16.dp).widthIn(max = 420.dp)) {
        Text("OpenBook", style = Type.name, color = m.onChosen)
        listOf("ringtone" to "Ringtone", "notification" to "Notification", "alarm" to "Alarm").forEach { (k, label) ->
            Row(verticalAlignment = Alignment.CenterVertically, modifier = Modifier.padding(top = 6.dp)) {
                Text(label, style = Type.menu, color = m.onChosen, modifier = Modifier.weight(1f))
                val on = playing == k
                IconAction(if (on) Icons.Filled.Stop else Icons.Filled.PlayArrow, if (on) "Stop $label" else "Play $label",
                    m, tint = m.onChosen) {
                    player[0]?.release(); player[0] = null
                    if (on) { playing = null } else uris[k]?.let { u ->
                        player[0] = runCatching { MediaPlayer.create(context, Uri.parse(u)) }.getOrNull()?.apply {
                            setOnCompletionListener { playing = null }
                            start()
                        }
                        playing = k
                    }
                }
            }
        }
        if (spec == null) Text("These sounds aren't on this system.", style = Type.meta, color = m.onChosen)
    }
}

// ----- the bar -----------------------------------------------------------------------------------------------------

@Composable
private fun BarView(model: ThemesModel, m: Material, modifier: Modifier) {
    val bar = model.bar
    val focus = remember { FocusRequester() }
    AnimatedVisibility(bar !is Bar.None, modifier, enter = fadeIn(), exit = fadeOut()) {
        Row(
            Modifier
                .widthIn(min = 520.dp)
                .height(56.dp)
                .clip(Radius.pill)
                .background(m.paper)
                .border(1.dp, m.s.outlineVariant, Radius.pill)
                .padding(start = 20.dp, end = 8.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            when (bar) {
                is Bar.Applied -> {
                    Icon(Icons.Filled.Check, null, tint = m.s.primary)
                    Spacer(Modifier.width(10.dp))
                    BarText(bar.name, " is on your desk.", bar.previous?.let { "Undo brings back $it." }, m)
                    TonalButton("Undo", m, enabled = model.applying == null, modifier = Modifier.focusRequester(focus)) {
                        model.undo()
                    }
                }
                is Bar.Undone -> BarText(bar.name, " is back on your desk.", null, m)
                is Bar.Dropped -> {
                    BarText("", "Your changes to ${bar.start.name.ifEmpty { "your theme" }} were dropped.", null, m)
                    TonalButton("Bring them back", m, modifier = Modifier.focusRequester(focus)) { model.bringBack(bar) }
                }
                is Bar.Deleted -> {
                    BarText(bar.theme.name, " was deleted.", null, m)
                    TonalButton("Undo", m, modifier = Modifier.focusRequester(focus)) { model.restore(bar.theme) }
                }
                Bar.None -> {}
            }
        }
    }
    val windowFocused = androidx.compose.ui.platform.LocalWindowInfo.current.isWindowFocused
    // As for Apply: nothing clickable takes focus in touch mode, so place it when the window is in keyboard mode.
    val keyboard = androidx.compose.ui.platform.LocalInputModeManager.current.inputMode ==
        androidx.compose.ui.input.InputMode.Keyboard
    LaunchedEffect(bar, windowFocused, keyboard) {
        if (windowFocused && keyboard && bar !is Bar.None && bar !is Bar.Undone) {
            kotlinx.coroutines.delay(50)
            runCatching { focus.requestFocus() }
        }
    }
}

@Composable
private fun androidx.compose.foundation.layout.RowScope.BarText(bold: String, rest: String, soft: String?, m: Material) {
    Column(Modifier.weight(1f).padding(end = 16.dp)) {
        Text(buildAnnotatedString {
            withStyle(SpanStyle(fontWeight = FontWeight.SemiBold)) { append(bold) }
            append(rest)
        }, style = Type.menu, color = m.ink)
        soft?.let { Text(it, style = Type.meta, color = m.softInk) }
    }
}

// ----- controls ----------------------------------------------------------------------------------------------------

@Composable
private fun Label(text: String, m: Material) =
    Text(text, style = Type.section, color = m.ink, modifier = Modifier.padding(top = 6.dp))

@Composable
private fun Chip(text: String, bg: Color, fg: Color, icon: ImageVector?) {
    Row(Modifier.height(24.dp).clip(Radius.pill).background(bg).padding(horizontal = 10.dp),
        verticalAlignment = Alignment.CenterVertically) {
        icon?.let { Icon(it, null, Modifier.size(14.dp), tint = fg); Spacer(Modifier.width(4.dp)) }
        Text(text, style = Type.metaStrong, color = fg)
    }
}

@Composable
fun IconAction(icon: ImageVector, description: String, m: Material, tint: Color = m.ink, onClick: () -> Unit) {
    Box(
        Modifier.size(36.dp).focusRing(CircleShape).clip(CircleShape).clickable(onClick = onClick)
            .semantics { contentDescription = description },
        contentAlignment = Alignment.Center,
    ) { Icon(icon, null, Modifier.size(20.dp), tint = tint) }
}

@Composable
private fun Choice(text: String, chosen: Boolean, m: Material, enabled: Boolean = true, description: String = text,
                   onClick: () -> Unit) {
    Box(
        Modifier
            .focusRing(Radius.tile)
            .clip(Radius.tile)
            .background(if (chosen) m.chosen else m.window)
            .then(if (chosen) Modifier.border(2.dp, m.s.primary, Radius.tile) else Modifier)
            .clickable(enabled = enabled, onClick = onClick)
            .semantics { contentDescription = description }
            .padding(horizontal = 14.dp, vertical = 10.dp),
    ) {
        Text(text, style = Type.chip, color = (if (chosen) m.onChosen else m.ink).copy(alpha = if (enabled) 1f else 0.38f))
    }
}

@Composable
private fun Swatch(name: String, colour: Color, chosen: Boolean, m: Material, enabled: Boolean = true,
                   onClick: () -> Unit) {
    Box(
        Modifier
            .size(36.dp)
            .focusRing(CircleShape)
            .clip(CircleShape)
            .background(if (enabled) colour else colour.copy(alpha = 0.3f))
            .then(if (chosen) Modifier.border(3.dp, m.s.primary, CircleShape) else Modifier)
            .clickable(enabled = enabled, onClick = onClick)
            .semantics { contentDescription = name },
    )
}

@Composable
private fun Segmented(options: List<String>, selected: Int, m: Material, onSelect: (Int) -> Unit) {
    Row(Modifier.height(36.dp).clip(Radius.pill).background(m.window)) {
        options.forEachIndexed { i, o ->
            Box(
                Modifier
                    .focusRing(Radius.pill)
                    .clip(Radius.pill)
                    .background(if (i == selected) m.chosen else Color.Transparent)
                    .clickable { onSelect(i) }
                    .padding(horizontal = 16.dp)
                    .height(36.dp),
                contentAlignment = Alignment.Center,
            ) { Text(o, style = Type.chip, color = if (i == selected) m.onChosen else m.ink) }
        }
    }
}

@Composable
private fun Well(label: String, r: WallpaperRef, model: ThemesModel, m: Material) {
    Column {
        PictureTile(label, r, false, model, m) {}
        Text(label + ": " + wallpaperName(r), style = Type.meta, color = m.softInk)
    }
}

@Composable
private fun PictureTile(name: String, r: WallpaperRef, chosen: Boolean, model: ThemesModel, m: Material,
                        onClick: () -> Unit) {
    val bm by androidx.compose.runtime.produceState<android.graphics.Bitmap?>(null, r) {
        value = kotlinx.coroutines.withContext(kotlinx.coroutines.Dispatchers.IO) {
            model.engine.platform.wallpapers.thumbnail(r, 320)
        }
    }
    Box(
        Modifier
            .size(128.dp, 80.dp)
            .focusRing(Radius.tile)
            .clip(Radius.tile)
            .background(m.window)
            .then(if (chosen) Modifier.border(2.dp, m.s.primary, Radius.tile) else Modifier)
            .clickable(onClick = onClick)
            .semantics { contentDescription = name },
    ) {
        bm?.let {
            androidx.compose.foundation.Image(it.asImageBitmapSafe(), null, Modifier.fillMaxSize(),
                contentScale = androidx.compose.ui.layout.ContentScale.Crop)
        }
    }
}

private fun android.graphics.Bitmap.asImageBitmapSafe() = asImageBitmap()

@Composable
fun TextButton(text: String, m: Material, enabled: Boolean = true, onClick: () -> Unit) {
    Box(
        Modifier.height(36.dp).focusRing().clip(Radius.pill).clickable(enabled = enabled, onClick = onClick)
            .padding(horizontal = 16.dp),
        contentAlignment = Alignment.Center,
    ) { Text(text, style = Type.chip, color = m.s.primary.copy(alpha = if (enabled) 1f else 0.38f)) }
}

@Composable
fun TonalButton(text: String, m: Material, enabled: Boolean = true, modifier: Modifier = Modifier, onClick: () -> Unit) {
    Box(
        modifier.height(36.dp).focusRing().clip(Radius.pill).background(m.chosen)
            .clickable(enabled = enabled, onClick = onClick).padding(horizontal = 16.dp),
        contentAlignment = Alignment.Center,
    ) { Text(text, style = Type.chip, color = m.onChosen.copy(alpha = if (enabled) 1f else 0.38f)) }
}

@Composable
fun FilledButton(text: String, m: Material, enabled: Boolean = true, busy: Boolean = false, modifier: Modifier = Modifier,
                 onClick: () -> Unit) {
    Row(
        modifier.height(36.dp).focusRing().clip(Radius.pill)
            .background(if (enabled || busy) m.s.primary else m.s.onSurface.copy(alpha = 0.12f))
            .clickable(enabled = enabled, onClick = onClick).padding(horizontal = 16.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (busy) {
            CircularProgressIndicator(Modifier.size(16.dp), color = m.s.onPrimary, strokeWidth = 2.dp)
            Spacer(Modifier.width(8.dp))
        }
        Text(text, style = Type.chip, color = if (enabled || busy) m.s.onPrimary else m.s.onSurface.copy(alpha = 0.38f))
    }
}
