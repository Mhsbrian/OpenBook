// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.rounded.CheckCircle
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import org.openbook.installer.InstallerViewModel
import org.openbook.installer.R

/**
 * Help, from the rail of every screen: what the wizard changes and when, and "Save report to USB" with where the
 * report went.
 */
@Composable
fun HelpDialog(vm: InstallerViewModel, onDismiss: () -> Unit) {
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(stringResource(R.string.help_title)) },
        text = {
            Column(Modifier.verticalScroll(rememberScrollState())) {
                Text(stringResource(R.string.help_body), style = Ob.type.body)
                Spacer(Modifier.height(12.dp))
                // Shifted by the button's own padding, so its icon lines up with the text around it.
                SaveReportButton(vm, Modifier.offset(x = (-14).dp))
                Text(
                    stringResource(R.string.report_help),
                    style = Ob.type.caption,
                    color = MaterialTheme.colorScheme.onSurfaceVariant,
                )
                ReportResult(vm, Modifier.padding(top = 12.dp))
            }
        },
        confirmButton = { TextActionButton(stringResource(R.string.action_close), onDismiss) },
    )
}

/** "Save report to USB" (Help, and a failed install). Off while an install runs: the daemon is busy with it. */
@Composable
fun SaveReportButton(vm: InstallerViewModel, modifier: Modifier = Modifier) {
    TextActionButton(
        stringResource(R.string.hw_save_report),
        onClick = vm::saveReport,
        modifier = modifier,
        icon = Icons.Rounded.Download,
        enabled = vm.canSaveReport,
        busy = vm.reportSaving,
    )
}

/** Where the report was saved, or why it wasn't; nothing until the person has asked for one. */
@Composable
fun ReportResult(vm: InstallerViewModel, modifier: Modifier = Modifier) {
    vm.reportPath?.let { path ->
        Notice(
            icon = Icons.Rounded.CheckCircle,
            iconTint = Ob.colors.success,
            modifier = modifier.semantics { liveRegion = LiveRegionMode.Polite },
        ) { Text(stringResource(R.string.hw_report_saved, path), style = Ob.type.body) }
    }
    vm.reportError?.let { error ->
        ErrorNotice(stringResource(R.string.hw_report_failed, errorSentence(error.code, error.message)), modifier)
    }
}
