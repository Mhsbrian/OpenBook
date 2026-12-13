// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.ArrowForward
import androidx.compose.material.icons.rounded.ExpandLess
import androidx.compose.material.icons.rounded.ExpandMore
import androidx.compose.material.icons.rounded.Lock
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material.icons.rounded.Storage
import androidx.compose.material.icons.rounded.Usb
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.SegmentedButton
import androidx.compose.material3.SegmentedButtonDefaults
import androidx.compose.material3.SingleChoiceSegmentedButtonRow
import androidx.compose.material3.Switch
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.alpha
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.collapse
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.disabled
import androidx.compose.ui.semantics.expand
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.openbook.installer.InstallBlocker
import org.openbook.installer.InstallLayout
import org.openbook.installer.InstallerViewModel
import org.openbook.installer.Load
import org.openbook.installer.PlanError
import org.openbook.installer.R
import org.openbook.installer.WizardStep
import org.openbook.installer.daemon.Disk

/**
 * The Disk step: pick the target disk (the boot stick is locked, S1) and how to install on it. Continue needs both,
 * and runs the read-only plan (S5) that Confirm shows. The layout choice and a refused plan stay above the action row
 * however long the disk list is: at 1280x800 two disks and the stick already fill the page.
 */
@Composable
fun DiskScreen(vm: InstallerViewModel, rail: RailModel) {
    val disks = vm.disks
    val selected = vm.selectedDiskInfo
    // "More options" starts open only when something in it is already on, so a choice made earlier is never out of
    // sight. Kept here, so looking for disks again does not close it.
    var moreOptions by rememberSaveable {
        mutableStateOf(vm.alongsideSetDefault || vm.selectedAddons.isNotEmpty() || vm.gappsWanted)
    }
    WizardScaffold(
        step = WizardStep.DISK,
        rail = rail,
        title = stringResource(R.string.disk_title),
        actionsTrailing = {
            TonalButton(stringResource(R.string.action_back), vm::back, icon = Icons.AutoMirrored.Rounded.ArrowBack)
            PrimaryButton(
                stringResource(R.string.action_continue),
                onClick = vm::continueFromDisk,
                enabled = vm.canPlan,
                busy = vm.planLoading,
                icon = Icons.AutoMirrored.Rounded.ArrowForward,
            )
        },
        pinned = if (selected == null && vm.planError == null) {
            null
        } else {
            {
                if (selected != null) LayoutChooser(vm, selected)
                vm.planError?.let { PlanErrorNotice(it, Modifier.padding(top = if (selected != null) 12.dp else 0.dp)) }
            }
        },
    ) {
        if (vm.installBlocker != InstallBlocker.NONE) {
            BlockerNotice(vm)
            Spacer(Modifier.height(16.dp))
        }
        when (disks) {
            is Load.Ready -> {
                val ordered = disks.value.sortedBy { if (it.bootDisk) 2 else if (it.selectable) 0 else 1 }
                Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    ordered.forEach { d -> DiskCard(d, selected = d.byId == vm.selectedDisk, onSelect = { vm.selectDisk(d) }) }
                }
                if (disks.value.none { it.selectable }) {
                    Spacer(Modifier.height(12.dp))
                    ErrorNotice(stringResource(R.string.disk_none))
                }
            }
            is Load.Failed -> ErrorNotice(errorSentence(disks.code, disks.message))
            else -> Row(verticalAlignment = Alignment.CenterVertically) {
                CircularProgressIndicator(Modifier.size(28.dp))
                Spacer(Modifier.width(16.dp))
                Text(stringResource(R.string.disk_loading), style = Ob.type.body)
            }
        }
        TextActionButton(
            stringResource(R.string.disk_rescan),
            onClick = vm::loadDisks,
            icon = Icons.Rounded.Refresh,
            enabled = disks !is Load.Loading,
            modifier = Modifier.padding(top = 6.dp),
        )
        if (selected != null) MoreOptions(vm, open = moreOptions, onOpenChange = { moreOptions = it })
    }
}

/** Partition bar parts in disk order, with the free space at the end. */
fun diskParts(d: Disk): List<BarPart> {
    val parts = d.partitions.sortedBy { it.start }.map { BarPart(partitionKind(it), it.bytes) }.toMutableList()
    if (parts.none { it.kind == "free" } && d.freeBytes > 0) parts += BarPart("free", d.freeBytes)
    return parts
}

