// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer.ui

import android.content.res.Resources
import androidx.compose.runtime.Composable
import androidx.compose.ui.platform.LocalConfiguration
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import java.text.NumberFormat
import kotlin.math.abs
import org.openbook.installer.R
import org.openbook.installer.daemon.Disk
import org.openbook.installer.daemon.LayoutOption
import org.openbook.installer.daemon.Partition

/*
 * Everything the app renders from the daemon's ids, states and codes (PROTOCOL.md: "the app localises everything it
 * renders from ids and states"). Unknown codes fall back to the daemon's own text.
 */

private val SizeUnits =
    intArrayOf(R.string.size_b, R.string.size_kb, R.string.size_mb, R.string.size_gb, R.string.size_tb)

/** A size in the largest decimal unit that keeps it below 1000: the unit (an index into [SizeUnits]), and the value. */
private fun scaled(bytes: Long): Pair<Int, Double> {
    var value = abs(bytes).toDouble()
    var unit = 0
    while (value >= 999.5 && unit < SizeUnits.lastIndex) {
        value /= 1000.0
        unit++
    }
    return unit to value
}

/** The decimals that give [value] three significant digits. Plain bytes have none. */
private fun decimals(unit: Int, value: Double): Int = when {
    unit == 0 -> 0
    value < 9.995 -> 2
    value < 99.95 -> 1
    else -> 0
}

/** [value] of [unit] with up to [digits] decimals; [fixed] keeps trailing zeros ("16.0 GB"). */
private fun sizeText(res: Resources, unit: Int, value: Double, digits: Int, fixed: Boolean = false): String {
    val nf = NumberFormat.getNumberInstance(res.configuration.locales[0])
    nf.maximumFractionDigits = digits
    nf.minimumFractionDigits = if (fixed) digits else 0
    return res.getString(SizeUnits[unit], nf.format(value))
}

/** Decimal sizes with three significant digits, as in the design: 1.02 TB, 412 GB, 69 GB, 260 MB. */
fun formatBytes(res: Resources, bytes: Long): String {
    val (unit, value) = scaled(bytes)
    return sizeText(res, unit, value, decimals(unit, value))
}

@Composable
fun bytesText(bytes: Long): String {
    LocalConfiguration.current // re-read on locale changes
    return formatBytes(LocalContext.current.resources, bytes)
}

/**
 * Two sizes set against each other in one sentence: "needs 18.1 GB, this disk has 16.0 GB". In the same unit both
 * show the decimals of the first, so they compare at a glance; two different sizes that would still read the same
 * get more decimals until they differ.
 */
@Composable
private fun bytesTexts(first: Long, second: Long): Pair<String, String> {
    LocalConfiguration.current // re-read on locale changes
    val res = LocalContext.current.resources
    val (unit, a) = scaled(first)
    val (otherUnit, b) = scaled(second)
    if (unit != otherUnit) return formatBytes(res, first) to formatBytes(res, second)
    var digits = decimals(unit, a)
    while (true) {
        val textA = sizeText(res, unit, a, digits, fixed = true)
        val textB = sizeText(res, unit, b, digits, fixed = true)
        // Three decimals per unit step are every byte: nothing more to show after that.
        if (textA != textB || first == second || digits >= 3 * unit) return textA to textB
        digits++
    }
}

/**
 * A disk in one line, the same on its card and on Confirm (S2): "1.02 TB · NVMe · internal · serial …4F2A". The end
 * of the serial tells two drives of one model apart; a disk without a serial shows the end of its by-id name.
 */
@Composable
fun identityLine(sizeBytes: Long, bus: String, external: Boolean, serial: String, byId: String): String {
    val parts = mutableListOf(bytesText(sizeBytes))
    busLabel(bus).takeIf { it.isNotEmpty() }?.let { parts += it }
    parts += stringResource(if (external) R.string.disk_external else R.string.disk_internal)
    when {
        serial.isNotBlank() -> parts += stringResource(R.string.disk_serial_end, serial.trim().takeLast(4))
        byId.isNotBlank() -> parts += stringResource(R.string.disk_id_end, byId.trim().takeLast(4))
    }
    return parts.joinToString(stringResource(R.string.separator_dot))
}

@Composable
fun identityLine(d: Disk): String = identityLine(d.sizeBytes, d.bus, d.external, d.serial, d.byId)

/**
 * OpenBook does not fit: too_small (erasing) or no_space (alongside), with the size it needs and the size there is,
 * as the daemon measured them. Null for every other reason, and when the daemon gave no sizes.
 */
@Composable
fun fitSentence(option: LayoutOption): String? {
    if (option.needBytes <= 0L) return null
    val id = when (option.why) {
        "too_small" -> R.string.why_too_small
        "no_space" -> R.string.why_no_space
        else -> return null
    }
    val (need, have) = bytesTexts(option.needBytes, option.haveBytes)
    return stringResource(id, need, have)
}

