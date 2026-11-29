package com.minitools.scsignature

import android.content.res.AssetManager
import android.graphics.BitmapFactory
import android.util.LruCache
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.height
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.ImageBitmap
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/**
 * Assets from the RSI Fankit, prepared by tools/fankit_prepare.py into ios/FankitBundle/fankit
 * (not in git, supplied by the owner) and packed byte for byte by the Gradle build:
 *
 *     fankit/manufacturers/<theme id>.png   original light-on-dark logo files
 *     fankit/made-by-the-community.png      original "Made By The Community" logo
 *
 * Fankit terms: shown as they are — never recoloured, tinted, mirrored, outlined, shadowed or distorted
 * (ContentScale.Fit keeps the proportions; no colour filter, no alpha). Missing files fall back to text.
 */
object Fankit {
    private var assets: AssetManager? = null
    private val missing = HashSet<String>()
    private val logos = object : LruCache<String, ImageBitmap>(16 * 1024 * 1024) {
        override fun sizeOf(key: String, value: ImageBitmap): Int = value.width * value.height * 4
    }
    var badge: ImageBitmap? = null
        private set

    fun init(a: AssetManager) {
        if (assets != null) return
        assets = a
        badge = load("fankit/made-by-the-community.png")
    }

    val isPresent: Boolean get() = badge != null

    fun logo(themeId: String): ImageBitmap? {
        // The community mark and its notice travel with every other Fankit asset.
        // If the bundle is incomplete, fall back to built-in typography instead of showing
        // manufacturer artwork without the required attribution.
        if (badge == null) return null
        logos.get(themeId)?.let { return it }
        if (themeId in missing) return null
        val image = load("fankit/manufacturers/$themeId.png")
        if (image == null) missing += themeId else logos.put(themeId, image)
        return image
    }

    private fun load(path: String): ImageBitmap? {
        val manager = assets ?: return null
        return try {
            val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
            manager.open(path).use { BitmapFactory.decodeStream(it, null, bounds) }
            var sample = 1
            // The originals stay unchanged in the APK, while a 5209 px source would otherwise occupy
            // roughly 76 MiB in memory although Compose shows these marks at only tens of dp.
            while (maxOf(bounds.outWidth, bounds.outHeight) / (sample * 2) >= 768) sample *= 2
            val options = BitmapFactory.Options().apply {
                inSampleSize = sample
                inPreferredConfig = android.graphics.Bitmap.Config.ARGB_8888
            }
            manager.open(path).use { BitmapFactory.decodeStream(it, null, options)?.asImageBitmap() }
        } catch (e: Exception) {
            null
        }
    }
}

object Legal {
    /** Required next to the community logo, at least 10 pt, in a visible place. */
    const val trademarks =
        "Star Citizen®, Roberts Space Industries® and Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC"

    /** Fankit Agreement, clause 2g (worded for an app). */
    const val disclaimer =
        "This site is not endorsed by or affiliated with the Cloud Imperium or Roberts Space Industries group of companies. " +
            "All game content and materials are copyright Cloud Imperium Rights LLC and Cloud Imperium Rights Ltd.. " +
            "Star Citizen®, Squadron 42®, Roberts Space Industries®, and Cloud Imperium® are registered trademarks of " +
            "Cloud Imperium Rights LLC. All rights reserved."

    // the "free and non-commercial" line is shown from strings.xml (about_terms) in the interface language
}

/** Manufacturer mark: the Fankit logo as is, otherwise the name as text. */
@Composable
fun ManufacturerMark(height: Dp, manufacturerId: String, fallback: String) {
    val t = LocalTheme.current
    val img = if (manufacturerId != "default") Fankit.logo(manufacturerId) else null
    if (img != null) {
        Image(img, contentDescription = fallback, contentScale = ContentScale.Fit, modifier = Modifier.height(height))
    } else {
        QText(t.label(fallback), size = (height.value * 0.5f).sp, color = t.text, weight = FontWeight.SemiBold, tracking = 2.5f, maxLines = 1)
    }
}

/** Community mark when the Fankit is present; otherwise a neutral non-affiliation notice. */
@Composable
fun CommunityBadge(height: Dp = 40.dp) {
    val t = LocalTheme.current
    val img = Fankit.badge
    if (img != null) {
        Image(img, contentDescription = "Made By The Community", contentScale = ContentScale.Fit, modifier = Modifier.height(height))
    } else {
        QText(stringResource(R.string.community_companion_tool), size = 11.sp, color = t.dim)
    }
}

/**
 * The model alone for the header, next to the manufacturer's mark (owner 25.11: "only the logo and the ship's
 * name, no doubling", as in 0.4.0): "Drake Golem" with the Drake mark -> "Golem". The PC already sends the model
 * alone (names.ship); this only guards names that carry the maker in front.
 */
internal fun headerModelName(display: String, maker: String?): String {
    val first = maker?.trim()?.split(' ', '-')?.firstOrNull()?.takeIf { it.length >= 3 } ?: return display
    val stripped = display.trim().removePrefix(maker.trim()).trim().takeIf { it != display.trim() }
        ?: display.trim().let { if (it.startsWith("$first ", ignoreCase = true)) it.substring(first.length).trim() else it }
    return stripped.ifEmpty { display }
}

