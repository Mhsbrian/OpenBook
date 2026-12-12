// SPDX-License-Identifier: Apache-2.0
package org.openbook.graphics.data

/**
 * What draws the desktop in this boot, as anybook_gpu_probe decided it: vendor.anybook.gpu.hal and
 * vendor.anybook.gpu.note (docs/graphics-amd.md). It is decided once, before the desktop starts.
 */
data class Display(val hal: String, val note: String) {
    /**
     * The basic display: nothing here drives the graphics the monitor is on, so the desktop is drawn in software on
     * the picture the firmware set up.
     */
    val basic get() = hal == "efifb"

    /**
     * The basic display on a PC that also has a Radeon OpenBook drives, with video outputs and no monitor on any of
     * them: with the monitor on one of those, the same PC has full graphics.
     */
    val radeonIdle get() = basic && note == "no-monitor-on-amdgpu"

    companion object {
        /** From `getprop` output. Null on an image that publishes no decision. */
        fun fromGetprop(text: String): Display? {
            val props = getprops(text)
            val hal = props["vendor.anybook.gpu.hal"]?.takeIf { it.isNotBlank() } ?: return null
            return Display(hal, props["vendor.anybook.gpu.note"].orEmpty())
        }
    }
}
