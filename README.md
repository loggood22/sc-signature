<!-- Every screenshot, GIF, banner and Reddit preview must carry the unmodified
Made By The Community logo from the RSI Fankit in a readable corner at 50% opacity or more.
The owner adds those image files before publication; Fankit binaries are not stored here. -->

<p align="center">
  <img src="docs/images/hero-scanner.png" alt="SC Signature on a tablet: a scanner signature decoded into rock type and count" width="820">
</p>

<h1 align="center">SC Signature</h1>

<p align="center">
  <b>A free companion for Star Citizen on an iPad, iPhone or Android device: scanner signatures decoded, ship status at a glance.</b><br>
  Reads the screen and the game's local telemetry. Sends nothing to the game but the keys you press.
</p>

<p align="center">
  <a href="https://github.com/loggood22/sc-signature/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/loggood22/sc-signature?label=release"></a>
  <img alt="Platforms" src="https://img.shields.io/badge/platforms-Windows%20%7C%20Android%20%7C%20iOS-informational">
  <a href="https://apps.apple.com/app/sc-signature/id6841329179"><img alt="App Store" src="https://img.shields.io/badge/App%20Store-iPhone%20%7C%20iPad-informational?logo=apple"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-green"></a>
  <img alt="Languages" src="https://img.shields.io/badge/languages-English%20%7C%20Russian-lightgrey">
</p>

<p align="center">Star Citizen®, Roberts Space Industries® and Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC.<br>
Unofficial fan project — not endorsed by or affiliated with CIG.</p>

---

## Why

One evening I bought a Gatac Hyūn and knew nothing about mining. The scanner gave me numbers — and I had no idea what
they meant. One rock or three? Which ore? Worth the trip? Everyone keeps tables open on a second screen. I wanted the
answer right next to my keyboard, on a tablet or phone, the moment I scan. So I built it.

## What it does

