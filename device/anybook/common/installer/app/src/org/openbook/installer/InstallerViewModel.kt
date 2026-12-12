// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer

import android.app.Application
import android.net.Uri
import android.provider.OpenableColumns
import android.util.Log
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableDoubleStateOf
import androidx.compose.runtime.mutableLongStateOf
import androidx.compose.runtime.mutableStateListOf
import androidx.compose.runtime.mutableStateMapOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import java.io.IOException
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import org.openbook.installer.daemon.Addon
import org.openbook.installer.daemon.DaemonClient
import org.openbook.installer.daemon.DaemonException
import org.openbook.installer.daemon.Disk
import org.openbook.installer.daemon.GappsCheck
import org.openbook.installer.daemon.Hello
import org.openbook.installer.daemon.INSTALL_STEPS
import org.openbook.installer.daemon.InstallEvent
import org.openbook.installer.daemon.InstallResult
import org.openbook.installer.daemon.JobStatus
import org.openbook.installer.daemon.LayoutOption
import org.openbook.installer.daemon.Parse
import org.openbook.installer.daemon.Plan
import org.openbook.installer.daemon.text

/** The wizard's screens, in order. The rail lists DISK, CONFIRM and INSTALL. */
enum class WizardStep { START, DISK, CONFIRM, INSTALL, DONE }

/**
 * A daemon call's state. [Failed.code] is the protocol's error code, or [UNREACHABLE]; [Failed.reply] is the daemon's
 * refusal, when it sent one.
 */
sealed interface Load<out T> {
    data object Idle : Load<Nothing>
    data object Loading : Load<Nothing>
    data class Ready<T>(val value: T) : Load<T>
    data class Failed(val code: String, val message: String, val reply: JSONObject? = null) : Load<Nothing>

    companion object {
        const val UNREACHABLE = "unreachable"
    }
}

val <T> Load<T>.valueOrNull: T? get() = (this as? Load.Ready<T>)?.value

/** Why the install path is not available in this session (the Try path always is). */
enum class InstallBlocker { NONE, CHECKING, UNREACHABLE, NOT_LIVE, NO_SOURCE }

enum class InstallLayout(val id: String) { WHOLE("whole"), ALONGSIDE("alongside") }

/** A refused `plan`. [fit] is set when OpenBook does not fit the disk, with the size it needs and the size there is. */
data class PlanError(val message: String, val fit: LayoutOption?)

data class InstallFailure(
    /** True when the engine refused before writing anything (plan_changed, confirm_mismatch, power, ...). */
    val notStarted: Boolean,
    val step: String?,
    val code: String?,
    val message: String?,
)

/** What the Install and Done screens show; observable Compose state. */
class InstallState {
    val steps = mutableStateMapOf<String, String>()
    var current by mutableStateOf<String?>(null)
    var pct by mutableDoubleStateOf(0.0)
    var etaSeconds by mutableStateOf<Int?>(null)
    val log = mutableStateListOf<String>()
    var running by mutableStateOf(false)
    var reconnecting by mutableStateOf(false)
    var result by mutableStateOf<InstallResult?>(null)
    var failure by mutableStateOf<InstallFailure?>(null)
    var showDetails by mutableStateOf(false)
    var layout by mutableStateOf<String?>(null)
    var targetModel by mutableStateOf<String?>(null)

    /** The one system kept next to OpenBook ("Windows"), for the Done screen's boot entry text. */
    var keptSystem by mutableStateOf<String?>(null)
    internal var sawEvent = false

    fun reset() {
        steps.clear()
        INSTALL_STEPS.forEach { steps[it] = "pending" }
        current = null
        pct = 0.0
        etaSeconds = null
        log.clear()
        result = null
        failure = null
        showDetails = false
        sawEvent = false
    }

    fun restore(job: JobStatus) {
        reset()
        steps.putAll(job.steps)
        current = job.step
        pct = job.pct
    }
}

/** Remembered for the process lifetime: a reopened window shows the install that ran, with its layout and disk. */
private object Session {
    var installLayout: String? = null
    var installModel: String? = null
    var installKeptSystem: String? = null
}

class InstallerViewModel(app: Application) : AndroidViewModel(app) {
    private val client = DaemonClient()
    private val context get() = getApplication<Application>()

