// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import android.content.BroadcastReceiver
import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import androidx.compose.foundation.background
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
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.rounded.Badge
import androidx.compose.material.icons.rounded.ContentCopy
import androidx.compose.material.icons.rounded.DeleteForever
import androidx.compose.material.icons.rounded.Description
import androidx.compose.material.icons.rounded.Download
import androidx.compose.material.icons.rounded.Info
import androidx.compose.material.icons.rounded.Warning
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.DialogProperties
import kotlinx.coroutines.delay
import org.openbook.installer.InstallBlocker
import org.openbook.installer.InstallerViewModel
import org.openbook.installer.LocalFacts
import org.openbook.installer.Power
import org.openbook.installer.R
import org.openbook.installer.WizardStep
import org.openbook.installer.daemon.Plan

/**
 * The Confirm step: which disk (S2), what happens to what is on it, the lines that apply to this install, and the
 * button that starts it (S3). Pressing that button is the confirmation: the view model sends it with the disk's
 * by-id. So that it is never pressed by accident, keyboard focus starts on Back (Enter reaches the button only after
 * the person has moved the focus to it), and the button is off for the screen's first moment (a double click on the
 * button that stood in its place a screen earlier does not land on it). "Details" shows the plan (S5).
 */
@Composable
fun ConfirmScreen(vm: InstallerViewModel, rail: RailModel) {
    val plan = vm.plan
    if (plan == null) {
        // The plan was dropped (the disk list changed): pick the disk again.
        LaunchedEffect(Unit) { vm.goTo(WizardStep.DISK) }
        return
    }
    val whole = plan.layout != "alongside"
    val disk = vm.selectedDiskInfo?.takeIf { it.byId == plan.targetById }
    val model = plan.targetModel.ifEmpty { disk?.model.orEmpty() }
    // The line the person saw on the disk's card; from the plan alone if the disk list has moved on.
    val identity = if (disk != null) {
        identityLine(disk)
    } else {
        identityLine(plan.targetSizeBytes, plan.targetBus, plan.targetExternal, plan.targetSerial, plan.targetById)
    }
    val power = currentPower()
    var details by rememberSaveable { mutableStateOf(false) }
    val backFocus = remember { FocusRequester() }
    var armed by remember { mutableStateOf(false) }
    LaunchedEffect(Unit) {
        delay(ARM_DELAY_MS)
        armed = true
    }
    WizardScaffold(
        step = WizardStep.CONFIRM,
        rail = rail,
        title = stringResource(if (whole) R.string.confirm_title_whole else R.string.confirm_title_alongside, model),
        lede = identity,
        actionsLeading = {
            TextActionButton(
                stringResource(R.string.action_view_plan),
                onClick = { details = true },
                icon = Icons.Rounded.Description,
            )
        },
        actionsTrailing = {
            TonalButton(
                stringResource(R.string.action_back),
                vm::back,
                Modifier.focusRequester(backFocus),
                icon = Icons.AutoMirrored.Rounded.ArrowBack,
            )
            // Arriving by keyboard, the focus goes to Back: Enter pressed again (or held) goes back and starts nothing.
            LaunchedEffect(Unit) { backFocus.requestFocus() }
            DangerButton(
                if (whole) stringResource(R.string.action_erase_install) else stringResource(R.string.action_install),
                onClick = vm::startInstall,
                enabled = armed && vm.installBlocker == InstallBlocker.NONE,
                icon = if (whole) Icons.Rounded.DeleteForever else Icons.Rounded.Download,
            )
        },
    ) {
        if (whole) {
            if (plan.erases.isEmpty()) {
                // Not "empty": the disk may still hold data no partition table describes. Erasing is the same.
                Text(stringResource(R.string.confirm_erase_empty), style = Ob.type.body)
            } else {
                val parts = plan.before.map { BarPart(it.kind, it.bytes) }
                UsageBar(parts)
                Spacer(Modifier.height(10.dp))
                UsageLegend(parts)
            }
            Spacer(Modifier.height(18.dp))
            OutcomeBox(
                icon = Icons.Rounded.Warning,
                heading = stringResource(R.string.confirm_erase_heading),
                text = stringResource(R.string.confirm_erase_undo),
                container = MaterialTheme.colorScheme.errorContainer,
                onContainer = MaterialTheme.colorScheme.onErrorContainer,
                accent = MaterialTheme.colorScheme.error,
            )
        } else {
            val newBytes = plan.after.filter { it.kind == "openbook" }.sumOf { it.bytes }
            OutcomeBox(
                icon = Icons.Rounded.Info,
                heading = stringResource(R.string.confirm_keep_heading),
                text = stringResource(R.string.confirm_keep_uses, bytesText(newBytes)),
                container = MaterialTheme.colorScheme.primaryContainer,
                onContainer = MaterialTheme.colorScheme.onPrimaryContainer,
                accent = MaterialTheme.colorScheme.primary,
            )
        }
        Spacer(Modifier.height(16.dp))
        plan.gapps?.let { g ->  // the user's own Google apps package (ANAL-211)
            Notice(icon = Icons.Rounded.Warning, modifier = Modifier.padding(bottom = 10.dp).fillMaxWidth()) {
                Text(
                    stringResource(R.string.confirm_gapps, g.name.ifEmpty { g.file }, g.apps, bytesText(g.bytes)),
                    style = Ob.type.body,
                )
            }
        }
        plan.warnings.forEach { w ->
            planWarningSentence(w, alongside = !whole)?.let { WarningLine(it) }
        }
        if (plan.boot.nvram == "planned" && plan.boot.bootOrder == "last") {
            Notice(icon = Icons.Rounded.Info, modifier = Modifier.padding(bottom = 10.dp).fillMaxWidth()) {
                Text(bootOrderLastSentence(plan.keptSystem), style = Ob.type.body)
            }
        }
        batteryLine(power, whole)?.let { WarningLine(it, Modifier.semantics { liveRegion = LiveRegionMode.Polite }) }
    }
    if (details) PlanDialog(plan) { details = false }
}

