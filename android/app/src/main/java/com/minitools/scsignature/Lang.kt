package com.minitools.scsignature

import android.content.Context
import android.content.ContextWrapper
import android.content.res.Configuration
import android.content.res.Resources
import java.util.Locale

/**
 * Interface language: English / Русский, kept in the app's preferences ("language").
 * English is the default independently of the system language. Only the interface is translated;
 * game terms, data from the PC, ids and units stay as they are.
 *
 * The root composable provides [wrap] as LocalContext (and its configuration as LocalConfiguration), so
 * stringResource() and context.getString() follow the choice at once, without a restart.
 */
object Lang {
    const val EN = "en"
    const val RU = "ru"
    /** Baseline locales retained for protocol tests; the UI discovers additional translated resources. */
    val choices = listOf(EN, RU)

    fun choices(base: Context): List<String> {
        val english = resources(base, EN).getString(R.string.language_name)
        val found = base.assets.locales.mapNotNull { tag ->
            Locale.forLanguageTag(tag.replace('_', '-')).language.takeIf { it.length in 2..3 }
        }.distinct().filter { code ->
            code == EN || resources(base, code).getString(R.string.language_name) != english
        }
        return (listOf(EN) + found).distinct()
    }

    fun displayName(base: Context, code: String): String = resources(base, code).getString(R.string.language_name)

    /** "en" or "ru" for a choice and the system language code. */
    fun pick(choice: String, systemLanguage: String): String = if (choice in choices) choice else EN

    fun systemLanguage(): String = try {
        Resources.getSystem().configuration.locales[0].language
    } catch (e: Exception) {
        Locale.getDefault().language
    }

    fun locale(choice: String): Locale = Locale.forLanguageTag(choice.takeIf { it.matches(Regex("[a-zA-Z]{2,3}(-[a-zA-Z0-9]+)*")) } ?: EN)

    fun configuration(base: Configuration, choice: String): Configuration =
        Configuration(base).apply { setLocale(locale(choice)) }

    /** Resources in the chosen language (for text made outside composition: AppState messages). */
    fun resources(base: Context, choice: String): Resources =
        base.createConfigurationContext(configuration(base.resources.configuration, choice)).resources

    /** The same context (activity chain kept), only its resources are in the chosen language. */
    fun wrap(base: Context, config: Configuration, choice: String): Context {
        val res = base.createConfigurationContext(configuration(config, choice)).resources
        return object : ContextWrapper(base) {
            override fun getResources(): Resources = res
        }
    }
}
