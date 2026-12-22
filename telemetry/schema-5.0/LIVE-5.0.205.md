# LIVE 5.0.205 (19.12.2026)

The descriptors were dumped again from the LIVE 5.0.205.33738 executable (read only) when 5.0 reached LIVE.
`api.proto.txt` and `types.proto.txt` are identical, line for line, to the PTU 5.0.202 dump already in this folder,
so the generated code did not change.

What changed in LIVE compared with the PTU builds tried before: the service runs, and it asks for a passphrase.
A client sends gRPC metadata `authorization: Bearer <passphrase>`, where the passphrase is the value of
`server.game.telemetry.passphrase` in the channel's USER.cfg (the game's own text: "Up to 128 characters. When
empty while Game Telemetry is on, the game generates one and saves it in the profile."). Without it the game answers
UNAUTHENTICATED: "Missing or wrong telemetry passphrase. Send 'authorization: Bearer <passphrase>'."
