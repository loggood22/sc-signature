# SC Signature — Privacy

SC Signature sends nothing to me or to any third party. It has no account, sign-in, analytics, ads,
crash reporting, tracking, or update checks. Data stays on your PC and on the phone or tablet you pair
inside your local network.

## What the PC client reads

- A small fixed rectangle around the crosshair containing the scanner signature number. It processes
  the crop in memory. It saves cropped failure screenshots only after you enable **Help improve**.
- The game’s read-only telemetry on `127.0.0.1`, only when you enable it: ship identity and instruments,
  warnings, doors, weapons, actor vitals, environment, seat, and on-foot/EVA state.
- `actionmaps.xml`, read only, to display your bindings for the closed list of one-tap controls.
- The active process name, only to refuse a control tap unless Star Citizen is in front.
- The RSI Launcher log during setup, only to find Star Citizen folders. Login data is never opened.

The setup step can add `grpc.client.server.enabled = 1` to `USER.cfg` after you agree. The uninstaller
removes that line.

## What is stored

The PC data folder contains settings, paired-device records with hashed tokens, a locally generated TLS
certificate, and setup state needed for uninstall. It contains no RSI password or account token.

Logging is off by default. If you enable **Help improve**, the PC stores small rotating mode and connection
journals plus a bounded set of scanner-area failure screenshots. Android applies the same opt-in rule to its
connection journal. Turning the switch off asks before deleting the accumulated files.

**Export…** creates one ZIP only after showing its contents and warning that screenshots may show your name
or chat. Its text summary removes paths, user and computer names, pairing codes and IP addresses. Nothing is
sent automatically; you choose whether to share the local archive.

iOS keeps settings and its PC pairing in device-only storage. Android keeps them in app-private storage;
backups are disabled. Neither app requests camera, microphone, location, contacts, or photo access.

## Local network

After pairing, the encrypted and certificate-pinned link carries scanner answers, telemetry, the control
catalogue, and one requested game action per tap. Before pairing, a device receives none of that data.
There is no relay or cloud server. Bonjour/mDNS discovery stays on the local network.

## Your control

You can disable telemetry, device control, or the local link separately. Forgetting a paired device
disconnects it. Uninstall removes the program, its firewall rules, and the added `USER.cfg` line; it asks
before deleting settings and pairings.