/**
 * A disk: its model, its identity line (S2), what is on it, and for one that can't be picked the pill and the one
 * reason. The boot stick is listed too, locked.
 */
@Composable
private fun DiskCard(d: Disk, selected: Boolean, onSelect: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    val shape = RoundedCornerShape(24.dp)
    val locked = d.bootDisk
    val identity = identityLine(d)
    // One reason: what stops erasing, which asks least of a disk; what stops alongside only when erasing has none.
    val why = if (d.selectable) "" else whySentence(if (d.whole.why.isNullOrEmpty()) d.alongside else d.whole)
    val description = listOf(d.model, identity, why).filter { it.isNotEmpty() }.joinToString(", ")
    val interaction = if (d.selectable) {
        Modifier
            .selectable(selected = selected, role = Role.RadioButton, onClick = onSelect)
            .semantics { contentDescription = description }
    } else {
        Modifier.clearAndSetSemantics {
            contentDescription = description
            disabled()
        }
    }
    Column(
        Modifier
            .fillMaxWidth()
            .then(if (d.selectable) Modifier.focusRing(shape) else Modifier)
            .alpha(if (locked) 0.78f else if (!d.selectable) 0.7f else 1f)
            .clip(shape)
            .background(if (selected) lerp(cs.surfaceContainerLow, cs.primaryContainer, 0.3f) else cs.surfaceContainerLow)
            .then(if (selected) Modifier.border(2.5.dp, cs.primary, shape) else Modifier)
            .then(interaction)
            .padding(horizontal = 20.dp, vertical = 18.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Box(
                Modifier
                    .size(52.dp)
                    .clip(RoundedCornerShape(16.dp))
                    .background(if (d.selectable) cs.primaryContainer else cs.surfaceContainerHighest),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    if (d.bus == "usb" || locked) Icons.Rounded.Usb else Icons.Rounded.Storage,
                    contentDescription = null,
                    tint = if (d.selectable) cs.onPrimaryContainer else cs.onSurfaceVariant,
                    modifier = Modifier.size(28.dp),
                )
            }
            Spacer(Modifier.width(16.dp))
            Column(Modifier.weight(1f)) {
                Text(d.model, fontSize = 18.sp, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.2).sp)
                Text(identity, fontSize = 13.5.sp, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 3.dp))
            }
            Spacer(Modifier.width(10.dp))
            when {
                locked -> StatusPill(stringResource(R.string.disk_in_use), Tone.OFF, icon = Icons.Rounded.Lock)
                !d.selectable -> StatusPill(stringResource(R.string.disk_unavailable), Tone.OFF)
                else -> RadioButton(selected = selected, onClick = null)
            }
        }
        if (!locked && d.sizeBytes > 0) {
            val parts = diskParts(d)
            Spacer(Modifier.height(16.dp))
            UsageBar(parts)
            Spacer(Modifier.height(10.dp))
            UsageLegend(parts)
        }
        if (why.isNotEmpty()) {
            Text(why, style = Ob.type.caption, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 10.dp))
        }
        if (d.selectable && "external" in d.warnings) {
            Row(Modifier.padding(top = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                Icon(Icons.Rounded.Warning, null, tint = Ob.colors.warning, modifier = Modifier.size(18.dp))
                Spacer(Modifier.width(8.dp))
                Text(
                    stringResource(R.string.disk_warning_external),
                    style = Ob.type.caption,
                    color = cs.onSurfaceVariant,
                )
            }
        }
    }
}

/**
 * Erase the disk, or install next to what is on it. Neither is selected until the person picks one, on any disk
 * (S3); a layout the disk can't take is off, with its reason below: the two sizes when OpenBook doesn't fit.
 */
