// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// The process-wide engine: storage, the platform's parts and the one coordinator. Every write to theme state goes
// through here, on one background thread. Results are logged under the tag "Themes" as `RESULT <what> ...` lines,
// which the VM checks read (tests/themes/, docs/theme-engine.md §10).
package dev.openbook.themes.app

import android.app.Application
import android.content.BroadcastReceiver
import android.content.ComponentName
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.os.Build
import android.os.SystemProperties
import android.util.Log
import dev.openbook.themes.engine.Coordinator
import dev.openbook.themes.engine.Outcome
import dev.openbook.themes.engine.PartId
import dev.openbook.themes.engine.Plan
import dev.openbook.themes.engine.RecordStore
import dev.openbook.themes.engine.Recovered
import dev.openbook.themes.model.Theme
import dev.openbook.themes.platform.Platform
import dev.openbook.themes.platform.Store
import dev.openbook.themes.platform.identity
import java.util.concurrent.Executors

const val TAG = "Themes"

class Engine(val context: Context) {
    val store = Store(context)
    val platform = Platform(context, store)
    val coordinator = Coordinator(platform.parts, ReceiverStore(context, store))
    val worker = Executors.newSingleThreadExecutor { r -> Thread(r, "themes-engine") }

    init {
        Log.i(TAG, "RESULT identity ${identity(context)}")
    }

    /** Debug builds only: inject a failure or a pause, so rollback and recovery can be checked on a device. */
    private fun debugHooks() {
        coordinator.failAt = null
        coordinator.pauseAfter = null
        coordinator.pauseBefore = null
        coordinator.pauseMs = 0
        dev.openbook.themes.engine.DebugHooks.dieAfterWrite = null
        dev.openbook.themes.engine.DebugHooks.dieInside = null
        if (!Build.IS_DEBUGGABLE) return
        dev.openbook.themes.engine.DebugHooks.dieAfterWrite =
            PartId.of(SystemProperties.get("debug.openbook.themes.die_after_write", ""))
        dev.openbook.themes.engine.DebugHooks.dieInside =
            PartId.of(SystemProperties.get("debug.openbook.themes.die_inside", ""))
        dev.openbook.themes.engine.DebugHooks.die = {
            Log.w(TAG, "debug hook: dying on purpose")
            android.os.Process.killProcess(android.os.Process.myPid())
        }
        coordinator.failAt = PartId.of(SystemProperties.get("debug.openbook.themes.fail_at", ""))
        coordinator.pauseAfter = PartId.of(SystemProperties.get("debug.openbook.themes.pause_after", ""))
        coordinator.pauseBefore = PartId.of(SystemProperties.get("debug.openbook.themes.pause_before", ""))
        coordinator.pauseMs = SystemProperties.getLong("debug.openbook.themes.pause_ms", 0)
        if (coordinator.failAt != null || coordinator.pauseAfter != null || coordinator.pauseBefore != null) {
            Log.w(TAG, "debug hooks: fail_at=${coordinator.failAt} pause_after=${coordinator.pauseAfter} " +
                "pause_before=${coordinator.pauseBefore} pause_ms=${coordinator.pauseMs}")
        }
    }

    /** Runs on the engine thread. Recovers an interrupted apply first (design §4.3). */
    fun recover(): Map<PartId, Recovered>? {
        val r = coordinator.recover() ?: return null
        Log.i(TAG, "RESULT recover " + r.entries.joinToString(" ") { "${it.key.key}=${it.value}" })
        return r
    }

    fun apply(theme: Theme, previousThemeId: String, onStep: (Int, Int, PartId) -> Unit): Outcome {
        val t0 = android.os.SystemClock.uptimeMillis()
        Log.i(TAG, "timing apply ${theme.id}: started on the engine thread")
        debugHooks()
        val targets = try {
            Plan.targets(theme, platform).also {
                Log.i(TAG, "timing apply ${theme.id}: plan in ${android.os.SystemClock.uptimeMillis() - t0} ms")
            }
        } catch (e: Exception) {
            Log.w(TAG, "RESULT apply FAIL ${theme.id} plan: ${e.message}")
            return Outcome.Failed((e as? dev.openbook.themes.engine.PlanException)?.part ?: PartId.WALLPAPER,
                e.message ?: "plan", true, emptyList())
        }
        Log.i(TAG, "apply ${theme.id}: " + targets.entries.joinToString(" ") { "${it.key.key}=${it.value}" })
        val out = coordinator.apply(theme.id, targets, previousThemeId, onStep)
        log("apply", theme.id, out)
        return out
    }

    fun undo(onStep: (Int, Int, PartId) -> Unit): Outcome {
        debugHooks()
        val out = coordinator.undo(onStep)
        log("undo", coordinator.last()?.themeId ?: "", out)
        return out
    }

    private fun log(what: String, id: String, out: Outcome) {
        val line = when (out) {
            is Outcome.Done -> "OK $id total_ms=${out.totalMs} parts=" +
                out.timings.entries.joinToString(",") { "${it.key.key}@${it.value}" }.ifEmpty { "none" } +
                " readback=" + platform.parts.joinToString(" ") { p -> p.id.key + "=" + runCatching { p.read() }.getOrDefault("?") }
            is Outcome.Failed -> "FAIL $id part=${out.failed.key} reason=${out.reason} rolled_back=${out.rolledBack} " +
                "not_restored=${out.notRestored.joinToString(",") { it.key }} readback=" +
                platform.parts.joinToString(" ") { p -> p.id.key + "=" + runCatching { p.read() }.getOrDefault("?") }
            Outcome.Stale -> "STALE $id"
        }
        Log.i(TAG, "RESULT $what $line")
    }

    companion object {
        @Volatile private var instance: Engine? = null

        fun of(context: Context): Engine = instance ?: synchronized(this) {
            instance ?: Engine(context.applicationContext).also { instance = it }
        }
    }
}

/** The journal's store: the recovery receiver is enabled exactly while a journal is open. */
private class ReceiverStore(private val context: Context, private val store: Store) : RecordStore by store {
    private val receiver = ComponentName(context, RecoveryReceiver::class.java)

    override fun write(name: String, text: String) {
        if (name == RecordStore.JOURNAL) setReceiver(true)
        store.write(name, text)
    }

    override fun delete(name: String) {
        store.delete(name)
        if (name == RecordStore.JOURNAL) setReceiver(false)
    }

    private fun setReceiver(on: Boolean) {
        val state = if (on) PackageManager.COMPONENT_ENABLED_STATE_ENABLED
        else PackageManager.COMPONENT_ENABLED_STATE_DISABLED
        runCatching {
            if (context.packageManager.getComponentEnabledSetting(receiver) != state) {
                // SYNCHRONOUS: on disk before the journal's first write returns. Without it the package manager writes
                // the state a few seconds later, and a reboot in between left the receiver disabled (seen in the VM).
                context.packageManager.setComponentEnabledSetting(receiver, state,
                    PackageManager.DONT_KILL_APP or PackageManager.SYNCHRONOUS)
            }
        }
    }
}

/** BOOT_COMPLETED while a journal is open: undo the interrupted apply (design §4.3). */
class RecoveryReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action != Intent.ACTION_BOOT_COMPLETED) return
        val pending = goAsync()
        val engine = Engine.of(context)
        engine.worker.execute {
            try {
                engine.recover()
            } finally {
                pending.finish()
            }
        }
    }
}

class ThemesApp : Application() {
    override fun onCreate() {
        super.onCreate()
        val engine = Engine.of(this)
        engine.worker.execute {
            engine.recover()
            engine.platform.removeOrphanOverlays()
        }
    }
}
