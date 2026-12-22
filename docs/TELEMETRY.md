# Game telemetry: what it is and where it comes from

SC Signature can read Star Citizen's **local, read-only telemetry stream**. I document the mechanism here so anyone can check the source.

## The API

- Service: `sc.game.telemetry.v1.GameTelemetryService`, method `TelemetryStream`.
- Address: the game's local gRPC server on `127.0.0.1` (community guides commonly use port `2942`).
- Content: vehicle, weapons, events, actor, force-feedback and turret frames.  In 5.0 it also carries frame/game
  diagnostics, operator mode, location/contracts/crime stat, shields/hull/master mode/quantum travel.
- Access: read-only. SC Signature listens; it does not call a method that changes the game.

## Public community references

CIG does not document this API and may change it with a patch. I learned about it from:

- [sc-telemetry-deck](https://github.com/Sokren/sc-telemetry-deck)
- [Star Citizen API integration](https://gist.github.com/zolij/5191b9c4ca28c6b476bb679dca34e2a9)
- [sc-telemetry-gateway](https://github.com/zolij/sc-telemetry-gateway)
- [StarCitizenTelemetry](https://github.com/magmahindenburg/StarCitizenTelemetry)
- [scpages/telemetry](https://github.com/scpages/telemetry)
- [sctelemetry](https://github.com/crypticsh/sctelemetry)
- [StarCitizenTelemetryServerExample](https://github.com/NoNaNelson/StarCitizenTelemetryServerExample)
- [StarCitizen-Telemetry-HUD](https://github.com/Klauensprung/StarCitizen-Telemetry-HUD)
- [pitboard](https://github.com/zwitched/pitboard)
- [Edge Cockpit](https://edge-cockpit.canilho.net/)
- [schotkey](https://github.com/sitapson/schotkey)

## Enable it

- **5.0 (LIVE 5.0.205 and later):** the selected channel's `USER.cfg` (for example
  `…\StarCitizen\LIVE\USER.cfg`) needs these lines, then restart the game:

  ```cfg
  grpc.client.server.enabled = 1
  grpc.client.server.port = 2942
  server.game.telemetry.enabled = 1
  server.game.telemetry.passphrase = <your passphrase>
  ```

  Since 5.0 the game asks every telemetry client for a passphrase: the client sends it as gRPC metadata
  `authorization: Bearer <passphrase>`, otherwise the game answers *UNAUTHENTICATED*. The game's own description:
  "Up to 128 characters. When empty while Game Telemetry is on, the game generates one and saves it in the profile."
  I read the passphrase each time I connect: from `USER.cfg` when it sets one, otherwise from the game's own setting
  (LIVE 5.0.205 keeps the in-game Game Telemetry switch and its passphrase in the profile,
  `user\client\0\Profiles\default\attributes.xml`, attribute `GameTelemetryPassphrase`; only read, never written).
  If neither has one, the setup step adds one random passphrase (64 hex characters) to `USER.cfg` with the other lines;
  a passphrase you or the game set is used as it is.
  The passphrase stays on this PC: it is never shown, logged, saved elsewhere or sent to the tablet.

  LIVE/PTU/EPTU/TECH-PREVIEW folders may sit side by side.  SC Signature's **Game channel** setting defaults to
  Auto, which follows the running `Bin64\StarCitizen.exe`; it edits only that channel's `USER.cfg` and backs up an
  existing 5.0 file before appending its lines. Uninstall removes exactly the lines it added.
- **4.10 (older builds):** set the user environment variable `GRPC_CLIENT_SERVER_ENABLED=true`, then restart the launcher.

## Schema

The game does not expose gRPC reflection. Community tools such as
[sc_make_proto](https://github.com/Purzifal/sc_make_proto) generate the schema from the game client. The schema under
`telemetry/proto/` is generated from the 5.0 descriptor dump and is wire-compatible with 4.10: every 4.10 field
keeps its number and type. Run `python tools/descriptor_to_proto.py --check --python`: it regenerates the public
5.0 superset and Python stubs, then checks 4.10 in a temporary directory without writing over those sources.

## Testing without the game

The local simulator implements the same loopback gRPC service without starting
the game. It builds messages from the checked-in 5.0 descriptor dumps, rather
than from the PC client's generated classes.

```sh
cd sc-signature
python -m tools.sim_telemetry
```

It listens only on `127.0.0.1:2942` and plays the looping `tour` at 10 frames
per second. The tour is: 5 s on foot, 3 s boarding, 6 s take-off, 17 s of
quantum states (OFF, IDLE, ALIGNING, TRAVELING, COOLDOWN), 10 s scanning, 10 s
combat, then landing and exit. Use `--scenario foot`, `flight`, `quantum`,
`scan`, or `combat` to hold one part of the story. `--port`, `--hz`, and
`--duration` are useful for an isolated test run.

```sh
python -m tools.sim_telemetry --scenario quantum --port 2943
python -m tools.sim_telemetry --record /tmp/sc-telemetry.jsonl --duration 30
python -m tools.sim_telemetry --replay /tmp/sc-telemetry.jsonl
```

`--record` writes one `TelemetryStreamResponse` JSON object per line;
`--replay` loops those frames. To test a LIVE 4.10 client, use
`--schema 4.10`: that service exposes only `TelemetryStream`, and does not set
or advertise fields introduced in 5.0.

## What I do not do

I do not read memory, inject code or change game files beyond the telemetry setting above.  On 5.0 a listed game
action may receive one deliberate, allow-listed tablet tap through `TriggerGameAction`; otherwise the existing one-key
press path is used.  No repeats, macros or non-loopback connection are used.

