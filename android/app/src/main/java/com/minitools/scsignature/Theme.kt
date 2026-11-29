package com.minitools.scsignature

import android.content.res.AssetManager
import android.graphics.Typeface
import androidx.compose.runtime.compositionLocalOf
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.lerp
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.TextUnit
import androidx.compose.ui.unit.sp

/**
 * Colours and type of one theme, built from a [ThemeSpec] of shared/themes.json.
 * Cockpit styling (font, slant) is used ONLY when the entry is `verified` against a real cockpit
 * (owner's decision: "Gatac theme only for Gatac"). V3 rules: chevrons are not drawn at all; the slant is
 * used only on annunciator lamps and gauge segments.
 */
class UiTheme(val spec: ThemeSpec, cockpitFont: FontFamily?, styleId: String = VisualStyles.FLIGHT) {
    val style = VisualStyles.get(styleId)
    val id get() = "${spec.id}:${style.id}"
    // Opaque Fan Kit 03_LOGOS samples: Esperia red, RSI lettering/stripe and MISC primary ink.
    // Drake Golem, Crusader Mercury and Anvil Asgard CIG sheets supply the illustrated finish
    // where the supplied corporate mark is monochrome. These are companion UI colours.
    val frameInk = when (spec.id) {
        "esperia" -> Color(0xFFD2171E)
        "drake" -> Color(0xFFE5CA4E)
        "anvil" -> Color(0xFFC09C6D)
        "rsi" -> Color(0xFFF7941D)
        "crusader" -> Color(0xFF2669B0)
        "misc" -> Color(0xFF124B6B)
        else -> hex(spec.accent)
    }
    val manufacturerAccent = when (spec.id) {
        "esperia" -> lerp(frameInk, Color.White, .22f)
        "rsi" -> Color(0xFF939598)
        "crusader" -> lerp(frameInk, Color.White, .3f)
        "misc" -> lerp(frameInk, Color.White, .43f)
        else -> frameInk
    }
    private val neutralAccent = Color(0xFF8DDCF5)
    private val maker = if (spec.id == "default") neutralAccent else manufacturerAccent
    private val amber = Color(0xFFF2A93B)

    // Preserve the style's surface luminance and alpha; use the instrument hue aboard a ship.
    private fun surface(base: Color, ink: Float): Color {
        if (spec.id == "default") return base
        val grey = base.red * .2126f + base.green * .7152f + base.blue * .0722f
        return lerp(Color(grey, grey, grey), maker, ink).copy(alpha = base.alpha)
    }

    val hudBg = surface(when (style.id) {
        VisualStyles.TACTICAL -> Color(0xFF050A0E)
        VisualStyles.INDUSTRIAL -> Color(0xFF0F0D09)
        VisualStyles.GLASS -> Color(0xFF09101A)
        VisualStyles.MANUFACTURER -> hex(spec.bg)
        else -> Color(0xFF07131C)
    }, .035f)
    val hudPanel = surface(when (style.id) {
        VisualStyles.TACTICAL -> Color(0xF20D171E)
        VisualStyles.INDUSTRIAL -> Color(0xF21A1610)
        VisualStyles.GLASS -> Color(0xD9162332)
        VisualStyles.MANUFACTURER -> hex(spec.panel).copy(alpha = 0.94f)
        else -> Color(0xEB0B1B28)
    }, .075f)
    val hudPanelRaised = surface(when (style.id) {
        VisualStyles.TACTICAL -> Color(0xFA14242E)
        VisualStyles.INDUSTRIAL -> Color(0xFA282016)
        VisualStyles.GLASS -> Color(0xE6223244)
        VisualStyles.MANUFACTURER -> lerp(hex(spec.panel), hex(spec.text), 0.08f).copy(alpha = 0.96f)
        else -> Color(0xF2122635)
    }, .11f)
    val hudAccent = if (spec.id != "default") maker else when (style.id) {
        VisualStyles.INDUSTRIAL -> lerp(maker, amber, 0.38f)
        VisualStyles.GLASS -> lerp(maker, Color.White, 0.22f)
        else -> maker
    }
    val hudLine = when (style.id) {
        VisualStyles.TACTICAL -> lerp(hudAccent, hudBg, 0.48f)
        VisualStyles.INDUSTRIAL -> lerp(hudAccent, hudBg, 0.55f)
        VisualStyles.GLASS -> lerp(hudAccent, hudBg, 0.66f)
        VisualStyles.MANUFACTURER -> if (spec.id == "default") hex(spec.line) else lerp(maker, hudBg, .53f)
        else -> if (spec.id == "default") Color(0xFF3D718A) else lerp(hudAccent, hudBg, 0.58f)
    }
    val hudSafe = Color(0xFF59E1AD)
    val hudText = when (style.id) {
        VisualStyles.INDUSTRIAL -> Color(0xFFF5EEE2)
        VisualStyles.GLASS -> Color(0xFFF4F7FB)
        VisualStyles.MANUFACTURER -> hex(spec.text)
        else -> Color(0xFFF2F5F7)
    }
    val hudDim = when (style.id) {
        VisualStyles.TACTICAL -> Color(0xFF78909D)
        VisualStyles.INDUSTRIAL -> Color(0xFFA6987C)
        VisualStyles.GLASS -> Color(0xFFA2AFC0)
        VisualStyles.MANUFACTURER -> hex(spec.dim)
        else -> Color(0xFF96A3AE)
    }
    val hudCaution = Color(0xFFF4BB43)
    val hudAlert = Color(0xFFEA3E3A)

