# Store privacy answers — draft (not submitted)

Drafts for the App Store "App Privacy" section and the Google Play "Data safety" form. They follow
from [PRIVACY.md](PRIVACY.md) and the code as of this version; re-check them when the apps change.
Nothing here has been submitted anywhere.

## Apple App Store — App Privacy ("nutrition label")

**Does this app collect data?** → **No, I do not collect data from this app.**
Resulting label: **Data Not Collected**.

Why this is accurate (Apple's definition: "collect" = transmit data off the device in a way that lets
you or your third-party partners access it for longer than needed to service the request in real time):

| Question | Answer | Reason |
|---|---|---|
| Contact info, health & fitness, financial info, location, sensitive info, contacts, user content, browsing / search history, identifiers, purchases, usage data, diagnostics, other | **None** | The app sends nothing to the developer or any third party. Its only connection is to the user's own PC in the user's own local network |
| Tracking | **No** | No advertising id, no SDKs, no data linked across apps or websites (`PrivacyInfo.xcprivacy`: `NSPrivacyTracking = false`, no tracking domains) |
| Third-party SDKs | None | Only Apple frameworks (SwiftUI, Network, CryptoKit, Security, SceneKit) |

Notes for the review / listing:
* The game character's health, vitals and in-game aUEC balance come from the user's own PC over the
  local network and are shown on screen; they never reach the developer. Apple's guidance treats data
  that only flows between the user's own devices, without the developer having access, as not collected.
* Privacy manifest: `ios/SCSignature/PrivacyInfo.xcprivacy` — collected data types: none; required-reason
  API: `UserDefaults` (`CA92.1`, the app's own settings).
* `Info.plist`: `NSLocalNetworkUsageDescription` and `NSBonjourServices = _scsig._tcp` (finding the PC).
* Export compliance: `ITSAppUsesNonExemptEncryption = NO` — the app uses only the TLS built into iOS
  (Network.framework) and standard hashing (CryptoKit / CommonCrypto) to authenticate, which is exempt.
* Privacy policy URL: required by App Store Connect. Publish [PRIVACY.md](PRIVACY.md) at a public
  address of the owner's choice (the project page) — **owner's action**.
* Fankit terms: free, non-commercial; the Fankit disclaimer is in the app's About screen.

## Google Play — Data safety

| Form question | Answer |
|---|---|
| Does your app collect or share any of the required user data types? | **No** |
| Is all of the user data collected by your app encrypted in transit? | (not asked when nothing is collected; the local link to the user's PC is TLS anyway) |
| Do you provide a way for users to request that their data is deleted? | (not asked when nothing is collected; on the device: uninstall or "Forget" a PC) |

Data types — all **not collected, not shared**: location, personal info, financial info, health and
fitness, messages, photos and videos, audio, files and docs, calendar, contacts, app activity, web
browsing, app info and performance (no crash logs, no diagnostics), device or other ids.

Why this is accurate (Google's definition: "collection" = transmitting data off the device; data sent
only to the user's own devices / processed locally is not collected; "sharing" = to third parties):
* The app's only network traffic is a TLS WebSocket to the SC Signature client on the user's own PC in
  the local network (`AppState.kt`); no internet hosts, no SDKs that send data
  (`tests/test_privacy.py::test_android_app_has_no_internet_code` checks the code and the dependencies:
  Compose, AndroidX core/activity, kotlinx-serialization, OkHttp).
* Clear text is off (`usesCleartextTraffic="false"`) and backups are off (`allowBackup="false"`, data
  extraction rules exclude everything), so pairings and settings never go to Google Drive backups.
* Permissions: `INTERNET` (needed for any socket, including local ones), `ACCESS_NETWORK_STATE`,
  `ACCESS_WIFI_STATE`, `CHANGE_WIFI_MULTICAST_STATE` (finding the PC via NSD/mDNS). No location, camera,
  microphone, contacts or storage permissions.

Other Play Console items:
* Privacy policy URL: required — the same public copy of [PRIVACY.md](PRIVACY.md) (**owner's action**).
* Ads: **No ads.** Target audience: 13+ (a companion for a game rated for teens and older; check the
  game's own rating at submission).
* Content: a companion utility; no user-generated content, no chat, no purchases.

## Windows (no store)

The PC client is distributed as an installer, not through a store. Its privacy statement is
[PRIVACY.md](PRIVACY.md) and the "About & privacy" window in the tray. If it is ever submitted to the
Microsoft Store, the same answers apply: no data collected, no telemetry, no network access beyond the
local network.