    var step by mutableStateOf(WizardStep.START)
        private set

    // Daemon state
    var hello by mutableStateOf<Load<Hello>>(Load.Idle)
        private set
    var disks by mutableStateOf<Load<List<Disk>>>(Load.Idle)
        private set

    // Start
    var a11y by mutableStateOf(AccessibilitySettings.State(largerText = false, highContrast = false, reduceMotion = false))
        private set

    // Help, and a failed install: the report on the USB stick
    var reportSaving by mutableStateOf(false)
        private set
    var reportPath by mutableStateOf<String?>(null)
        private set
    var reportError by mutableStateOf<Load.Failed?>(null)
        private set

    // Disk
    var selectedDisk by mutableStateOf<String?>(null)
        private set
    /** Erase or alongside. Never chosen for the person (S3): null until they pick, and again when the disk changes. */
    var layout by mutableStateOf<InstallLayout?>(null)
        private set
    /** S7: changing the firmware's boot order on a disk that keeps another OS needs consent. */
    var alongsideSetDefault by mutableStateOf(false)
        private set
    /** App add-ons the user ticked (ANAL-210): off by default; none means the plan is exactly as before add-ons. */
    var selectedAddons by mutableStateOf<Set<String>>(emptySet())
        private set

    // Google apps package the user brings (ANAL-211): an advanced step after the disk choice, off by default.
    /** The disk screen's "advanced" switch; off: the plan is exactly as before this step existed. */
    var gappsWanted by mutableStateOf(false)
        private set
    /** The step's own page, shown inside the Disk step (the rail keeps its steps). */
    var gappsPage by mutableStateOf(false)
        private set
    var gappsCheck by mutableStateOf<Load<GappsCheck>>(Load.Idle)
        private set
    var gappsReceived by mutableLongStateOf(0L)
        private set
    var gappsTotal by mutableLongStateOf(0L)
        private set
    /** The user read that the system will not be certified, and agreed (the daemon refuses the step without it). */
    var gappsConfirmed by mutableStateOf(false)
        private set
    private var gappsJob: Job? = null

    var plan by mutableStateOf<Plan?>(null)
        private set
    private var planKey: String? = null
    var planLoading by mutableStateOf(false)
        private set
    var planError by mutableStateOf<PlanError?>(null)
        private set
    private var planJob: Job? = null

    // Install, Done
    val install = InstallState()
    private var installJob: Job? = null

    init {
        viewModelScope.launch {
            a11y = withContext(Dispatchers.IO) { AccessibilitySettings.read(context) }
        }
        loadHello()
    }

    override fun onCleared() {
        client.close()
    }

    // -----------------------------------------------------------------------------------------------------------
    // Navigation
    // -----------------------------------------------------------------------------------------------------------

    val canGoBack: Boolean
        get() = when (step) {
            WizardStep.START, WizardStep.DONE -> false
            WizardStep.INSTALL -> install.failure != null && !install.running
            else -> true
        }

    fun goTo(target: WizardStep) {
        step = target
        if (target == WizardStep.DISK) loadDisks()
    }

    fun back() {
        if (!canGoBack) return
        when (step) {
            WizardStep.DISK -> if (gappsPage) gappsPage = false else goTo(WizardStep.START)
            WizardStep.CONFIRM -> {
                gappsPage = gappsWanted
                goTo(WizardStep.DISK)
            }
            WizardStep.INSTALL -> {
                val f = install.failure
                if (f?.notStarted == true && f.code != "plan_changed" && plan != null) {
                    goTo(WizardStep.CONFIRM)
                } else {
                    invalidatePlan()
                    goTo(WizardStep.DISK)
                }
            }
            else -> {}
        }
    }

    // -----------------------------------------------------------------------------------------------------------
    // hello
    // -----------------------------------------------------------------------------------------------------------

    val installBlocker: InstallBlocker
        get() = when (val h = hello) {
            Load.Idle, Load.Loading -> InstallBlocker.CHECKING
            is Load.Failed -> InstallBlocker.UNREACHABLE
            is Load.Ready -> when {
                !h.value.live -> InstallBlocker.NOT_LIVE
                !h.value.source.ok -> InstallBlocker.NO_SOURCE
                else -> InstallBlocker.NONE
            }
        }