    /** Idle cockpit-lamp light measured from the owner's ships; it is not an alarm colour. */
    val lamp = hudAccent

    val bg = hudBg
    val panel = hudPanel
    val line = hudLine
    val text = hudText
    val dim = hudDim
    val accent = hudAccent
    val caution = hudCaution
    val alert = hudAlert

    /** third tone: switched off / not sent — muted together with its label */
    val off = lerp(dim, bg, 0.45f)

    val verified = spec.verified
    val slant: Float = if (verified) spec.slant.toFloat() else 0f
    val glow = verified && spec.glow
    val segmented = verified && spec.segmented
    val tracking: Float = spec.tracking.toFloat()

    val family: FontFamily = if (verified && spec.font == "Quicksand" && cockpitFont != null) cockpitFont else FontFamily.SansSerif

    val headingWeight: FontWeight = when (spec.weight) {
        "ultraLight" -> FontWeight.ExtraLight
        "thin" -> FontWeight.Thin
        "light" -> FontWeight.Light
        "regular" -> FontWeight.Normal
        "medium" -> FontWeight.Medium
        "bold" -> FontWeight.Bold
        "heavy" -> FontWeight.ExtraBold
        "black" -> FontWeight.Black
        else -> FontWeight.SemiBold
    }

    /** expanded themes get a little more tracking (Android has no system "expanded" width) */
    val extraTracking: Float = style.tracking

    val cornerKind: String = if (style.cornerKind == "manufacturer") spec.corner.kind else style.cornerKind
    val cornerSize: Float = if (style.cornerKind == "manufacturer") spec.corner.size.toFloat() else style.cornerSize
    val marker: String = style.marker
    val segmentSlant: Float = style.segmentSlant

    fun label(s: String) = if (spec.uppercase) s.uppercase() else s

    companion object {
        fun hex(s: String): Color {
            val v = s.removePrefix("#").toLongOrNull(16) ?: 0L
            return Color(0xFF000000 or v)
        }

        /** Quicksand (OFL), the round geometric font of the Gatac cockpit; packed from ios/SCSignature/Fonts. */
        fun cockpitFont(assets: AssetManager): FontFamily? = try {
            assets.open("fonts/Quicksand-Variable.ttf").close()
            FontFamily(
                listOf(FontWeight.Normal, FontWeight.Medium, FontWeight.SemiBold, FontWeight.Bold).map { w ->
                    Font(path = "fonts/Quicksand-Variable.ttf", assetManager = assets, weight = w)
                },
            )
        } catch (e: Exception) {
            null
        }
    }
}

/** V3: four font sizes (13 / 17 / 30 / 52 on a tablet, proportionally smaller on a phone). */
data class Sizes(val s: TextUnit, val m: TextUnit, val l: TextUnit, val xl: TextUnit, val phone: Boolean) {
    companion object {
        val tablet = Sizes(13.sp, 17.sp, 30.sp, 52.sp, phone = false)
        val phoneSizes = Sizes(12.sp, 15.sp, 24.sp, 40.sp, phone = true)
    }
}

val LocalTheme = staticCompositionLocalOf { UiTheme(ThemeSpec(), null) }
val LocalSizes = compositionLocalOf { Sizes.tablet }
