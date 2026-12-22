#!/bin/bash
# SC Signature for iPhone/iPad — the one build path on the Mac (owner's word 30.11: «Сделаем», iOS publication).
#   ios/tools/build_ios.sh check     xcodegen + Fankit check + unit tests (simulator) + Release build for devices
#   ios/tools/build_ios.sh shots     App Store screenshots from the demo (iPhone 6.9", iPad 13") -> $SHOTS
#   ios/tools/build_ios.sh archive   Release archive + signed .ipa for App Store Connect (local, nothing is sent)
#   ios/tools/build_ios.sh upload    the same .ipa uploaded to App Store Connect (TestFlight) — only on the owner's word
#   ios/tools/build_ios.sh device U  the same archive re-signed for development, installed on paired device U (not launched)
set -euo pipefail
IOS="$(cd "$(dirname "$0")/.." && pwd)"; ROOT="$(cd "$IOS/.." && pwd)"
# CI/sandbox callers keep all DerivedData and generated artefacts out of the checkout.
OUT="${SC_SIGNATURE_BUILD_DIR:-$IOS/build}"; mkdir -p "$OUT"
SHOTS="${SHOTS:-$HOME/Desktop/SC Signature — App Store (iOS)/screenshots}"
PHONE="${PHONE:-iPhone 18 Pro Max}"; PAD="${PAD:-iPad Pro 13-inch (M5)}"
BID=com.minitools.scsignature
cd "$IOS"

gen() {
  # The Fankit is not in git: without it the app ships with no logos (the APK lesson of 0.5.0/0.5.1). Stop here.
  python3 "$ROOT/tools/check_fankit.py" source "$ROOT"
  xcodegen generate --quiet
}
udid() { xcrun simctl list devices available | grep -F "    $1 (" | head -1 | sed -E 's/.*\(([0-9A-F-]{36})\).*/\1/'; }

case "${1:-}" in
check)
  gen
  nice xcodebuild -quiet -IDEPackageSupportDisableManifestSandbox=YES -IDEPackageSupportDisablePluginExecutionSandbox=YES -project SCSignature.xcodeproj -scheme SCSignature \
    -destination "platform=iOS Simulator,name=$PHONE" -derivedDataPath "$OUT/dd" test
  nice xcodebuild -quiet -IDEPackageSupportDisableManifestSandbox=YES -IDEPackageSupportDisablePluginExecutionSandbox=YES -project SCSignature.xcodeproj -scheme SCSignature -configuration Release \
    -destination 'generic/platform=iOS' -derivedDataPath "$OUT/dd" -allowProvisioningUpdates build
  echo "CHECK OK"
  ;;
shots)
  gen
  nice xcodebuild -quiet -IDEPackageSupportDisableManifestSandbox=YES -IDEPackageSupportDisablePluginExecutionSandbox=YES -project SCSignature.xcodeproj -scheme SCSignature -configuration Release \
    -destination 'generic/platform=iOS Simulator' -derivedDataPath "$OUT/dd" build
  APP="$OUT/dd/Build/Products/Release-iphonesimulator/SCSignature.app"
  mkdir -p "$SHOTS"
  for DEV in "$PHONE" "$PAD"; do
    [ "$DEV" = none ] && continue   # PHONE=none / PAD=none: skip that device
    U="$(udid "$DEV")"; [ -n "$U" ] || { echo "no simulator: $DEV"; exit 2; }
    xcrun simctl boot "$U" 2>/dev/null || true; xcrun simctl bootstatus "$U" -b >/dev/null
    xcrun simctl status_bar "$U" override --time 9:41 --batteryState charged --batteryLevel 100 2>/dev/null || true
    xcrun simctl uninstall "$U" "$BID" 2>/dev/null || true
    xcrun simctl install "$U" "$APP"
    TAG="$(echo "$DEV" | tr -cd 'A-Za-z0-9')"
    for TAB in scanner ship body blueprints ores; do
      xcrun simctl terminate "$U" "$BID" 2>/dev/null || true
      xcrun simctl launch "$U" "$BID" -demoShot YES -tab "$TAB" >/dev/null
      sleep 6
      xcrun simctl io "$U" screenshot --type=png "$SHOTS/${TAG}-${TAB}.png" >/dev/null 2>&1
    done
    for SCENE in ship contract foot game menu auth mining salvage turret ifcs weapon mission data activity performance head scanner; do
      TAB=ship
      case "$SCENE" in contract|foot|mission|activity|head) TAB=body ;; scanner) TAB=scanner ;; esac
      xcrun simctl terminate "$U" "$BID" 2>/dev/null || true
      xcrun simctl launch "$U" "$BID" -demoShot YES -tab "$TAB" -liveShot "$SCENE" >/dev/null
      sleep 6
      xcrun simctl io "$U" screenshot --type=png "$SHOTS/$TAG-live-$SCENE.png" >/dev/null 2>&1
    done
    # Blueprint chain: blueprint page, an ingredient's places, then a place where other ingredients occur too.
    BP="${SHOT_BLUEPRINT:-10-Series Greatsword}"
    for STEP in detail ore location; do
      xcrun simctl terminate "$U" "$BID" 2>/dev/null || true
      EXTRA=()
      [ "$STEP" = ore ] && EXTRA=(-bpOre "${SHOT_ORE:-Iron}")
      [ "$STEP" = location ] && EXTRA=(-bpOre "${SHOT_ORE:-Iron}" -bpLocation first)
      xcrun simctl launch "$U" "$BID" -demoShot YES -tab blueprints -bpOpen "$BP" ${EXTRA[@]+"${EXTRA[@]}"} >/dev/null
      sleep 6
      xcrun simctl io "$U" screenshot --type=png "$SHOTS/${TAG}-blueprint-${STEP}.png" >/dev/null 2>&1
    done
    # Library 0.8.2: the same pages on both iPhone and iPad, from the frozen demo.
    for PAGE in reference reference-filters reference-ore reference-places reference-place materials material quality; do
      xcrun simctl terminate "$U" "$BID" 2>/dev/null || true
      EXTRA=(-libMode reference)
      case "$PAGE" in
        reference-filters) EXTRA+=(-refFilters YES) ;;
        reference-ore) EXTRA+=(-refOre Torite) ;;
        reference-places) EXTRA+=(-refByPlace YES) ;;
        reference-place) EXTRA+=(-refPlace "Pyro::Akiro Cluster") ;;
        materials) EXTRA=(-libMode materials) ;;
        material) EXTRA=(-libMode materials -material Iron) ;;
        quality) EXTRA=(-bpOpen "Aves Arms") ;;
      esac
      # UserDefaults launch arguments are ephemeral: no demo screen persists into another launch.
      DEST_TAB=ores
      case "$PAGE" in materials|material|quality) DEST_TAB=blueprints ;; esac
      xcrun simctl launch "$U" "$BID" -demoShot YES -tab "$DEST_TAB" "${EXTRA[@]}" >/dev/null
      sleep 6
      xcrun simctl io "$U" screenshot --type=png "$SHOTS/${TAG}-${PAGE}.png" >/dev/null 2>&1
    done
    xcrun simctl terminate "$U" "$BID" 2>/dev/null || true
    xcrun simctl shutdown "$U" 2>/dev/null || true
  done
  ls -1 "$SHOTS"
  ;;