| | |
|---|---|
| **Scan** | Turns the signature number into every exact `single-object signature × integer N` answer: rock type and count, salvage or ships, including collisions. |
| **Ship** | Shows speed, fuel, shields, power and warnings live from the game's local read-only telemetry. |
| **Ores** | Every ore and every place: filter by system, location type, mining method, rarity, chance and content, and see the refineries of the same system. Data: [SCMDB](https://scmdb.net/). |
| **Blueprints** | Pick a craftable item: which contracts give its blueprint, what it needs, where each ingredient is mined. Includes a Q0–Q1000 quality planner. Data: [SCMDB](https://scmdb.net/). |
| **On foot** | Shows vitals and environment, plus big emote buttons that use your own in-game keybinds. |
| **Buttons** | Large touch buttons, like a Stream Deck. One tap is one action: a game action through the game's own telemetry service on 5.0, or one press of your keybind. Works only after you enable control on the PC. |

<p align="center">
  <img src="docs/images/ship-tour.gif" alt="Ship tab: speed and shields across several ships" width="620">
</p>

### On foot

<p align="center">
  <img src="docs/images/on-foot-tab.png" alt="On foot tab: health, oxygen, water, food, body temperature, environment and emote buttons" width="720">
</p>

Vitals and the environment around you, and a grid of emote buttons. The emotes bind themselves: SC Signature reads
your keybindings from the game's own `actionmaps.xml` (read only), so whatever key you assign to an emote in the
game's **Options → Keybindings** is the key its button presses. An emote with no key in the game stays dimmed until you
assign one; there is nothing to set up in SC Signature itself. As with every button, nothing is sent until you turn on
tablet control on the PC.

## What it does **not** do

- No memory reading, code injection, automation or macros.
- No hidden key sequences. The PC refuses a button request unless control is enabled and Star Citizen is in front.
- No account, cloud service, analytics, advertising or tracking.
- Nothing leaves the local network during normal use.
- No Linux client.

## Requirements

- **Game:** Star Citizen 5.0 LIVE (current). The scanner works out of the box; ship and on-foot data need the game's
  local telemetry switched on once — see [Telemetry](docs/TELEMETRY.md)
- **PC:** 64-bit Windows 10 version 2004 (build 19041) or newer, or Windows 11
- **Tablet or phone (optional):** iPad or iPhone with iOS 17 or newer ([App Store](https://apps.apple.com/app/sc-signature/id6841329179)), or Android 8.0 or newer;
  on the same local network as the PC or connected with USB tethering. The App Store version is 0.6.0 for now: it pairs with
  this PC client, while Ores, Blueprints and the 5.0 screens are on PC and Android first. Without a tablet, the PC shows the signature on screen — see [Without a tablet](#without-a-tablet)

## Get started

1. Download `SCSignature-Setup-<version>.exe` and `SCSignature-<version>.apk` from [Releases](https://github.com/loggood22/sc-signature/releases/latest) and check them against `SHA256SUMS.txt` from the same page (`certutil -hashfile <file> SHA256` on Windows).
2. Install the PC client. Keep local read-only telemetry enabled when setup offers it; the exact game setting is documented in [Telemetry](docs/TELEMETRY.md).
3. Install SC Signature on the tablet or phone — from the [App Store](https://apps.apple.com/app/sc-signature/id6841329179) on iPad or iPhone, or the APK on Android — and put both devices on the same Wi-Fi. If that is awkward, use USB tethering and turn mobile data off while playing so the game does not route through the phone.
4. On the PC open **Settings → Connection → Pair a new device…**, then enter its eight-character code on the tablet or phone. The code expires after two minutes and allows five attempts.

Pairing is encrypted and certificate-pinned. The devices reconnect automatically. The installer can add one narrow
Windows Firewall rule for this program, its TCP port and the local subnet on every network profile. If that rule is
declined or blocked, the PC can use the outgoing fallback connection to the tablet. Tablet control stays off until you
explicitly enable it from the tray or Settings.

### Star Citizen 5.0: the telemetry password

Since 5.0 the game protects its local telemetry with a passphrase. **You do not have to invent or type one.** SC Signature
reads the passphrase the game already has. If there is none, setup writes one random passphrase into the channel's
`USER.cfg` next to the telemetry lines. It stays on your PC: it is never shown, logged or sent to the tablet.

1. Install the PC client and leave local telemetry enabled when setup offers it.
2. Restart Star Citizen once.
3. For the game-action buttons, also turn on **Trigger Actions** in the game's options, next to Game Telemetry. Without
   it every screen works, but the game refuses the buttons; the tablet tells you when that is the reason.

If you set your own passphrase in the game or in `USER.cfg`, it is used as it is. Details: [Telemetry](docs/TELEMETRY.md).

### Without a tablet

The tablet is optional. The PC client can show the decoded signature on screen, over the game, as a small plaque.

1. Right-click the SC Signature icon in the Windows tray and choose **Settings…**.
2. In **On-screen plaque**, turn on **Show the overlay in the game**. The plaque appears only while the game window is in
   front. **Ctrl+Shift+O** shows or hides it during play.
3. To place it where you like, press **Position → Move…**, drag the plaque with the mouse and release it. The position
   is saved as a share of the game window, so it follows a change of resolution or monitor.

Keep the plaque out of the middle of the screen: that is where SC Signature reads the scanner, and it would otherwise
read its own numbers. If you drop it there, it moves itself to the nearest free corner. The top edge of the screen and
the sides are safe places.

To build from source, use Python 3.11+, install `requirements.txt` and `requirements-dev.txt`, and run
`python -m sc_signature --demo`. Android uses the Gradle wrapper in `android/`.

## Privacy & logs

Logging is off by default. If you want to help me improve it, turn on *Help improve* in Settings and send me one archive
from the *Export* button — it includes logs and screenshots, nothing is sent automatically.

The preview lists everything before the ZIP is created and warns that cropped screenshots may show your name or chat.
The diagnostics text is scrubbed of paths, user and computer names, pairing codes and IP addresses. Turning *Help
improve* off asks before deleting accumulated journals and screenshots. Android follows the same opt-in rule for its own
connection journal.

## Languages

English is the default everywhere; Russian is available in Settings. Want another language? Add one translation file —
see [CONTRIBUTING](.github/CONTRIBUTING.md).

## Known limitations

- **Scanning against the sun.** SC Signature reads the scan chip from the pixels on your screen. When the sun (or a very
  bright planet, rock or hangar light) is right behind the chip, its translucent box and digits wash out and the number
  may not be read. Turn a little away from the sun or let something shade the view, and it reads again straight away.
- **It only reads what is visible.** If the chip is hidden, cut off by the edge of the screen or covered by another
  window, there is nothing to read.

## FAQ

<details><summary><b>Is this allowed? Can I get banned?</b></summary>

I cannot promise how future game rules will be interpreted. SC Signature reads pixels already rendered on the screen
and the game's local read-only telemetry, as described in [Telemetry](docs/TELEMETRY.md). It never reads game memory or
injects anything. A tablet button behaves like a Stream Deck button: one deliberate tap requests one action, with no repeats or macros. Read the
source and decide for yourself.
</details>

<details><summary><b>Does anything leave my network?</b></summary>

No during normal operation. Pairing, telemetry and controls stay on the local network. A diagnostics archive leaves the
machine only if you create it, inspect it and send it yourself.
</details>

<details><summary><b>iPhone, iPad or Linux?</b></summary>

Yes for iPad and iPhone: SC Signature is free on the [App Store](https://apps.apple.com/app/sc-signature/id6841329179) (iOS 17 or newer) and pairs with the PC client
the same way as Android. Linux is not planned.
</details>

<details><summary><b>Something does not work</b></summary>

Open an [issue](https://github.com/loggood22/sc-signature/issues/new/choose). For extra evidence, first enable *Help
improve*, reproduce the problem, choose *Export…* in the tray or Settings, review the list and attach the one ZIP yourself.
</details>

## What's next

The 5.0 screens, Ores and Blueprints on iPhone and iPad through the App Store, and ship loadouts once I have proper data.

## Looking for data

The app is only as good as its data. If you maintain, or have the right to share, a ship and
loadout database and would like it to power a free, open, read-only companion, please get in touch. Data will be credited
and used only under your terms.

## Data sources

**[Data: SCMDB (scmdb.net)](https://scmdb.net/)** — ores, locations, refineries, blueprints and contracts, used with the
written permission of its author. The files under `shared/scmdb/` come from the public mirror at a pinned commit; the
website is never scraped. See [SOURCE.md](shared/scmdb/SOURCE.md). These data are not covered by the MIT License.

`shared/signatures.csv` stores the signature of one object plus its source name and URL. A group is `base × N`, where `N` is an
integer up to one global search cap, and every exact fit within that cap is shown.

The ship-mineral values agree across these open references:

- [SCMINER Mineral Directory](https://scminer.rocks/data/mineral-directory)
- [Citizen Starter Guide — Mining Material Finder](https://citizen-starter-guide.com/star-citizen-mining-material-finder/)
- [Diftic — SignatureValue.md](https://github.com/Diftic/SC_Signature_Scanner/blob/master/SignatureValue.md)
- [GrimHEX — Radar Signatures](https://grimhex.net/)

ROC, hand-deposit and debris-object rows cite the same open references. Ship display names are derived from identifiers
already present in local telemetry with a short hand-maintained manufacturer table; no external ship database is used.

## How it was made

I built this with the help of AI coding assistants (Claude and Codex). I designed it, directed the work and tested every
feature in-game myself. The code is fully open, so you do not have to trust me — you can read exactly what it does.

## License

Code is available under the [MIT License](LICENSE). Third-party fonts, game material and RSI Fankit assets are not
relicensed under MIT; see [NOTICE](NOTICE.md).

This site is not endorsed by or affiliated with the Cloud Imperium or Roberts Space Industries group of companies.
All game content and materials are copyright Cloud Imperium Rights LLC and Cloud Imperium Rights Ltd.. Star Citizen®,
Squadron 42®, Roberts Space Industries®, and Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC.
All rights reserved.