/** Why a layout is not possible on a disk (`why` codes). */
@Composable
fun whySentence(option: LayoutOption): String = fitSentence(option) ?: when (val why = option.why) {
    null, "" -> ""
    "boot_disk" -> stringResource(R.string.why_boot_disk)
    "mounted" -> stringResource(R.string.why_mounted)
    "read_only" -> stringResource(R.string.why_read_only)
    "no_gpt" -> stringResource(R.string.why_no_gpt)
    "table_full" -> stringResource(R.string.why_table_full)
    "name_clash" -> stringResource(R.string.why_name_clash)
    "busy" -> stringResource(R.string.why_busy)
    else -> why
}

/** `source.why` when the stick cannot be installed from. */
@Composable
fun sourceWhySentence(why: String?): String = when (why) {
    null, "" -> stringResource(R.string.source_why_unknown)
    "no_manifest", "manifest_missing" -> stringResource(R.string.source_why_no_manifest)
    "no_install_data" -> stringResource(R.string.source_why_no_install_data)
    else -> why
}

/** A plan's warning as Confirm shows it; null for the ones it has no line for. */
@Composable
fun planWarningSentence(code: String, alongside: Boolean): String? = when (code) {
    // Erasing the disk, OpenBook starts through the standard fallback boot file either way: nothing to do or decide.
    "nvram_unavailable" -> if (alongside) stringResource(R.string.plan_warning_nvram_alongside) else null
    "external" -> stringResource(R.string.plan_warning_external)
    "encrypted_kept" -> stringResource(R.string.plan_warning_encrypted_kept)
    "encrypted_erased" -> stringResource(R.string.plan_warning_encrypted_erased)
    // Confirm has its own battery lines, from Android's reading.
    "battery" -> null
    "gapps_uncertified" -> stringResource(R.string.plan_warning_gapps_uncertified)
    "privapp_allowlist_not_enforced" -> stringResource(R.string.plan_warning_privapp_not_enforced)
    else -> code
}

/** Error codes of `plan` / `apply` that the user can act on. */
@Composable
fun errorSentence(code: String?, fallback: String?): String = when (code) {
    "unreachable" -> stringResource(R.string.error_unreachable)
    "busy" -> stringResource(R.string.error_busy)
    "no_source" -> stringResource(R.string.error_no_source)
    "no_target" -> stringResource(R.string.error_no_target)
    "not_eligible" -> stringResource(R.string.error_not_eligible)
    "plan_changed" -> stringResource(R.string.error_plan_changed)
    "power" -> stringResource(R.string.error_power)
    "no_gapps" -> stringResource(R.string.error_no_gapps)
    "gapps_not_confirmed" -> stringResource(R.string.error_gapps_not_confirmed)
    else -> fallback?.takeIf { it.isNotBlank() } ?: stringResource(R.string.error_generic)
}

@Composable
fun busLabel(bus: String): String = when (bus) {
    "nvme" -> stringResource(R.string.bus_nvme)
    "sata", "ata" -> stringResource(R.string.bus_sata)
    "usb" -> stringResource(R.string.bus_usb)
    "mmc", "emmc" -> stringResource(R.string.bus_mmc)
    "virtio" -> stringResource(R.string.bus_virtio)
    "scsi" -> stringResource(R.string.bus_scsi)
    "" -> ""
    else -> bus.uppercase()
}

/** Bar segment kinds: windows, linux, efi, openbook, other, free (PROTOCOL.md, plan before/after). */
fun partitionKind(p: Partition): String = when {
    p.type == "free" -> "free"
    p.os.equals("windows", ignoreCase = true) || p.type == "msreserved" || p.type == "msrecovery" -> "windows"
    p.type == "esp" || p.type == "xbootldr" -> "efi"
    p.os.equals("linux", ignoreCase = true) || p.type.startsWith("linux") || p.type == "luks" -> "linux"
    p.type == "android" -> "openbook"
    else -> "other"
}

@Composable
fun kindLabel(kind: String): String = when (kind) {
    "windows" -> stringResource(R.string.kind_windows)
    "linux" -> stringResource(R.string.kind_linux)
    "efi" -> stringResource(R.string.kind_efi)
    "openbook" -> stringResource(R.string.kind_openbook)
    "free" -> stringResource(R.string.kind_free)
    else -> stringResource(R.string.kind_other)
}

/** What the engine is doing in [step] (PROTOCOL.md, apply). */
@Composable
fun stepLabel(step: String): String = when (step) {
    "check_source" -> stringResource(R.string.step_check_source)
    "prepare_disk" -> stringResource(R.string.step_prepare_disk)
    "boot_images" -> stringResource(R.string.step_boot_images)
    "system" -> stringResource(R.string.step_system)
    "boot_entry" -> stringResource(R.string.step_boot_entry)
    "verify" -> stringResource(R.string.step_verify)
    "report" -> stringResource(R.string.step_report)
    else -> step
}

/** Without "Start OpenBook by default": OpenBook goes last in the firmware's boot order (owner decision 2026-10-17). */
@Composable
fun bootOrderLastSentence(system: String?): String = if (system != null) {
    stringResource(R.string.plan_boot_order_last_named, system)
} else {
    stringResource(R.string.plan_boot_order_last)
}
