package com.minitools.scsignature

import android.content.Intent
import android.os.Bundle
import android.view.WindowManager
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent

/**
 * Single activity. The screen stays on while the app is open (FLAG_KEEP_SCREEN_ON).
 *
 * Debug/screenshot extras, DEBUG builds only (adb shell am start -S -n com.minitools.scsignature.demo/com.minitools.scsignature.MainActivity …);
 * a release build ignores them, so no other app can point this one at another address:
 *   --ez demo true|false     Demo data on/off (same as Settings → Demo data)
 *   --ez demoTour true       4-ship promotional loop, about 6 seconds per ship
 *   --ez demoShot true --es tab ship|scanner|body|blueprints   frozen promotional frame
 *   --es liveShot ship|contract|foot|game|menu|auth|mining|salvage|turret|ifcs|weapon|mission|data|activity|performance|head|scanner   with demoShot and tab ship or body
 *   --es bpOpen "10-Series Greatsword" [--es bpOre Iron] [--es bpLocation first]   blueprint chain page
 *   --el demoSeed 91513144493902   optional deterministic tour seed
 *   --es theme auto|<id>     theme override (Settings → Theme)
 *   --es style flight|tactical|industrial|glass|manufacturer   interface style (Settings → Interface style)
 *   --es tab ship|scanner|body|blueprints   open a tab (counts as a manual choice: AUTO pauses)
 *   --es demoManufacturer DRAK --es demoShip "Cutlass Black"   ship of the demo telemetry
 *   --es caution prox|misl  hold either threat design for a screenshot
 *   --ez cautionEnabled true --ez cautionBlinking false   force warning settings for a still screenshot
 *   --es code K7QM-4XRT   pairing code (Settings → Pair)
 *   --es overlay settings|diagnostics|about
 *   --ez helpImprove true|false   force the local diagnostic-journal switch
 *   --es lang en|ru          interface language (Settings → Language)
 *   --ez noticeSeen true     skip the first-start Fankit notice (screenshots)
 */
class MainActivity : ComponentActivity() {
    private lateinit var state: AppState
    private val ui = UiRequests()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(WindowManager.LayoutParams.FLAG_KEEP_SCREEN_ON)
        Fankit.init(assets)
        state = AppState.shared(applicationContext)
        applyExtras(intent)
        val cockpit = UiTheme.cockpitFont(assets)
        setContent { App(state, ui, cockpit) { color -> window.statusBarColor = color; window.navigationBarColor = color } }
    }

    override fun onStart() {
        super.onStart()
        state.start()
    }

    override fun onStop() {
        state.stop()
        super.onStop()
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        applyExtras(intent)
        state.restart()
    }

    private fun applyExtras(i: Intent?) {
        if (!BuildConfig.DEBUG) return
        val x = i?.extras ?: return
        val demoTour = x.getBoolean("demoTour", false)
        val demoShot = x.getBoolean("demoShot", false)
        state.liveShot = if (demoShot) x.getString("liveShot") else null
        if (demoTour || demoShot) {
            state.configureDemo(
                if (demoShot) DemoPlayback.SHOT else DemoPlayback.TOUR,
                if (x.containsKey("demoSeed")) x.getLong("demoSeed") else DemoTourGenerator.DEFAULT_SEED,
            )
            state.updateDemo(true)
            state.markFirstStartNoticeSeen()
            ui.tab = if (demoTour) "ship" else x.getString("tab")?.takeIf { it in TABS } ?: "scanner"
        } else if (x.containsKey("demo")) {
            state.configureDemo(DemoPlayback.LOOP)
            state.updateDemo(x.getBoolean("demo"))
        }
        if (x.getBoolean("noticeSeen", false)) state.markFirstStartNoticeSeen()
        x.getString("theme")?.let { state.updateThemeOverride(it) }
        x.getString("style")?.let { state.updateVisualStyle(it) }
        x.getString("layout")?.let { name -> InstrumentLayout.entries.firstOrNull { it.name == name }?.let(state::updateInstrumentLayout) }
        x.getString("lang")?.let { state.updateLanguage(it) }
        x.getString("code")?.let { state.pair(it) }
        state.setDemoShip(x.getString("demoManufacturer"), x.getString("demoShip"))
        state.demoCaution = x.getString("caution")?.lowercase()?.takeIf { it == "prox" || it == "misl" }
        if (x.containsKey("cautionEnabled")) state.updateMasterCautionEnabled(x.getBoolean("cautionEnabled"))
        if (x.containsKey("cautionBlinking")) state.updateMasterCautionBlinking(x.getBoolean("cautionBlinking"))
        if (x.containsKey("helpImprove")) state.updateHelpImprove(x.getBoolean("helpImprove"))
        if (!demoTour && !demoShot) x.getString("tab")?.let { ui.tab = it }
        x.getString("overlay")?.let { ui.overlay = it }
        // blueprint chain screenshots: --es bpOpen "<name>" [--es bpOre <ore>] [--es bpLocation first|<id>]
        x.getString("libMode")?.takeIf { it in listOf("reference", "materials") }?.let {
            LibraryShotRequest.current = LibraryShot(it, x.getString("refOre"), x.getString("refPlace"),
                x.getString("material"), x.getBoolean("refByPlace", false), x.getString("refMethod") ?: BpIndex.ALL)
        }
        x.getString("bpOpen")?.let { BlueprintShotRequest.current = BlueprintShot(it, x.getString("bpOre"), x.getString("bpLocation")) }
    }
}
