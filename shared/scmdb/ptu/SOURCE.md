# SCMDB data source

**Attribution:** [Data: SCMDB (scmdb.net)](https://scmdb.net/)

- Mirror: [https://github.com/KrovaxCode/SCMDB_DATA](https://github.com/KrovaxCode/SCMDB_DATA)
- Pinned mirror commit: `6b826f33e36c65ed7a3f1a2cc22d4e8ae176b97b`
- Channel / game version: `ptu` / `5.0.0-live.13468618`  (data: live — the mirror has no ptu set for this game version yet: nearest set live 5.0.0-live.13468618)
- Mirror data generated: `2026-12-19T08:44:27Z`
- Exported: `2026-12-19`

## Permission

SCMDB's author granted written permission on 2026-12-01 to use the data from the public
mirror, with attribution. The permission covers SC Signature; the data are not under the
MIT License of the source code.

## Licence note

At the pinned mirror commit, the repository contains only `data/` JSON files: it has
no `README` or `LICENSE` file.  Therefore this project does not infer or quote a
licence from the mirror; the written permission above and the attribution are kept
with every exported snapshot.

## Generated files

- `signatures.json`: scan-signature values for mineable elements.
- `mining.json`: elements, compositions, mineable locations, terrain, clustering and refineries.
- `equipment.json`: mining lasers, modules, gadgets and FPS tools.
- `salvage.json`: salvage spawn groups and their locations (not scanner RS values).
- `blueprints.json`: blueprints (ingredients in SCU or pieces, contracts by giver), ores with their
  places ordered by best yield, location pages, the "also here" routes for each ingredient set,
  and deduplicated quality profiles (first recipe option per slot, original SCMDB curves and minima).
- `contracts.json`: contract definitions, title templates, rewards and blueprint links for the PC.
- `mining_solver_vectors.json`: shared Python-generated breakability test cases.
- `manifest.json`: reproducibility metadata and SHA-256 hashes.
