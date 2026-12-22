"""Short texts for the About & privacy window (the full ones: docs/PRIVACY.md, .github/SECURITY.md, DISCLAIMER.md).

The iOS app (Legal.swift) and the Android app (Fankit.kt, object Legal) carry the same words; keep
them in step when one changes.
"""

FANKIT_DISCLAIMER = (
    "This site is not endorsed by or affiliated with the Cloud Imperium or Roberts Space Industries group of companies. "
    "All game content and materials are copyright Cloud Imperium Rights LLC and Cloud Imperium Rights Ltd.. "
    "Star Citizen®, Squadron 42®, Roberts Space Industries®, and Cloud Imperium® are registered "
    "trademarks of Cloud Imperium Rights LLC. All rights reserved.")

# Where the public signature values come from.
SOURCES = "Data: SCMDB (scmdb.net); signature values: open community references listed in README.md."

TRADEMARK_NOTICE = "Star Citizen®, Roberts Space Industries® and Cloud Imperium® are registered trademarks of Cloud Imperium Rights LLC"

TERMS = "Free and non-commercial: no payments, subscriptions, advertising or paid features."

PRIVACY = (
    "Nothing leaves your local network. SC Signature has no accounts, no sign-in, no analytics, no ads and no "
    "update checks; it never contacts the internet and never asks for your RSI login.\n"
    "• Screen: only a small fixed area around the crosshair (the scan number), "
    "read in memory and thrown away. No screenshots are saved.\n"
    "• Game telemetry (if you switch it on): the game's own read-only stream on this PC (127.0.0.1).\n"
    "• Files: USER.cfg (one line, only if you agree in setup) and actionmaps.xml (read only, for your key "
    "bindings). Never the launcher's login files.\n"
    "• On disk: settings and your paired devices (no passwords) in the program's own folder.\n"
    "• Your devices get the readings only after pairing, over an encrypted link in your local network.")

SECURITY = (
    "• A device must pair once with the code shown on this PC (valid 2 minutes, 5 tries); without it, "
    "it gets no data and no control.\n"
    "• The link is encrypted (TLS) and pinned to this PC's own certificate; a wrong guess locks the "
    "address out for a while.\n"
    "• Private, Public and Domain network profiles all work. Security comes from the pairing code, TLS "
    "encryption and the pinned PC certificate, not from the profile name.\n"
    "• Control from a device is OFF until you switch it on here. Each tap requests one action from a "
    "fixed list of game actions, only while Star Citizen is in front. No macros, no sequences.\n"
    "• The program never reads or writes the game's memory and injects nothing into it.")

GAME_RULES = (
    "SC Signature is a community-made fan tool. It looks at the screen the way streaming and recording tools do, "
    "and each tap requests one game action or one bound key press. It does not read "
    "or change the game's memory or files (apart from the one USER.cfg line you agree to). Whether to use it "
    "is your decision and your responsibility; it comes without any warranty.")