/**
 * What to say about the battery (S8), or null. Erasing is never held up: on battery with Android's low-battery flag
 * set, the line says what running out of power would cost. Alongside is refused by the engine below 50 % on battery,
 * so the line says that before the button does; the button stays on, and the engine decides.
 */
@Composable
private fun batteryLine(power: Power, whole: Boolean): String? {
    val pct = power.batteryPct
    return when {
        !power.onBattery || pct == null -> null
        whole -> if (power.low) stringResource(R.string.plan_warning_battery, pct) else null
        else -> if (pct < ALONGSIDE_MIN_BATTERY_PCT) stringResource(R.string.error_power) else null
    }
}

/** The engine's S8 threshold for installing alongside on battery (PROTOCOL.md, apply). */
private const val ALONGSIDE_MIN_BATTERY_PCT = 50

/** How long the confirming button stays off after the screen appears: longer than any double click. */
private const val ARM_DELAY_MS = 1_000L

/**
 * The charger and the battery as Android reports them, followed while the screen is shown: the line goes when the
 * charger is plugged in.
 */
@Composable
private fun currentPower(): Power {
    val context = LocalContext.current
    var power by remember { mutableStateOf(LocalFacts.power(context)) }
    DisposableEffect(context) {
        val receiver = object : BroadcastReceiver() {
            override fun onReceive(c: Context, intent: Intent) {
                power = LocalFacts.power(intent)
            }
        }
        // A system broadcast; nothing outside the system may send it to this receiver.
        context.registerReceiver(receiver, IntentFilter(Intent.ACTION_BATTERY_CHANGED), Context.RECEIVER_NOT_EXPORTED)
        onDispose { context.unregisterReceiver(receiver) }
    }
    return power
}

