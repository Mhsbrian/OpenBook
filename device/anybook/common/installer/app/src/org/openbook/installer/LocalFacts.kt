// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0

package org.openbook.installer

import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.hardware.display.DisplayManager
import android.hardware.input.InputManager
import android.os.BatteryManager
import android.view.Display
import android.view.InputDevice
import org.json.JSONArray
import org.json.JSONObject

/**
 * The charger and the battery as Android reports them. [batteryPct] is null without a battery. [low] is Android's
 * own low-battery flag: it is raised on battery at the low-battery level, and stays up until the battery is well
 * above that level again, on the charger too.
 */
data class Power(val ac: Boolean, val batteryPct: Int?, val low: Boolean) {
    val onBattery: Boolean get() = !ac && batteryPct != null
}

/**
 * What the app finds out through public Android APIs. openbook-installd runs in a system SELinux domain, which may
 * not read the battery's sysfs files (only the health HAL may), unlabeled sysfs attributes (DRM connectors) or
 * /proc/bus/input; the app gives the engine the charger state for the power rule (S8) with `apply`, and the display,
 * the touchpad and the battery for the report with `save_report`.
 */
object LocalFacts {
    /** Reads [battery], an ACTION_BATTERY_CHANGED broadcast (null: nothing is known, which counts as no battery). */
    fun power(battery: Intent?): Power {
        val present = battery?.getBooleanExtra(BatteryManager.EXTRA_PRESENT, false) ?: false
        val level = battery?.getIntExtra(BatteryManager.EXTRA_LEVEL, -1) ?: -1
        val scale = battery?.getIntExtra(BatteryManager.EXTRA_SCALE, 100) ?: 100
        val plugged = (battery?.getIntExtra(BatteryManager.EXTRA_PLUGGED, 0) ?: 0) != 0
        val low = battery?.getBooleanExtra(BatteryManager.EXTRA_BATTERY_LOW, false) ?: false
        val pct = if (present && level >= 0 && scale > 0) level * 100 / scale else null
        return Power(ac = plugged, batteryPct = pct, low = low)
    }

    /** The current state, from the sticky broadcast. */
    fun power(context: Context): Power =
        power(context.registerReceiver(null, IntentFilter(Intent.ACTION_BATTERY_CHANGED)))

    /** `apply`'s `power` member. */
    fun powerJson(context: Context): JSONObject {
        val p = power(context)
        return JSONObject().put("ac", p.ac).put("battery_pct", p.batteryPct ?: JSONObject.NULL)
    }

    private fun display(context: Context): Pair<Int, Int>? {
        val d = context.getSystemService(DisplayManager::class.java)?.getDisplay(Display.DEFAULT_DISPLAY) ?: return null
        val mode = d.mode
        return mode.physicalWidth to mode.physicalHeight
    }

    private fun touchpad(context: Context): String? {
        val im = context.getSystemService(InputManager::class.java) ?: return null
        for (id in im.inputDeviceIds) {
            val dev = im.getInputDevice(id) ?: continue
            if (!dev.isVirtual && dev.supportsSource(InputDevice.SOURCE_TOUCHPAD)) return dev.name
        }
        return null
    }

    /** `save_report`'s `app` member: the display, the touchpad and the battery, each only when Android has it. */
    fun reportJson(context: Context): JSONObject {
        val components = JSONArray()
        fun add(id: String, value: String, detail: String = "") {
            components.put(JSONObject().put("id", id).put("state", "ready").put("value", value).put("detail", detail))
        }
        display(context)?.let { (w, h) -> add("display", "$w × $h") }
        touchpad(context)?.let { add("touchpad", it) }
        val p = power(context)
        p.batteryPct?.let { add("battery", "$it %", if (p.ac) "charging" else "on_battery") }
        return JSONObject().put("components", components)
    }
}