@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun LayoutChooser(vm: InstallerViewModel, d: Disk) {
    val cs = MaterialTheme.colorScheme
    val wholeLabel = stringResource(R.string.layout_whole)
    val alongsideLabel = if (d.alongside.ok) {
        stringResource(R.string.layout_alongside_free, bytesText(d.alongside.freeBytes))
    } else {
        stringResource(R.string.layout_alongside)
    }
    SingleChoiceSegmentedButtonRow(Modifier.widthIn(max = 640.dp).fillMaxWidth()) {
        SegmentedButton(
            selected = vm.layout == InstallLayout.WHOLE,
            onClick = { vm.selectLayout(InstallLayout.WHOLE) },
            enabled = d.whole.ok,
            shape = SegmentedButtonDefaults.itemShape(index = 0, count = 2),
            modifier = Modifier.heightIn(min = 48.dp).focusRing(RoundedCornerShape(50)),
        ) { Text(wholeLabel, maxLines = 1) }
        SegmentedButton(
            selected = vm.layout == InstallLayout.ALONGSIDE,
            onClick = { vm.selectLayout(InstallLayout.ALONGSIDE) },
            enabled = d.alongside.ok,
            shape = SegmentedButtonDefaults.itemShape(index = 1, count = 2),
            modifier = Modifier.heightIn(min = 48.dp).focusRing(RoundedCornerShape(50)),
        ) { Text(alongsideLabel, maxLines = 1) }
    }
    if (!d.whole.ok) {
        val reason = fitSentence(d.whole) ?: stringResource(R.string.layout_whole_unavailable, whySentence(d.whole))
        Text(reason, style = Ob.type.caption, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 8.dp))
    }
    if (!d.alongside.ok) {
        val reason = fitSentence(d.alongside)
            ?: stringResource(R.string.layout_alongside_unavailable, whySentence(d.alongside))
        Text(reason, style = Ob.type.caption, color = cs.onSurfaceVariant, modifier = Modifier.padding(top = 8.dp))
    }
}

/**
 * "More options", closed until asked for and all off by default: starting OpenBook first next to another system,
 * the app add-ons the stick carries (ANAL-210), and a Google apps package the user provides (ANAL-211), which has
 * its own page after this one.
 */
@Composable
private fun MoreOptions(vm: InstallerViewModel, open: Boolean, onOpenChange: (Boolean) -> Unit) {
    TextActionButton(
        stringResource(R.string.disk_more_options),
        onClick = { onOpenChange(!open) },
        icon = if (open) Icons.Rounded.ExpandLess else Icons.Rounded.ExpandMore,
        // Screen readers say "collapsed" or "expanded" from these actions.
        modifier = Modifier.padding(top = 6.dp).semantics {
            if (open) {
                collapse {
                    onOpenChange(false)
                    true
                }
            } else {
                expand {
                    onOpenChange(true)
                    true
                }
            }
        },
    )
    if (!open) return
    if (vm.layout == InstallLayout.ALONGSIDE) {
        // S7: the boot order changes only with consent.
        OptionSwitch(
            stringResource(R.string.layout_set_default),
            stringResource(R.string.layout_set_default_detail),
            checked = vm.alongsideSetDefault,
            onChange = vm::setAlongsideDefault,
        )
    }
    for (a in vm.availableAddons) {
        val known = a.name == "microg"
        OptionSwitch(
            if (known) stringResource(R.string.addon_microg) else a.title,
            if (known) {
                stringResource(R.string.addon_microg_detail, bytesText(a.bytes))
            } else {
                stringResource(R.string.addon_detail, a.version, bytesText(a.bytes))
            },
            checked = a.name in vm.selectedAddons,
            onChange = { vm.setAddon(a.name, it) },
        )
    }
    OptionSwitch(
        stringResource(R.string.gapps_switch),
        stringResource(R.string.gapps_switch_detail),
        checked = vm.gappsWanted,
        onChange = vm::wantGapps,
    )
}

@Composable
private fun OptionSwitch(title: String, detail: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier
            .padding(top = 12.dp)
            .widthIn(max = 640.dp)
            .fillMaxWidth()
            .focusRing(RoundedCornerShape(16.dp))
            .clip(RoundedCornerShape(16.dp))
            .toggleable(value = checked, role = Role.Switch, onValueChange = onChange)
            .padding(horizontal = 4.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(title, style = Ob.type.body, fontWeight = FontWeight.SemiBold)
            Text(detail, style = Ob.type.caption, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        Spacer(Modifier.width(12.dp))
        Switch(checked = checked, onCheckedChange = null)
    }
}

/** A refused plan: when OpenBook does not fit, what it needs and what there is; otherwise the daemon's reason. */
@Composable
fun PlanErrorNotice(error: PlanError, modifier: Modifier = Modifier) {
    val fit = error.fit?.let { fitSentence(it) }
    ErrorNotice(fit ?: stringResource(R.string.plan_failed, error.message), modifier)
}
