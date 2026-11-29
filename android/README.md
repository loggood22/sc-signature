# SC Signature — Android

Native app (Kotlin + Jetpack Compose), same protocol and screens as the iPad app: `../docs/PROTOCOL.md`.
Phone and tablet layouts; minSdk 26, targetSdk 34, `com.minitools.scsignature`.

Shared files are used in place, never copied into this folder: `../shared/themes.json`,
`../shared/protocol/*.json` (synthetic telemetry, scans and sample key list), the Quicksand font from
`../ios/SCSignature/Fonts/` and — if the owner has prepared it — the RSI Fankit from
`../ios/FankitBundle/fankit/` (logos and the community badge only, byte for byte). Gradle syncs them into
`app/build/generated/scsig-assets` before every build.

## Build and test

```
export JAVA_HOME=~/Developer/jdk/jdk-17.0.20.1+1/Contents/Home
./gradlew testDebugUnitTest      # decodes every shared/protocol/*.json with the app's models
./gradlew assembleDebug          # app/build/outputs/apk/debug/app-debug.apk
```

`local.properties` (not in git) holds `sdk.dir=…/Library/Android/sdk`.

## Debug extras (screenshots, link tests)

```
adb shell am start -S -n com.minitools.scsignature/.MainActivity \
    --ez demo true --es theme auto --es tab ship \
    --es demoManufacturer DRAK --es demoShip 'Cutlass Black'
adb shell am start -S -n com.minitools.scsignature/.MainActivity \
    --ez demo false --es code K7QM-4XRT                          # pair with the code shown on the PC
```

`tab` opens one of the three public tabs: `ship` | `scanner` | `body` (a hand-picked tab holds until the next real mode change or a tap on AUTO); `overlay` = `settings` | `diagnostics` | `about`.
