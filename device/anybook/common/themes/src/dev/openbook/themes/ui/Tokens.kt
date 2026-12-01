// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Themes's design tokens (docs/themes-design.md §7): the system's own colours (Themes has none of its own, so after
// an apply its window takes the new look), Quire's and the launcher's type, spacing, radii, paper and the one focus
// ring. Colours are read again whenever the configuration changes, which an overlay change is.
package dev.openbook.themes.ui

import android.content.Context
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.ColorScheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.dynamicDarkColorScheme
import androidx.compose.material3.dynamicLightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.composed
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawOutline
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.translate
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue

object Type {
    val title = TextStyle(fontSize = 30.sp, lineHeight = 38.sp, fontWeight = FontWeight.Normal)
    val lead = TextStyle(fontSize = 15.sp, lineHeight = 22.sp, fontWeight = FontWeight.Normal)
    val name = TextStyle(fontSize = 15.sp, lineHeight = 22.sp, fontWeight = FontWeight.Medium)
    val field = TextStyle(fontSize = 16.sp, lineHeight = 24.sp)
    val menu = TextStyle(fontSize = 14.sp, lineHeight = 20.sp, fontWeight = FontWeight(450))
    val tab = TextStyle(fontSize = 14.sp, lineHeight = 20.sp, fontWeight = FontWeight.Medium)
    val chip = TextStyle(fontSize = 13.sp, lineHeight = 20.sp, fontWeight = FontWeight.Medium)
    val section = TextStyle(fontSize = 13.sp, lineHeight = 20.sp, fontWeight = FontWeight.SemiBold)
    val meta = TextStyle(fontSize = 12.sp, lineHeight = 16.sp)
    val metaStrong = TextStyle(fontSize = 12.sp, lineHeight = 16.sp, fontWeight = FontWeight.Medium)
}

object Radius {
    val card = RoundedCornerShape(16.dp)
    val tile = RoundedCornerShape(14.dp)
    val row = RoundedCornerShape(10.dp)
    val desk = RoundedCornerShape(20.dp)
    val pill = RoundedCornerShape(percent = 50)
}

/** Paper on the window, soft ink, and the chosen (tonal) state (§7.3, opaque: the window has no blur). */
class Material(val s: ColorScheme, val dark: Boolean) {
    val window get() = s.surfaceContainer
    val paper get() = if (dark) s.surfaceContainerHigh else s.surfaceContainerLowest
    val field get() = if (dark) s.surfaceContainerHighest else s.surfaceContainerLowest
    val ink get() = s.onSurface
    val softInk get() = s.onSurface.copy(alpha = 0.85f)
    val chosen get() = s.secondaryContainer
    val onChosen get() = s.onSecondaryContainer
    val hover get() = s.onSurface.copy(alpha = 0.08f)
}

@Composable
fun themesColours(context: Context = LocalContext.current): Pair<ColorScheme, Boolean> {
    val dark = isSystemInDarkTheme()
    val config = LocalConfiguration.current
    // An overlay change arrives as a configuration change (assetsPaths): read the system's colours again.
    return remember(config, config.assetsSeq, dark) {
        (if (dark) dynamicDarkColorScheme(context) else dynamicLightColorScheme(context)) to dark
    }
}

@Composable
fun ThemesTheme(content: @Composable () -> Unit) {
    val (scheme, _) = themesColours()
    MaterialTheme(colorScheme = scheme, content = content)
}

/** The one focus ring: 2 dp `primary`, [gap] outside the control (§7.2). Put it before the focusable modifier. */
fun Modifier.focusRing(shape: Shape = Radius.pill, gap: Dp = 2.dp): Modifier = composed {
    var focused by remember { mutableStateOf(false) }
    val primary = MaterialTheme.colorScheme.primary
    this
        .onFocusChanged { focused = it.hasFocus }
        .drawWithContent {
            drawContent()
            if (focused) {
                val g = gap.toPx()
                val w = 2.dp.toPx()
                val o = shape.createOutline(Size(size.width + 2 * g + w, size.height + 2 * g + w), layoutDirection, this)
                translate(-g - w / 2, -g - w / 2) { drawOutline(o, primary, style = Stroke(w)) }
            }
        }
}
