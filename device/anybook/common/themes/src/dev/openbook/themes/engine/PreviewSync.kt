// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// What the editor's live launcher preview was made from or last told, and what it has to be told next
// (docs/theme-engine.md §4.8). No Android types, so the host tests cover the asynchronous case: the preview is
// requested with the draft of that moment and arrives later, by when the draft or its wallpaper's seed may have moved.
package dev.openbook.themes.engine

/** Every input of the draft the launcher's preview draws from. */
data class PreviewInputs(
    val shape: String,
    val minimal: Boolean,
    val names: Boolean,
    val seed: Int,
    val style: Int,
    val dark: Boolean,
)

class PreviewSync {
    private var sent: PreviewInputs? = null
    private var live = false

    /**
     * The preview arrived. [madeFrom] is the snapshot its request carried, taken before the request went out (never
     * recomputed when it arrives); [latest] is the draft now. Returns what to tell the preview to catch up.
     */
    fun arrived(madeFrom: PreviewInputs, latest: PreviewInputs?): List<String> {
        live = true
        sent = madeFrom
        return latest?.let { update(it) } ?: emptyList()
    }

    /** What to tell the preview for [now]: "shape", "style", "names", "colour". Nothing before it arrived. */
    fun update(now: PreviewInputs): List<String> {
        if (!live) return emptyList()
        val was = sent
        if (now == was) return emptyList()
        val told = ArrayList<String>()
        if (was?.shape != now.shape) told += "shape"
        if (was?.minimal != now.minimal) told += "style"
        if (was?.names != now.names) told += "names"
        if (was?.seed != now.seed || was.style != now.style || was.dark != now.dark) told += "colour"
        sent = now
        return told
    }

    fun released() {
        live = false
        sent = null
    }
}
