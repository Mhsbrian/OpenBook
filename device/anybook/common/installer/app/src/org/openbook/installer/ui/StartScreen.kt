// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.rounded.Contrast
import androidx.compose.material.icons.rounded.MotionPhotosOff
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.TextIncrease
import androidx.compose.material.icons.rounded.VerifiedUser
import androidx.compose.material3.FilterChip
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.draw.drawBehind
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.openbook.installer.InstallBlocker
import org.openbook.installer.InstallerViewModel
import org.openbook.installer.Load
import org.openbook.installer.R
import org.openbook.installer.WizardStep

/**
 * The first screen: Install (on to Disk) or Try (close the wizard; "Install OpenBook" stays in the taskbar), each
 * with one tap. Below them, the accessibility switches.
 */
@OptIn(ExperimentalLayoutApi::class)
@Composable
fun StartScreen(vm: InstallerViewModel, rail: RailModel, onTry: () -> Unit) {
    val blocker = vm.installBlocker
    // While `hello` is still on its way the card stays open: the Disk screen waits for that answer as well.
    val canInstall = blocker == InstallBlocker.NONE || blocker == InstallBlocker.CHECKING
    WizardScaffold(step = WizardStep.START, rail = rail, title = stringResource(R.string.choose_title)) {
        val installCard: @Composable (Modifier) -> Unit = { m ->
            ChoiceCard(
                install = true,
                title = stringResource(R.string.choose_install_title),
                body = stringResource(R.string.choose_install_body),
                enabled = canInstall,
                onClick = { vm.goTo(WizardStep.DISK) },
                modifier = m,
            )
        }
        val tryCard: @Composable (Modifier) -> Unit = { m ->
            ChoiceCard(
                install = false,
                title = stringResource(R.string.choose_try_title),
                body = stringResource(R.string.choose_try_body),
                enabled = true,
                onClick = onTry,
                modifier = m,
            )
        }
        BoxWithConstraints(Modifier.fillMaxWidth()) {
            if (maxWidth >= 640.dp) {
                Row(horizontalArrangement = Arrangement.spacedBy(20.dp)) {
                    installCard(Modifier.weight(1f))
                    tryCard(Modifier.weight(1f))
                }
            } else {
                Column(verticalArrangement = Arrangement.spacedBy(16.dp)) {
                    installCard(Modifier.fillMaxWidth())
                    tryCard(Modifier.fillMaxWidth())
                }
            }
        }
        if (!canInstall) {
            Spacer(Modifier.height(16.dp))
            BlockerNotice(vm)
        }
        Spacer(Modifier.height(24.dp))
        SectionLabel(stringResource(R.string.a11y_section))
        FlowRow(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            A11yChip(stringResource(R.string.a11y_larger_text), Icons.Rounded.TextIncrease, vm.a11y.largerText) {
                vm.setLargerText(it)
            }
            A11yChip(stringResource(R.string.a11y_high_contrast), Icons.Rounded.Contrast, vm.a11y.highContrast) {
                vm.setHighContrast(it)
            }
            A11yChip(stringResource(R.string.a11y_reduce_motion), Icons.Rounded.MotionPhotosOff, vm.a11y.reduceMotion) {
                vm.setReduceMotion(it)
            }
        }
    }
}

