# Game telemetry: what it is and where it comes from

SC Signature can read Star Citizen's **local, read-only telemetry stream**. I document the mechanism here so anyone can check the source.

## The API

- Service: `sc.game.telemetry.v1.GameTelemetryService`, method `TelemetryStream`.
- Address: the game's local gRPC server on `127.0.0.1` (community guides commonly use port `2942`).
- Content: vehicle, weapons, events, actor, force-feedback and turret frames.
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

- **4.10 LIVE:** set the user environment variable `GRPC_CLIENT_SERVER_ENABLED=true`, then restart the launcher.
- **5.0 PTU:** add `grpc.client.server.enabled = 1`, `grpc.client.server.port = 2942` and
  `server.game.telemetry.enabled = 1` to that channel's `user.cfg`.

## Schema

The game does not expose gRPC reflection. Community tools such as
[sc_make_proto](https://github.com/Purzifal/sc_make_proto) generate the schema from the game client. The schema under
`telemetry/proto/` was generated for 4.10 LIVE and must be regenerated after an incompatible patch.

## What I do not do

I do not read memory, inject code or change game files beyond the telemetry setting above. The only input that can
reach the game is one key press that you deliberately request by tapping a tablet button after enabling control.

