// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.WindowInsets
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.safeDrawing
import androidx.compose.foundation.layout.windowInsetsPadding
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import org.openbook.installer.InstallerViewModel
import org.openbook.installer.R
import org.openbook.installer.WizardStep

/**
 * The wizard: one screen per [WizardStep], and Help from the rail of every one. Escape and Back go back, except
 * while installing (and on Done).
 */
@Composable
fun InstallerApp(vm: InstallerViewModel, onClose: () -> Unit, onRestart: () -> Unit) {
    OpenBookTheme {
        Surface(
            color = MaterialTheme.colorScheme.surface,
            // The desktop window's caption bar and the IME are insets: keep the action row clear of both.
            modifier = Modifier.fillMaxSize().windowInsetsPadding(WindowInsets.safeDrawing),
        ) {
            WindowFitProvider {
                BackHandler(enabled = vm.step != WizardStep.START) { vm.back() }
                var help by rememberSaveable { mutableStateOf(false) }
                val rail = RailModel(
                    // True until the person confirms; after that the note has nothing to say.
                    note = if (vm.step <= WizardStep.CONFIRM) stringResource(R.string.rail_note_default) else null,
                    onHelp = { help = true },
                )
                when (vm.step) {
                    WizardStep.START -> StartScreen(vm, rail, onTry = onClose)
                    WizardStep.DISK -> if (vm.gappsPage) GappsScreen(vm, rail) else DiskScreen(vm, rail)
                    WizardStep.CONFIRM -> ConfirmScreen(vm, rail)
                    WizardStep.INSTALL -> InstallScreen(vm, rail)
                    WizardStep.DONE -> DoneScreen(vm, rail, onKeepTrying = onClose, onRestart = onRestart)
                }
                if (help) HelpDialog(vm) { help = false }
            }
        }
    }
}
