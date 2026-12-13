// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.FlowRowScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.RowScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.ScrollState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.Help
import androidx.compose.material.icons.rounded.Check
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.draw.drawWithContent
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.openbook.installer.R
import org.openbook.installer.WizardStep

/** Window size class for this app: the window is 840-1920 dp wide (G14 at density 240: 1920 x 1200 dp). */
data class WindowFit(val compact: Boolean, val wide: Boolean)

val LocalWindowFit = staticCompositionLocalOf { WindowFit(compact = false, wide = false) }

/** What the rail shows besides its steps: the note above Help (null: none), and what Help opens. */
class RailModel(val note: String?, val onHelp: () -> Unit)

/** The steps the rail lists. The first screen and Done are not steps. */
private val RailSteps = listOf(
    WizardStep.DISK to R.string.rail_disk,
    WizardStep.CONFIRM to R.string.rail_confirm,
    WizardStep.INSTALL to R.string.rail_install,
)

/** Measures the window once for every screen. */
@Composable
fun WindowFitProvider(content: @Composable () -> Unit) {
    BoxWithConstraints(Modifier.fillMaxSize()) {
        val fit = WindowFit(compact = maxWidth < 1040.dp || maxHeight < 680.dp, wide = maxWidth >= 1500.dp)
        CompositionLocalProvider(LocalWindowFit provides fit) { content() }
    }
}

/**
 * The frame of every screen: the step rail on the left, with Help; on the right the headline (under an overline and
 * above a lede, where a screen has them), scrollable content, and the action row, which always stays visible.
 * [pinned] sits between the two and stays visible as well: it is for what the action row waits for, so a small screen
 * or a long list can't put it out of sight.
 */
@Composable
fun WizardScaffold(
    step: WizardStep,
    rail: RailModel,
    title: String?,
    modifier: Modifier = Modifier,
    overline: String = "",
    lede: String? = null,
    actionsLeading: @Composable FlowRowScope.() -> Unit = {},
    actionsTrailing: @Composable RowScope.() -> Unit = {},
    pinned: (@Composable ColumnScope.() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    val fit = LocalWindowFit.current
    Row(modifier.fillMaxSize()) {
        StepRail(step, rail, Modifier.width(if (fit.compact) 236.dp else 286.dp).fillMaxHeight())
        ContentColumn(
            overline = overline,
            title = title,
            lede = lede,
            actionsLeading = actionsLeading,
            actionsTrailing = actionsTrailing,
            pinned = pinned,
            modifier = Modifier.weight(1f).fillMaxHeight(),
            content = content,
        )
    }
}

/** The right-hand column. */
@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun ContentColumn(
    overline: String,
    title: String?,
    lede: String?,
    modifier: Modifier = Modifier,
    actionsLeading: @Composable FlowRowScope.() -> Unit = {},
    actionsTrailing: @Composable RowScope.() -> Unit = {},
    pinned: (@Composable ColumnScope.() -> Unit)? = null,
    content: @Composable ColumnScope.() -> Unit,
) {
    val fit = LocalWindowFit.current
    val hPad: Dp = if (fit.compact) 32.dp else 56.dp
    val maxWidth = if (fit.wide) 1280.dp else Dp.Unspecified
    val scroll = rememberScrollState()
    Column(modifier.padding(start = hPad, end = hPad, top = if (fit.compact) 28.dp else 40.dp, bottom = 24.dp)) {
        Column(
            Modifier
                .weight(1f)
                .fillMaxWidth()
                .scrollbar(scroll)
                .verticalScroll(scroll),
        ) {
            Column(Modifier.widthIn(max = maxWidth)) {
                if (overline.isNotEmpty()) {
                    Text(
                        overline,
                        style = Ob.type.overline,
                        color = MaterialTheme.colorScheme.primary,
                        modifier = Modifier.padding(bottom = 10.dp),
                    )
                }
                if (title != null) {
                    Text(
                        title,
                        style = if (fit.compact) Ob.type.headline.copy(fontSize = 32.sp, lineHeight = 40.sp) else Ob.type.headline,
                        color = MaterialTheme.colorScheme.onSurface,
                        modifier = Modifier.padding(bottom = 10.dp).semantics { heading() },
                    )
                }
                if (lede != null) {
                    Text(
                        lede,
                        style = Ob.type.lede,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                        modifier = Modifier.widthIn(max = 680.dp).padding(bottom = 22.dp),
                    )
                }
                content()
            }
        }
        if (pinned != null) {
            // A line above it while more of the page is under it.
            val line = MaterialTheme.colorScheme.outlineVariant
            Column(
                Modifier
                    .fillMaxWidth()
                    .drawBehind {
                        if (scroll.canScrollForward) drawLine(line, Offset.Zero, Offset(size.width, 0f), 1.dp.toPx())
                    }
                    .padding(top = 14.dp)
                    .widthIn(max = maxWidth),
                content = pinned,
            )
        }
        Row(
            Modifier.fillMaxWidth().padding(top = 18.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            FlowRow(
                Modifier.weight(1f),
                horizontalArrangement = Arrangement.spacedBy(10.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp),
                itemVerticalAlignment = Alignment.CenterVertically,
                content = actionsLeading,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(12.dp), verticalAlignment = Alignment.CenterVertically) {
                actionsTrailing()
            }
        }
    }
}

/**
 * A scrollbar for a column that scrolls, drawn in the margin to its right and only while the column has more than
 * fits: without it nothing on a small screen says that a page goes on. Goes before `verticalScroll`.
 */
@Composable
private fun Modifier.scrollbar(state: ScrollState): Modifier {
    val color = MaterialTheme.colorScheme.onSurfaceVariant.copy(alpha = 0.45f)
    return drawWithContent {
        drawContent()
        val hidden = state.maxValue
        if (hidden <= 0 || hidden == Int.MAX_VALUE) return@drawWithContent
        val w = 5.dp.toPx()
        val h = (size.height * size.height / (size.height + hidden)).coerceAtLeast(32.dp.toPx())
        val y = (size.height - h) * state.value / hidden
        drawRoundRect(color, Offset(size.width + 12.dp.toPx(), y), Size(w, h), CornerRadius(w / 2f))
    }
}

/** The rail: the brand, the three steps, the note (on the screens that have one) and Help, on every screen. */
@Composable
fun StepRail(current: WizardStep, rail: RailModel, modifier: Modifier = Modifier) {
    val cs = MaterialTheme.colorScheme
    val border = cs.outlineVariant.copy(alpha = 0.45f)
    Column(
        modifier
            .background(cs.surfaceContainerLow)
            .drawBehind {
                drawLine(border, Offset(size.width - 0.5f, 0f), Offset(size.width - 0.5f, size.height), 1.dp.toPx())
            }
            .padding(start = 22.dp, end = 22.dp, top = 26.dp, bottom = 14.dp),
    ) {
        Row(Modifier.padding(start = 4.dp, bottom = 30.dp), verticalAlignment = Alignment.CenterVertically) {
            OpenBookMark(38.dp)
            Spacer(Modifier.width(12.dp))
            Column(Modifier.semantics(mergeDescendants = true) {}) {
                Text(
                    stringResource(R.string.brand_name),
                    fontSize = 23.sp,
                    fontWeight = FontWeight.SemiBold,
                    letterSpacing = (-0.4).sp,
                    color = cs.onSurface,
                )
                Text(
                    stringResource(R.string.brand_installer),
                    fontSize = 12.5.sp,
                    fontWeight = FontWeight.Medium,
                    color = cs.onSurfaceVariant,
                )
            }
        }
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState())) {
            RailSteps.forEachIndexed { i, (step, title) ->
                RailStep(stringResource(title), step, current, first = i == 0)
            }
        }
        rail.note?.let { note ->
            Spacer(Modifier.height(16.dp))
            Surface(
                color = cs.surfaceContainerHigh,
                contentColor = cs.onSurfaceVariant,
                shape = RoundedCornerShape(18.dp),
            ) {
                Row(Modifier.padding(horizontal = 16.dp, vertical = 14.dp)) {
                    Icon(Icons.Rounded.VerifiedUser, null, tint = cs.primary, modifier = Modifier.size(22.dp))
                    Spacer(Modifier.width(12.dp))
                    Text(note, fontSize = 13.sp, lineHeight = 18.sp)
                }
            }
        }
        Spacer(Modifier.height(8.dp))
        TextActionButton(stringResource(R.string.action_help), rail.onHelp, icon = Icons.AutoMirrored.Rounded.Help)
    }
}