    fun loadHello() {
        if (hello is Load.Loading) return
        hello = Load.Loading
        viewModelScope.launch {
            hello = call { Parse.hello(client.request("hello", timeoutMs = 15_000)) }
            val job = hello.valueOrNull?.job ?: return@launch
            // An install ran in this boot (the window was closed, or the app restarted): show it.
            if (!install.running && install.result == null && install.failure == null) {
                install.restore(job)
                install.layout = Session.installLayout
                install.targetModel = Session.installModel
                install.keptSystem = Session.installKeptSystem
                step = WizardStep.INSTALL
                val result = job.result
                if (job.running || result == null) runStream(null) else finish(result, "attach")
            }
        }
    }

    // -----------------------------------------------------------------------------------------------------------
    // Start: accessibility
    // -----------------------------------------------------------------------------------------------------------

    fun setLargerText(on: Boolean) = updateA11y(a11y.copy(largerText = on)) {
        AccessibilitySettings.setLargerText(context, on)
    }

    fun setHighContrast(on: Boolean) = updateA11y(a11y.copy(highContrast = on)) {
        AccessibilitySettings.setHighContrast(context, on)
    }

    fun setReduceMotion(on: Boolean) = updateA11y(a11y.copy(reduceMotion = on)) {
        AccessibilitySettings.setReduceMotion(context, on)
    }

    private fun updateA11y(next: AccessibilitySettings.State, write: () -> Boolean) {
        val previous = a11y
        a11y = next
        viewModelScope.launch {
            if (!withContext(Dispatchers.IO) { write() }) a11y = previous
        }
    }

    // -----------------------------------------------------------------------------------------------------------
    // Help: the report on the USB stick
    // -----------------------------------------------------------------------------------------------------------

    /** Not while an install runs: the daemon is busy with it, and the stream holds the connection. */
    val canSaveReport: Boolean get() = !install.running

    /**
     * "Save report to USB": the daemon writes its hardware list to the stick, with the display, the touchpad and the
     * battery as Android reports them (the daemon cannot read those).
     */
    fun saveReport() {
        if (reportSaving || !canSaveReport) return
        reportSaving = true
        reportPath = null
        reportError = null
        viewModelScope.launch {
            val app = LocalFacts.reportJson(context)
            val saved = call {
                client.request("save_report", timeoutMs = SAVE_REPORT_TIMEOUT_MS) { put("app", app) }.text("path")
            }
            when (saved) {
                is Load.Ready -> reportPath = saved.value
                is Load.Failed -> reportError = saved
                else -> {}
            }
            reportSaving = false
        }
    }

    // -----------------------------------------------------------------------------------------------------------
    // Disk
    // -----------------------------------------------------------------------------------------------------------

    fun loadDisks() {
        if (disks is Load.Loading) return
        disks = Load.Loading
        viewModelScope.launch {
            val loaded = call { Parse.disks(client.request("disks")) }
            disks = loaded
            val list = loaded.valueOrNull ?: return@launch
            val current = list.firstOrNull { it.byId == selectedDisk }
            if (current == null || !current.selectable) {
                val pick = list.firstOrNull { it.selectable && !it.external } ?: list.firstOrNull { it.selectable }
                if (pick != null) selectDisk(pick) else {
                    selectedDisk = null
                    layout = null
                    invalidatePlan()
                }
            } else if (layout != null && !layoutAllowed(current, layout)) {
                // What the person chose is no longer possible on this disk: they choose again.
                layout = null
                invalidatePlan()
            }
        }
    }

    val selectedDiskInfo: Disk? get() = disks.valueOrNull?.firstOrNull { it.byId == selectedDisk }

    /** Another disk starts with no layout chosen: erasing is never carried over from the disk before (S3). */
    fun selectDisk(disk: Disk) {
        if (!disk.selectable) return
        if (selectedDisk != disk.byId) {
            layout = null
            alongsideSetDefault = false
        }
        selectedDisk = disk.byId
        invalidatePlan()
    }

    fun selectLayout(next: InstallLayout) {
        val disk = selectedDiskInfo ?: return
        if (!layoutAllowed(disk, next)) return
        layout = next
        invalidatePlan()
    }

    fun setAlongsideDefault(on: Boolean) {
        alongsideSetDefault = on
        invalidatePlan()
    }