/** One of the two choices: a button the size of a card. A tap acts at once; there is nothing to select first. */
@Composable
private fun ChoiceCard(
    install: Boolean,
    title: String,
    body: String,
    enabled: Boolean,
    onClick: () -> Unit,
    modifier: Modifier,
) {
    val cs = MaterialTheme.colorScheme
    val ext = Ob.colors
    val fit = LocalWindowFit.current
    val shape = RoundedCornerShape(28.dp)
    Column(
        modifier
            .focusRing(shape)
            .alpha(if (enabled) 1f else 0.55f)
            .clip(shape)
            .background(cs.surfaceContainerLow)
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick)
            // One node for automation and screen readers, named by the card's title ("Install OpenBook").
            .semantics { contentDescription = title },
    ) {
        Box(
            Modifier
                .fillMaxWidth()
                .height(if (fit.compact) 170.dp else 210.dp)
                .drawBehind {
                    drawRect(if (ext.dark) cs.surfaceContainerHigh else cs.surfaceContainer)
                    if (ext.dark) {
                        drawRect(
                            Brush.radialGradient(
                                listOf(Color(0x595A6EE6), Color.Transparent),
                                center = Offset(size.width * 0.3f, size.height * 0.3f),
                                radius = 240.dp.toPx(),
                            ),
                        )
                    } else {
                        val (a, b) = if (install) Color(0xFFDCD3FF) to Color(0xFFFFDCE8) else Color(0xFFCFE0FF) to Color(0xFFD9F3EC)
                        drawRect(
                            Brush.radialGradient(
                                listOf(a, a.copy(alpha = 0f)),
                                center = Offset(size.width * 0.28f, size.height * 0.28f),
                                radius = 220.dp.toPx(),
                            ),
                        )
                        drawRect(
                            Brush.radialGradient(
                                listOf(b, b.copy(alpha = 0f)),
                                center = Offset(size.width * 0.82f, size.height * 0.82f),
                                radius = 220.dp.toPx(),
                            ),
                        )
                    }
                }
                .clearAndSetSemantics {},
            contentAlignment = Alignment.Center,
        ) {
            ChoiceArt(install, Modifier.size(width = 250.dp, height = 150.dp))
        }
        Column(Modifier.padding(start = 24.dp, end = 24.dp, top = 20.dp, bottom = 22.dp)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(
                    title,
                    fontSize = 22.sp,
                    fontWeight = FontWeight.SemiBold,
                    letterSpacing = (-0.2).sp,
                    modifier = Modifier.weight(1f),
                )
                Spacer(Modifier.width(12.dp))
                Icon(Icons.AutoMirrored.Rounded.ArrowForward, contentDescription = null, tint = cs.primary)
            }
            Text(body, style = Ob.type.body, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 6.dp))
        }
    }
}

@Composable
private fun A11yChip(label: String, icon: ImageVector, on: Boolean, onChange: (Boolean) -> Unit) {
    FilterChip(
        selected = on,
        onClick = { onChange(!on) },
        label = { Text(label, fontSize = 13.5.sp, fontWeight = FontWeight.SemiBold) },
        leadingIcon = { Icon(icon, contentDescription = null, modifier = Modifier.size(19.dp)) },
        shape = RoundedCornerShape(12.dp),
        modifier = Modifier.heightIn(min = 36.dp).focusRing(RoundedCornerShape(12.dp)),
    )
}

/** Why installing is not possible in this session (trying always is): the one reason, and a retry where it helps. */
@Composable
fun BlockerNotice(vm: InstallerViewModel, modifier: Modifier = Modifier) {
    val text = when (vm.installBlocker) {
        InstallBlocker.UNREACHABLE -> stringResource(R.string.blocker_unreachable)
        InstallBlocker.NOT_LIVE -> stringResource(R.string.blocker_not_live)
        InstallBlocker.NO_SOURCE -> stringResource(
            R.string.blocker_no_source,
            sourceWhySentence((vm.hello as? Load.Ready)?.value?.source?.why),
        )
        InstallBlocker.CHECKING -> stringResource(R.string.blocker_checking)
        InstallBlocker.NONE -> return
    }
    Notice(
        icon = Icons.Rounded.VerifiedUser,
        color = MaterialTheme.colorScheme.surfaceContainerHigh,
        modifier = modifier.semantics { liveRegion = LiveRegionMode.Polite },
    ) {
        Column {
            Text(text, style = Ob.type.body)
            if (vm.installBlocker == InstallBlocker.UNREACHABLE) {
                TextActionButton(stringResource(R.string.action_check_again), vm::loadHello, icon = Icons.Rounded.Refresh)
            }
        }
    }
}