/** One step: a dot (a check once the step is behind) and the step's name. Its state is read out, not only drawn. */
@Composable
private fun RailStep(label: String, step: WizardStep, current: WizardStep, first: Boolean) {
    val cs = MaterialTheme.colorScheme
    val done = step.ordinal < current.ordinal
    val now = step == current
    val connectorColor = if (step.ordinal <= current.ordinal) cs.primary else cs.outlineVariant
    val stateText = stringResource(
        when {
            now -> R.string.rail_state_current
            done -> R.string.rail_state_done
            else -> R.string.rail_state_upcoming
        },
    )
    val description = stringResource(R.string.rail_step_description, label, stateText)
    Row(
        Modifier
            .fillMaxWidth()
            .drawWithContent {
                drawContent()
                if (!first) {
                    val x = 20.dp.toPx()
                    drawLine(connectorColor, Offset(x, -9.dp.toPx()), Offset(x, 9.dp.toPx()), 2.dp.toPx())
                }
            }
            .clip(RoundedCornerShape(16.dp))
            .background(if (now) cs.primaryContainer.copy(alpha = 0.7f) else Color.Transparent)
            .padding(horizontal = 4.dp, vertical = 9.dp)
            .clearAndSetSemantics { contentDescription = description },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(34.dp), contentAlignment = Alignment.Center) {
            val dotModifier = when {
                now -> Modifier
                    .drawBehind { drawCircle(cs.primary.copy(alpha = 0.18f), radius = size.minDimension / 2f + 5.dp.toPx()) }
                    .background(cs.primary, CircleShape)
                done -> Modifier.background(cs.primary, CircleShape)
                else -> Modifier.background(cs.surfaceContainerLow, CircleShape).border(2.dp, cs.outlineVariant, CircleShape)
            }
            Box(Modifier.size(32.dp).then(dotModifier), contentAlignment = Alignment.Center) {
                when {
                    done -> Icon(Icons.Rounded.Check, null, tint = cs.onPrimary, modifier = Modifier.size(19.dp))
                    now -> Box(Modifier.size(10.dp).background(cs.onPrimary, CircleShape))
                }
            }
        }
        Spacer(Modifier.width(14.dp))
        Text(
            label,
            fontSize = 15.sp,
            fontWeight = if (done || now) FontWeight.SemiBold else FontWeight.Medium,
            color = if (done || now) cs.onSurface else cs.onSurfaceVariant,
        )
    }
}
