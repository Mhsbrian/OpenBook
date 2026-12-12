// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.RestartAlt
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.openbook.installer.InstallerViewModel
import org.openbook.installer.R
import org.openbook.installer.WizardStep
import org.openbook.installer.daemon.InstallResult

/**
 * Done: the install passed the engine's read-back check (S9; one that doesn't ends as a failed install). What to do
 * now, a line about starting OpenBook only when that takes a step from the person, then "Keep trying" or "Restart
 * now".
 */
@Composable
fun DoneScreen(vm: InstallerViewModel, rail: RailModel, onKeepTrying: () -> Unit, onRestart: () -> Unit) {
    val fit = LocalWindowFit.current
    WizardScaffold(
        step = WizardStep.DONE,
        rail = rail,
        title = null,
        actionsTrailing = {
            OutlinedPillButton(stringResource(R.string.action_keep_trying), onKeepTrying)
            PrimaryButton(
                stringResource(R.string.action_restart),
                onClick = onRestart,
                icon = Icons.Rounded.RestartAlt,
                iconAfter = false,
                big = true,
            )
        },
    ) {
        if (fit.compact) {
            Column {
                CookieCheck(150.dp, Modifier.padding(start = 20.dp, top = 12.dp, bottom = 28.dp))
                Summary(vm)
            }
        } else {
            Row(Modifier.fillMaxWidth().padding(top = 40.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(Modifier.width(300.dp), contentAlignment = Alignment.Center) { CookieCheck(240.dp) }
                Spacer(Modifier.width(38.dp))
                Box(Modifier.weight(1f)) { Summary(vm) }
            }
        }
    }
}

@Composable
private fun Summary(vm: InstallerViewModel) {
    val cs = MaterialTheme.colorScheme
    Column(Modifier.widthIn(max = 640.dp)) {
        Text(
            stringResource(R.string.done_title),
            style = Ob.type.headline.copy(fontSize = 46.sp, lineHeight = 54.sp),
            modifier = Modifier
                .padding(bottom = 10.dp)
                .semantics {
                    heading()
                    liveRegion = LiveRegionMode.Polite
                },
        )
        Text(
            stringResource(R.string.done_lede),
            style = Ob.type.lede,
            color = cs.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 22.dp),
        )
        vm.install.result?.let { BootLine(it, vm.install.layout, vm.install.keptSystem) }
    }
}

/**
 * How to start OpenBook, shown only when a restart alone does not: the firmware's boot menu is needed, or another
 * system stays the default. Nothing when OpenBook simply starts.
 */
@Composable
private fun BootLine(result: InstallResult, layout: String?, keptSystem: String?) {
    val ext = Ob.colors
    val entry = result.nvramEntry.orEmpty()
    // No firmware entry could be written. Erasing the disk, OpenBook still starts through the fallback boot file;
    // next to another system, or without that file, the firmware's boot menu is the way in.
    val nvramMissing = result.nvram == "unavailable" || result.nvram == "failed"
    val needsFirmwareMenu = nvramMissing && (!result.fallbackPath || layout == "alongside")
    // An entry was made, but it is outside the boot order (BootOrder could not be written) or last in it (the other
    // system stays the default: the person did not ask to change that).
    val entryOutside = result.nvram == "created" && result.bootOrder == "failed"
    val entryLast = result.nvram == "created" && result.bootOrder == "last"
    val text = when {
        needsFirmwareMenu -> stringResource(R.string.done_boot_firmware_menu)
        entryOutside -> stringResource(R.string.done_boot_entry_not_in_order, entry)
        entryLast -> if (keptSystem != null) {
            stringResource(R.string.done_boot_entry_last_named, entry, keptSystem)
        } else {
            stringResource(R.string.done_boot_entry_last, entry)
        }
        else -> return
    }
    // Something went differently from what was asked for: the warning colours. A default left as chosen: plain.
    if (needsFirmwareMenu || entryOutside) {
        Notice(
            icon = Icons.Rounded.Info,
            color = ext.warningContainer,
            contentColor = ext.onWarningContainer,
            iconTint = ext.onWarningContainer,
            modifier = Modifier.fillMaxWidth(),
        ) { Text(text, style = Ob.type.body) }
    } else {
        Notice(icon = Icons.Rounded.Info, modifier = Modifier.fillMaxWidth()) { Text(text, style = Ob.type.body) }
    }
}
