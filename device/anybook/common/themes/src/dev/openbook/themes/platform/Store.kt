// Copyright (C) 2026 The OpenBook Authors
// SPDX-License-Identifier: Apache-2.0
//
// Themes's own storage, in its credential-protected files (docs/theme-engine.md §8): the journal, the Undo record,
// the last applied look, the person's themes, their pictures, kept wallpapers and saved cards. Writes are atomic and
// synced before they return, so a crash leaves either the old or the new file.
package dev.openbook.themes.platform

import android.content.Context
import android.util.AtomicFile
import dev.openbook.themes.engine.RecordStore
import dev.openbook.themes.model.Theme
import dev.openbook.themes.model.ThemeCodec
import java.io.File
import java.security.MessageDigest

class Store(context: Context) : RecordStore {
    val root: File = File(context.filesDir, "themes-engine").apply { mkdirs() }
    val themesDir = File(root, "themes").apply { mkdirs() }
    val imagesDir = File(root, "images").apply { mkdirs() }
    val keptDir = File(root, "kept").apply { mkdirs() }
    val cardsDir = File(root, "cards").apply { mkdirs() }

    override fun read(name: String): String? = file(name).let { f ->
        if (!f.baseFile.exists()) null else runCatching { String(f.readFully(), Charsets.UTF_8) }.getOrNull()
    }

    override fun write(name: String, text: String) = writeAtomic(file(name), text.toByteArray(Charsets.UTF_8))

    override fun delete(name: String) = file(name).delete()

    private fun file(name: String) = AtomicFile(File(root, name))

    private fun writeAtomic(f: AtomicFile, bytes: ByteArray) {
        val out = f.startWrite()
        try {
            out.write(bytes)
            f.finishWrite(out) // fsyncs before the rename
        } catch (e: Exception) {
            f.failWrite(out)
            throw e
        }
    }

    // ----- the person's themes -----

    fun themes(): List<Theme> = themesDir.listFiles { f -> f.name.endsWith(".json") }.orEmpty()
        .mapNotNull { f -> runCatching { ThemeCodec.read(String(AtomicFile(f).readFully())) }.getOrNull() }
        .sortedBy { it.name.lowercase() }

    fun save(theme: Theme) {
        require(!theme.builtIn && theme.id.matches(ID)) { "bad id" }
        writeAtomic(AtomicFile(File(themesDir, theme.id + ".json")), ThemeCodec.write(theme).toByteArray())
    }

    fun delete(theme: Theme) {
        if (theme.builtIn || !theme.id.matches(ID)) return
        AtomicFile(File(themesDir, theme.id + ".json")).delete()
        File(cardsDir, theme.id + ".png").delete()
    }

    // ----- pictures the person chose, by content hash -----

    fun addImage(bytes: ByteArray): String {
        val hash = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        val f = File(imagesDir, hash)
        if (!f.exists()) writeAtomic(AtomicFile(f), bytes)
        return hash
    }

    fun image(hash: String): File? = if (hash.matches(HASH)) File(imagesDir, hash).takeIf { it.exists() } else null

    companion object {
        val ID = Regex("[a-z0-9-]{1,64}")
        private val HASH = Regex("[0-9a-f]{64}")
    }
}
