# SCMDB — LIVE / PTU

**Attribution:** [Data: SCMDB (scmdb.net)](https://scmdb.net/)

Both sets come from commit `6b826f33e36c65ed7a3f1a2cc22d4e8ae176b97b` of the public SCMDB mirror (2026-12-19) with one
command: `python tools/update_scmdb.py --channel all --live-game 5.0`.

- [LIVE 5.0.0: source, permission and contents](live/SOURCE.md), [manifest](live/manifest.json).
- [PTU: source, permission and contents](ptu/SOURCE.md), [manifest](ptu/manifest.json). The mirror has no PTU set at this
  commit, so this folder carries the LIVE set and says so (`dataChannel`).