archive|upload)
  gen
  DEST=export; [ "$1" = upload ] && DEST=upload
  cat > "$OUT/ExportOptions.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>method</key><string>app-store-connect</string>
  <key>destination</key><string>$DEST</string>
  <key>teamID</key><string>C2534UTYY5</string>
  <key>signingStyle</key><string>automatic</string>
  <key>uploadSymbols</key><true/>
  <key>manageAppVersionAndBuildNumber</key><false/>
</dict></plist>
EOF
  rm -rf "$OUT/SCSignature.xcarchive" "$OUT/ipa"
  nice xcodebuild -quiet -project SCSignature.xcodeproj -scheme SCSignature -configuration Release \
    -destination 'generic/platform=iOS' -archivePath "$OUT/SCSignature.xcarchive" -allowProvisioningUpdates archive
  xcodebuild -quiet -exportArchive -archivePath "$OUT/SCSignature.xcarchive" -exportPath "$OUT/ipa" \
    -exportOptionsPlist "$OUT/ExportOptions.plist" -allowProvisioningUpdates
  # the Fankit must be inside the signed app, exactly as on Android
  APPX="$OUT/SCSignature.xcarchive/Products/Applications/SCSignature.app"
  python3 - "$ROOT/tools" "$APPX" <<'PY'
import pathlib, sys
sys.path.insert(0, sys.argv[1]); import check_fankit as c
f = pathlib.Path(sys.argv[2]) / "fankit"
miss = c.missing_in([str(p.relative_to(f)) for p in f.rglob("*") if p.is_file()] if f.is_dir() else [], c.expected_app())
print("fankit in the app:", "complete" if not miss else f"MISSING {miss}"); sys.exit(1 if miss else 0)
PY
  /usr/libexec/PlistBuddy -c 'Print CFBundleShortVersionString' -c 'Print CFBundleVersion' "$APPX/Info.plist"
  ls -la "$OUT/ipa" 2>/dev/null || true
  echo "$1 OK"
  ;;
device)
  # The App Store archive re-signed for development and installed (not launched) on a paired device.
  [ -n "${2:-}" ] || { echo "usage: build_ios.sh device <UDID>   (run build_ios.sh archive first)"; exit 1; }
  printf '%s\n' '<?xml version="1.0" encoding="UTF-8"?>' \
    '<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">' \
    '<plist version="1.0"><dict><key>method</key><string>debugging</string>' \
    '<key>teamID</key><string>C2534UTYY5</string><key>signingStyle</key><string>automatic</string></dict></plist>' \
    > "$OUT/ExportDev.plist"
  rm -rf "$OUT/ipa-dev"
  xcodebuild -quiet -exportArchive -archivePath "$OUT/SCSignature.xcarchive" -exportPath "$OUT/ipa-dev" \
    -exportOptionsPlist "$OUT/ExportDev.plist" -allowProvisioningUpdates
  xcrun devicectl device install app --device "$2" "$(ls "$OUT"/ipa-dev/*.ipa | head -1)"
  echo "device OK"
  ;;
*) sed -n 2,7p "$0"; exit 1 ;;
esac