    /** The add-ons this stick carries, as the daemon reports them in `hello`. */
    val availableAddons: List<Addon>
        get() = (hello as? Load.Ready)?.value?.addons?.filter { it.onStick } ?: emptyList()

    fun setAddon(name: String, on: Boolean) {
        selectedAddons = if (on) selectedAddons + name else selectedAddons - name
        invalidatePlan()
    }

    private fun planAddons() = selectedAddons.filter { n -> availableAddons.any { it.name == n } }.sorted()

    // -----------------------------------------------------------------------------------------------------------
    // Google apps package (advanced, ANAL-211)
    // -----------------------------------------------------------------------------------------------------------

    fun wantGapps(on: Boolean) {
        gappsWanted = on
        if (!on) {
            gappsPage = false
            gappsConfirmed = false
        }
        invalidatePlan()
    }

    /** Continue on the disk screen: with the advanced switch on, the package page comes first. */
    fun continueFromDisk() {
        if (gappsWanted && !gappsPage) gappsPage = true else requestPlan()
    }

    /** The file the user picked (internal storage or a USB drive): streamed to the daemon, which checks and stages it. */
    fun checkGapps(uri: Uri) {
        gappsJob?.cancel()
        gappsConfirmed = false
        invalidatePlan()
        gappsCheck = Load.Loading
        gappsReceived = 0L
        gappsTotal = 0L
        gappsJob = viewModelScope.launch {
            gappsCheck = try {
                val cr = context.contentResolver
                val (name, size) = withContext(Dispatchers.IO) {
                    var n = "package.zip"
                    var sz = -1L
                    cr.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME, OpenableColumns.SIZE), null, null, null)?.use { c ->
                        if (c.moveToFirst()) {
                            if (!c.isNull(0)) n = c.getString(0)
                            if (!c.isNull(1)) sz = c.getLong(1)
                        }
                    }
                    if (sz < 0) sz = cr.openFileDescriptor(uri, "r")?.use { it.statSize } ?: -1L
                    n to sz
                }
                if (size <= 0) throw IOException("the size of $name is unknown")
                gappsTotal = size
                val reply = withContext(Dispatchers.IO) {
                    (cr.openInputStream(uri) ?: throw IOException("cannot open $name")).use { input ->
                        client.upload("gapps_check", input, size, DaemonClient.GAPPS_CHECK_TIMEOUT_MS,
                            onProgress = { done, _ -> gappsReceived = done }) { put("name", name) }
                    }
                }
                Load.Ready(Parse.gappsCheck(reply))
            } catch (e: CancellationException) {
                throw e
            } catch (e: DaemonException) {
                // A refused package is an answer, with the reasons per path.
                val r = e.reply
                if (r != null && (r.has("refused") || e.code in GAPPS_REFUSALS)) Load.Ready(Parse.gappsCheck(r))
                else Load.Failed(e.code, e.message ?: "")
            } catch (e: IOException) {
                Log.w(TAG, "gapps_check: ${e.message}")
                Load.Failed(Load.UNREACHABLE, e.message ?: "")
            } catch (e: SecurityException) {
                Load.Failed("no_package", e.message ?: "")
            }
        }
    }

    fun confirmGapps(on: Boolean) {
        gappsConfirmed = on
        invalidatePlan()
    }

    /** The package step is complete: a checked package, and the user's confirmation. */
    val gappsReady: Boolean
        get() = gappsCheck.valueOrNull?.let { it.ok && it.sha256 != null } == true && gappsConfirmed

    private fun planGapps(): String? = if (gappsWanted) gappsCheck.valueOrNull?.takeIf { it.ok }?.sha256 else null

    private fun layoutAllowed(disk: Disk, l: InstallLayout?) = when (l) {
        InstallLayout.WHOLE -> disk.whole.ok
        InstallLayout.ALONGSIDE -> disk.alongside.ok
        null -> false
    }

    private fun invalidatePlan() {
        planJob?.cancel()
        planJob = null
        planLoading = false
        plan = null
        planKey = null
        planError = null
    }

    private fun currentPlanKey(): String? {
        val target = selectedDisk ?: return null
        val chosen = layout ?: return null
        val gapps = planGapps()?.let { listOf("gapps=$it", "confirmed=$gappsConfirmed") } ?: emptyList()
        return (listOf(target, chosen.id, setDefault().toString()) + planAddons() + gapps).joinToString("|")
    }

    private fun setDefault() = layout == InstallLayout.WHOLE || alongsideSetDefault

    /** Continue needs a disk and a layout the person chose, and on the package page a checked, confirmed package. */
    val canPlan: Boolean
        get() = installBlocker == InstallBlocker.NONE && selectedDiskInfo?.let { layoutAllowed(it, layout) } == true &&
            (!gappsWanted || !gappsPage || gappsReady)

    /** Continue: runs the read-only `plan` (S5) and shows it on Confirm. Nothing is written. */
    fun requestPlan() {
        val key = currentPlanKey() ?: return
        if (plan != null && planKey == key) {
            goTo(WizardStep.CONFIRM)
            return
        }
        val target = selectedDisk ?: return
        val chosen = layout ?: return
        if (planLoading) return
        planLoading = true
        planError = null
        val args: JSONObject.() -> Unit = {
            put("target", target)
            put("layout", chosen.id)
            put("set_default", setDefault())
            planAddons().takeIf { it.isNotEmpty() }?.let { put("addons", JSONArray(it)) }
            planGapps()?.let {
                put("gapps", it)
                put("gapps_confirmed", gappsConfirmed)
            }
        }
        planJob = viewModelScope.launch {
            val result = call { Parse.plan(client.request("plan", timeoutMs = DaemonClient.PLAN_TIMEOUT_MS, args = args)) }
            planLoading = false
            when (result) {
                is Load.Ready -> {
                    plan = result.value
                    planKey = key
                    goTo(WizardStep.CONFIRM)
                }
                is Load.Failed -> {
                    planError = PlanError(result.message, Parse.fit(result.reply))
                    if (result.code == "not_eligible" || result.code == "no_target") loadDisks()
                }
                else -> {}
            }
        }
    }

    // -----------------------------------------------------------------------------------------------------------
    // Install
    // -----------------------------------------------------------------------------------------------------------

    /**
     * The Confirm screen's button, and nothing else: `confirm` (the target's by-id) is the person's go-ahead for
     * this plan on this disk (S3), so it is sent only from that screen.
     */
    fun startInstall() {
        val p = plan ?: return
        if (step != WizardStep.CONFIRM || installBlocker != InstallBlocker.NONE || install.running) return
        // A report saved before this install says nothing about it.
        reportPath = null
        reportError = null
        install.reset()
        install.layout = p.layout
        install.targetModel = p.targetModel
        install.keptSystem = p.keptSystem
        Session.installLayout = p.layout
        Session.installModel = p.targetModel
        Session.installKeptSystem = install.keptSystem
        step = WizardStep.INSTALL
        runStream {
            put("plan_sha256", p.sha256)
            put("target", p.targetById)
            put("confirm", p.targetById)
            put("power", LocalFacts.powerJson(context))
        }
    }

    /**
     * Runs `apply` (when [applyArgs] is set) or `attach`, and follows the install to its end. If the connection
     * drops, reconnects and sends `attach` (never `apply` again): the engine keeps installing without a client.
     */
    private fun runStream(applyArgs: (JSONObject.() -> Unit)?) {
        if (installJob?.isActive == true) return
        install.running = true
        installJob = viewModelScope.launch {
            var cmd = if (applyArgs != null) "apply" else "attach"
            var args: JSONObject.() -> Unit = applyArgs ?: {}
            var failures = 0
            try {
                while (true) {
                    var follow = false
                    try {
                        client.stream(cmd, args).collect { event ->
                            failures = 0
                            install.reconnecting = false
                            if (event is InstallEvent.Final && !event.ok && event.code == "busy" && cmd == "apply") {
                                follow = true // an install is already running (another window): follow it
                            } else {
                                onEvent(event, cmd)
                            }
                        }
                        if (!follow) break
                    } catch (e: IOException) {
                        Log.w(TAG, "install stream: ${e.message}")
                        failures++
                        if (failures > RECONNECT_ATTEMPTS) {
                            install.failure = InstallFailure(
                                notStarted = false,
                                step = install.current,
                                code = Load.UNREACHABLE,
                                message = e.message,
                            )
                            break
                        }
                        install.reconnecting = true
                        delay(RECONNECT_DELAY_MS * minOf(failures, 5))
                    }
                    cmd = "attach"
                    args = {}
                }
            } finally {
                install.running = false
                install.reconnecting = false
            }
            install.failure?.let { f ->
                if (!f.notStarted) install.showDetails = true // a failed install shows its log
                fetchLog()
            }
        }
    }

    private fun onEvent(event: InstallEvent, cmd: String) {
        when (event) {
            is InstallEvent.Step -> {
                install.sawEvent = true
                install.steps[event.step] = event.state
                if (event.state == "running") install.current = event.step
            }
            is InstallEvent.Progress -> {
                install.sawEvent = true
                install.current = event.step
                install.pct = event.pct.coerceIn(0.0, 100.0)
                install.etaSeconds = event.etaSeconds
            }
            is InstallEvent.Log -> {
                install.log.add(event.line)
                if (install.log.size > MAX_LOG_LINES) install.log.removeRange(0, install.log.size - MAX_LOG_LINES)
            }
            is InstallEvent.Final -> {
                if (event.ok) {
                    val result = event.result
                    if (result == null) {
                        install.failure = InstallFailure(
                            notStarted = !install.sawEvent && cmd == "attach",
                            step = install.current,
                            code = null,
                            message = null,
                        )
                    } else {
                        finish(result, cmd)
                    }
                } else {
                    val started = install.steps.values.any { it != "pending" }
                    install.failure = InstallFailure(
                        notStarted = !started,
                        step = if (started) failedStep(null) else null,
                        code = event.code,
                        message = event.error,
                    )
                }
            }
        }
    }

    private fun finish(result: InstallResult, @Suppress("UNUSED_PARAMETER") cmd: String) {
        install.result = result
        if (result.ok) {
            INSTALL_STEPS.forEach { if (install.steps[it] != "skipped") install.steps[it] = "done" }
            install.pct = 100.0
            install.etaSeconds = 0
            step = WizardStep.DONE
        } else {
            install.failure = InstallFailure(
                notStarted = false,
                step = failedStep(result.failedStep),
                code = null,
                message = result.error,
            )
            install.showDetails = true
            fetchLog() // no-op while the stream still runs; runStream fetches it when the stream ends
            step = WizardStep.INSTALL
        }
    }

    private fun failedStep(reported: String?): String? =
        reported ?: install.steps.entries.firstOrNull { it.value == "failed" }?.key ?: install.current

    fun toggleDetails() {
        install.showDetails = !install.showDetails
        if (install.showDetails && !install.running) fetchLog()
    }

    /** The daemon's own log (only when no stream is running: requests on the connection are served in order). */
    private fun fetchLog() {
        if (install.running) return
        viewModelScope.launch {
            val lines = call {
                val reply = client.request("log", retryOnce = true) { put("tail", 200) }
                val arr = reply.optJSONArray("lines")
                List(arr?.length() ?: 0) { i -> arr!!.optString(i) }
            }
            val got = lines.valueOrNull ?: return@launch
            if (got.isNotEmpty()) {
                install.log.clear()
                install.log.addAll(got)
            }
        }
    }

    /** Turns daemon failures into [Load.Failed]; cancellation still propagates. */
    private suspend fun <T> call(block: suspend () -> T): Load<T> = try {
        Load.Ready(block())
    } catch (e: CancellationException) {
        throw e
    } catch (e: DaemonException) {
        Log.w(TAG, "daemon: ${e.code}: ${e.message}")
        Load.Failed(e.code, e.message ?: "", e.reply)
    } catch (e: IOException) {
        Log.w(TAG, "daemon unreachable: ${e.message}")
        Load.Failed(Load.UNREACHABLE, e.message ?: "")
    } catch (e: RuntimeException) {
        Log.e(TAG, "unexpected daemon reply", e)
        Load.Failed("internal", e.message ?: "")
    }

    companion object {
        private const val TAG = "OpenBookInstaller"
        private const val RECONNECT_ATTEMPTS = 30
        private const val RECONNECT_DELAY_MS = 1_000L
        private const val MAX_LOG_LINES = 1_000

        /** The daemon reads the hardware and scans the disks for the report: allow as long as that takes. */
        private const val SAVE_REPORT_TIMEOUT_MS = 90_000
        private val GAPPS_REFUSALS = setOf("refused", "not_a_package", "no_package")
    }
}
