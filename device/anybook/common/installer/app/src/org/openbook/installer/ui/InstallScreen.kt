// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.selection.SelectionContainer
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.rounded.ArrowBack
import androidx.compose.material.icons.automirrored.rounded.Article
import androidx.compose.material.icons.rounded.Refresh
import androidx.compose.material3.ExperimentalMaterial3ExpressiveApi
import androidx.compose.material3.LinearWavyProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.WavyProgressIndicatorDefaults
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import org.openbook.installer.InstallerViewModel
import org.openbook.installer.Load
import org.openbook.installer.R
import org.openbook.installer.WizardStep

/**
 * The Install step: `apply` / `attach` progress as one bar with the percent and the measured time left, what the
 * engine is doing now, and "Show details" for its log. A failed install says where it stopped, keeps its log open and
 * offers "Save report to USB".
 */
@OptIn(ExperimentalMaterial3ExpressiveApi::class)
@Composable
fun InstallScreen(vm: InstallerViewModel, rail: RailModel) {
    val st = vm.install
    val failure = st.failure
    val cs = MaterialTheme.colorScheme
    WizardScaffold(
        step = WizardStep.INSTALL,
        rail = rail,
        title = when {
            failure == null -> stringResource(R.string.install_title)
            failure.notStarted -> stringResource(R.string.install_title_not_started)
            else -> stringResource(R.string.install_title_failed)
        },
        actionsLeading = {
            if (failure != null) SaveReportButton(vm)
        },
        actionsTrailing = {
            TextActionButton(
                stringResource(if (st.showDetails) R.string.action_hide_details else R.string.action_show_details),
                onClick = vm::toggleDetails,
                icon = Icons.AutoMirrored.Rounded.Article,
            )
            if (failure != null && !st.running) {
                if (failure.notStarted) {
                    TonalButton(stringResource(R.string.action_back), vm::back, icon = Icons.AutoMirrored.Rounded.ArrowBack)
                } else {
                    TonalButton(stringResource(R.string.action_start_again), vm::back, icon = Icons.Rounded.Refresh)
                }
            }
        },
    ) {
        if (failure != null) {
            val stepName = failure.step?.let { stepLabel(it) }
            val text = when {
                failure.notStarted -> stringResource(R.string.install_not_started, errorSentence(failure.code, failure.message))
                failure.code == Load.UNREACHABLE -> stringResource(R.string.install_lost_contact)
                stepName != null -> stringResource(R.string.install_failed_at, stepName)
                else -> stringResource(R.string.install_failed)
            }
            ErrorNotice(text)
            if (!failure.notStarted && !failure.message.isNullOrBlank() && failure.code != Load.UNREACHABLE) {
                Text(
                    stringResource(R.string.install_error_detail, failure.message),
                    style = Ob.type.mono,
                    color = cs.onSurfaceVariant,
                    modifier = Modifier.padding(top = 10.dp),
                )
            }
            ReportResult(vm, Modifier.padding(top = 12.dp))
            Spacer(Modifier.height(18.dp))
        }
        if (failure?.notStarted != true) {
            ProgressHead(vm)
            val density = LocalDensity.current
            val stroke = with(density) { Stroke(width = 6.dp.toPx(), cap = StrokeCap.Round) }
            LinearWavyProgressIndicator(
                progress = { (st.pct / 100.0).toFloat().coerceIn(0f, 1f) },
                color = if (failure != null) cs.error else cs.primary,
                trackColor = (if (failure != null) cs.error else cs.primary).copy(alpha = 0.24f),
                stroke = stroke,
                trackStroke = stroke,
                amplitude = { p ->
                    if (vm.a11y.reduceMotion || failure != null || !st.running) 0f else WavyProgressIndicatorDefaults.indicatorAmplitude(p)
                },
                modifier = Modifier.fillMaxWidth().height(26.dp).padding(bottom = 4.dp),
            )
            if (failure == null) {
                // What the engine is doing now. The line is there from the start, so nothing jumps when it fills in.
                Text(
                    st.current?.let { stepLabel(it) }.orEmpty(),
                    style = Ob.type.body,
                    color = cs.onSurfaceVariant,
                    modifier = Modifier.padding(top = 10.dp).semantics { liveRegion = LiveRegionMode.Polite },
                )
            }
        }
        if (st.showDetails) {
            Spacer(Modifier.height(18.dp))
            LogPanel(vm)
        }
    }
}

@Composable
private fun ProgressHead(vm: InstallerViewModel) {
    val st = vm.install
    val cs = MaterialTheme.colorScheme
    val pct = st.pct.toInt().coerceIn(0, 100)
    val eta = when {
        st.reconnecting -> stringResource(R.string.install_reconnecting)
        st.failure != null -> ""
        st.etaSeconds == null -> stringResource(R.string.install_starting)
        st.etaSeconds!! < 60 -> stringResource(R.string.eta_less_than_minute)
        else -> {
            val m = (st.etaSeconds!! + 59) / 60
            pluralStringResource(R.plurals.eta_minutes_left, m, m)
        }
    }
    Row(Modifier.padding(top = 6.dp, bottom = 14.dp), verticalAlignment = Alignment.Bottom) {
        Text(
            stringResource(R.string.install_percent, pct),
            style = Ob.type.percent,
            color = if (st.failure != null) cs.error else cs.primary,
            modifier = Modifier.semantics { liveRegion = LiveRegionMode.Polite },
        )
        Spacer(Modifier.width(18.dp))
        Text(
            eta,
            fontSize = 16.sp,
            color = cs.onSurfaceVariant,
            modifier = Modifier.padding(bottom = 10.dp),
        )
    }
}

@Composable
private fun LogPanel(vm: InstallerViewModel) {
    val cs = MaterialTheme.colorScheme
    val lines = vm.install.log
    val state = rememberLazyListState()
    LaunchedEffect(lines.size) {
        if (lines.isNotEmpty()) state.scrollToItem(lines.size - 1)
    }
    Column(Modifier.fillMaxWidth()) {
        SectionLabel(stringResource(R.string.log_title))
        SelectionContainer {
            LazyColumn(
                state = state,
                modifier = Modifier
                    .fillMaxWidth()
                    .height(240.dp)
                    .clip(RoundedCornerShape(18.dp))
                    .background(cs.surfaceContainerHigh)
                    .padding(horizontal = 14.dp, vertical = 10.dp),
            ) {
                if (lines.isEmpty()) {
                    item { Text(stringResource(R.string.log_empty), style = Ob.type.mono, color = cs.onSurfaceVariant) }
                }
                items(lines) { line -> Text(line, style = Ob.type.mono, color = cs.onSurface) }
            }
        }
    }
}
