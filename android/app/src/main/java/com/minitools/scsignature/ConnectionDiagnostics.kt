package com.minitools.scsignature

import android.content.Context
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.concurrent.Executors

private const val MAX_CONNECTION_LOG_LINES = 240

/** Remove local addressing before anything leaves the device. Secrets are never logged in the first place. */
internal fun sanitizeDiagnostic(text: String): String = text
    .replace(Regex("\\[[0-9A-Za-z%._-]*:[0-9A-Za-z:%._-]+](?::\\d{1,5})?"), "<local-address>")
    .replace(Regex("(?<![A-Za-z0-9])(?:\\d{1,3}\\.){3}\\d{1,3}(?::\\d{1,5})?"), "<local-address>")

/** An opt-in persistent ring log. It writes nothing until Help improve is enabled. */
class ConnectionDiagnostics(ctx: Context, enabledAtStart: Boolean = false) {
    private val file = File(ctx.filesDir, "connection-diagnostics.log")
    private val lines = ArrayDeque<String>()
    @Volatile private var enabled = enabledAtStart
    private val clock = SimpleDateFormat("yyyy-MM-dd HH:mm:ss.SSS", Locale.ENGLISH)
    /** The file is rewritten off the calling thread (often the main thread); one writer keeps the order. */
    private val writer = Executors.newSingleThreadExecutor { task -> Thread(task, "scsig-diag-log").apply { isDaemon = true } }

    init {
        if (enabled) {
            runCatching { file.readLines(Charsets.UTF_8).takeLast(MAX_CONNECTION_LOG_LINES) }
                .getOrDefault(emptyList())
                .forEach(lines::addLast)
        }
    }

    @Synchronized
    fun add(message: String) {
        if (!enabled) return
        lines.addLast("${clock.format(Date())}  ${sanitizeDiagnostic(message)}")
        while (lines.size > MAX_CONNECTION_LOG_LINES) lines.removeFirst()
        val snapshot = lines.joinToString("\n", postfix = "\n")
        writer.execute { runCatching { file.writeText(snapshot, Charsets.UTF_8) } }
    }

    @Synchronized
    fun setEnabled(value: Boolean) {
        enabled = value
        if (!value) {
            lines.clear()
            writer.execute { runCatching { file.delete() } }
        }
    }

    @Synchronized
    fun report(headers: List<Pair<String, String>>): String = buildString {
        appendLine("SC Signature connection diagnostics")
        appendLine("Private data: no pairing codes, tokens, keys, telemetry, or local IP addresses")
        appendLine()
        headers.forEach { (name, value) -> appendLine("$name: ${sanitizeDiagnostic(value)}") }
        appendLine()
        appendLine("Recent connection events (${lines.size}/$MAX_CONNECTION_LOG_LINES):")
        lines.forEach(::appendLine)
    }
}
