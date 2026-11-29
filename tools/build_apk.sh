#!/bin/bash
# Release APK signed with the release key: key file outside the repo, password from the Mac's Keychain.
#   tools/build_apk.sh            -> android/app/build/outputs/apk/release/app-release.apk
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
export SCSIG_KEYSTORE="${SCSIG_KEYSTORE:-$HOME/Projects/MiniTools/sc-signature-keys/sc-signature-release.jks}"
export SCSIG_KEYSTORE_PASSWORD="$(security find-generic-password -s sc-signature-release -a android-upload -w)"
export JAVA_HOME="${JAVA_HOME:-$HOME/Developer/jdk/jdk-17.0.20.1+1/Contents/Home}"
# The Fankit is not in git: a copy of the project without it built APKs with no logos (0.5.0, 0.5.1). Stop here.
python3 "$ROOT/tools/check_fankit.py" source "$ROOT"
cd "$ROOT/android"
nice ./gradlew -q assembleRelease
APK="$ROOT/android/app/build/outputs/apk/release/app-release.apk"
python3 "$ROOT/tools/check_fankit.py" apk "$APK"
BT="$(ls -d "${ANDROID_HOME:-$HOME/Library/Android/sdk}"/build-tools/* | tail -1)"
"$BT/apksigner" verify --print-certs "$APK" | head -3
echo "$APK"