/** The box that says what happens to the disk: red for erasing, calm for installing alongside. */
@Composable
private fun OutcomeBox(
    icon: ImageVector,
    heading: String,
    text: String,
    container: Color,
    onContainer: Color,
    accent: Color,
) {
    Row(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(24.dp))
            .background(container)
            .padding(horizontal = 22.dp, vertical = 20.dp),
    ) {
        Box(
            Modifier.size(44.dp).clip(RoundedCornerShape(14.dp)).background(accent.copy(alpha = 0.18f)),
            contentAlignment = Alignment.Center,
        ) {
            Icon(icon, contentDescription = null, tint = accent, modifier = Modifier.size(26.dp))
        }
        Spacer(Modifier.width(14.dp))
        Column(Modifier.weight(1f)) {
            Text(
                heading,
                fontSize = 17.sp,
                fontWeight = FontWeight.SemiBold,
                color = onContainer,
                modifier = Modifier.padding(top = 2.dp, bottom = 6.dp).semantics { heading() },
            )
            Text(text, fontSize = 14.5.sp, color = onContainer)
        }
    }
}

@Composable
private fun WarningLine(text: String, modifier: Modifier = Modifier) {
    Notice(
        icon = Icons.Rounded.Warning,
        color = Ob.colors.warningContainer,
        contentColor = Ob.colors.onWarningContainer,
        iconTint = Ob.colors.onWarningContainer,
        modifier = modifier.padding(bottom = 10.dp).fillMaxWidth(),
    ) { Text(text, style = Ob.type.body) }
}

/**
 * "Details": the dry-run plan (S5). How much is written to which disk, the disk's full by-id name, and every
 * operation the engine would run, in a monospace list.
 */
@Composable
private fun PlanDialog(plan: Plan, onDismiss: () -> Unit) {
    val cs = MaterialTheme.colorScheme
    AlertDialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false),
        modifier = Modifier.widthIn(min = 480.dp, max = 860.dp).padding(24.dp),
        title = { Text(stringResource(R.string.plan_title)) },
        text = {
            Column {
                Text(
                    stringResource(R.string.plan_summary, plan.targetModel, bytesText(plan.bytesToWrite)),
                    style = Ob.type.body,
                    color = cs.onSurfaceVariant,
                )
                Spacer(Modifier.height(12.dp))
                IdRow(plan.targetById)
                LazyColumn(
                    Modifier
                        .fillMaxWidth()
                        .heightIn(max = 420.dp)
                        .clip(RoundedCornerShape(14.dp))
                        .background(cs.surfaceContainerHigh)
                        .padding(12.dp),
                ) {
                    itemsIndexed(plan.operations) { i, op ->
                        Text("${i + 1}. ${op.text}", style = Ob.type.mono, modifier = Modifier.padding(vertical = 2.dp))
                    }
                }
            }
        },
        confirmButton = { TextActionButton(stringResource(R.string.action_close), onDismiss) },
    )
}

/** The disk's /dev/disk/by-id path, selectable, with a copy button. */
@Composable
private fun IdRow(byId: String) {
    val cs = MaterialTheme.colorScheme
    val context = LocalContext.current
    val path = stringResource(R.string.confirm_by_id_path, byId)
    val clipLabel = stringResource(R.string.confirm_copy_label)
    Row(
        Modifier
            .fillMaxWidth()
            .padding(bottom = 12.dp)
            .clip(RoundedCornerShape(16.dp))
            .background(cs.surfaceContainerLow)
            .padding(start = 16.dp, end = 4.dp, top = 4.dp, bottom = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(Icons.Rounded.Badge, contentDescription = null, tint = cs.onSurfaceVariant, modifier = Modifier.size(18.dp))
        Spacer(Modifier.width(10.dp))
        SelectionContainer(Modifier.weight(1f)) {
            Text(path, style = Ob.type.mono, color = cs.onSurface)
        }
        IconButton(
            onClick = {
                context.getSystemService(ClipboardManager::class.java)
                    ?.setPrimaryClip(ClipData.newPlainText(clipLabel, path))
            },
            modifier = Modifier.focusRing(RoundedCornerShape(50)),
        ) {
            Icon(Icons.Rounded.ContentCopy, contentDescription = stringResource(R.string.confirm_copy), tint = cs.onSurfaceVariant)
        }
    }
}
