import json
from pathlib import Path

from tools.update_scmdb import PINNED_COMMIT, build, source_markdown


FIXTURE = Path(__file__).parent / "fixtures" / "scmdb"


def test_builds_attributed_subset_from_saved_sample_without_network(tmp_path):
    manifest = build(FIXTURE, tmp_path, channel="ptu", commit=PINNED_COMMIT, exported_on="2026-12-02")

    assert manifest["gameVersion"] == "5.0.0-ptu.sample"
    assert manifest["mirrorCommit"] == PINNED_COMMIT
    assert set(manifest["files"]) == {"contracts.json", "blueprints.json", "equipment.json", "mining.json", "salvage.json", "signatures.json", "mining_solver_vectors.json"}

    contracts = json.loads((tmp_path / "contracts.json").read_text())["contracts"]
    assert contracts[0]["blueprints"][0]["id"] == "blueprint-a"
    assert "prerequisites" not in contracts[0]
    mining = json.loads((tmp_path / "mining.json").read_text(encoding="utf-8"))
    assert [element["name"] for element in mining["elements"]] == ["Astatium (Ore)", "Boron (Raw)", "Cobaltite"]
    assert mining["locations"][0]["groups"][0]["groupName"] == "SpaceShip_Mineables"

    salvage = json.loads((tmp_path / "salvage.json").read_text(encoding="utf-8"))
    assert salvage["locations"][0]["groups"][0]["deposits"][0]["presetName"] == "Salvage Sample"

    signatures = json.loads((tmp_path / "signatures.json").read_text(encoding="utf-8"))
    assert signatures["elements"] == [
        {"elementId": "ore-a", "groundScanSignature": 4000, "name": "Astatium", "scanSignature": 1234},
        {"elementId": "ore-b", "name": "Boron", "scanSignature": 2345},
        {"elementId": "gem-c", "fpsScanSignature": 3000, "name": "Cobaltite"},
    ]
    assert "Data: SCMDB (scmdb.net)" in source_markdown(manifest)

    index = json.loads((tmp_path / "blueprints.json").read_text(encoding="utf-8"))
    assert index["schema"] == 2
    assert index["coverage"] == {"blueprints": 2, "withMissions": 1, "withOres": 2, "withLocations": 2}
    blueprint = next(row for row in index["blueprints"] if row["id"] == "blueprint-a")
    assert blueprint["ores"] == ["Astatium", "Boron", "Cobaltite"]  # Pouchweed is crafted with, not mined
    assert blueprint["missionGroups"][1]["giver"] == "Sample Giver"
    assert [page["id"] for page in index["locationPages"]] == ["Sample::Sample belt", "Sample::Sample moon"]
    assert "valueAUECPerSCU" not in json.dumps(index)  # no placeholder fields for data SCMDB does not have
    assert isinstance(json.loads((tmp_path / "mining_solver_vectors.json").read_text(encoding="utf-8"))["cases"], list)


def test_rejects_channel_with_mismatched_data_version(tmp_path):
    source = tmp_path / "source"
    (source / "data").mkdir(parents=True)
    for fixture in (FIXTURE / "data").iterdir():
        target = source / "data" / fixture.name
        target.write_bytes(fixture.read_bytes())
    equipment = source / "data" / "mining_equipment-5.0.0-ptu.sample.json"
    data = json.loads(equipment.read_text(encoding="utf-8"))
    data["version"] = "wrong"
    equipment.write_text(json.dumps(data), encoding="utf-8")

    try:
        build(source, tmp_path / "out", channel="ptu", commit=PINNED_COMMIT, exported_on="2026-12-02")
    except ValueError as exc:
        assert "do not match" in str(exc)
    else:  # pragma: no cover - makes the failure clearer than a bare assertion
        raise AssertionError("mismatched source version was accepted")


def test_live_5_0_without_a_live_5_0_set_takes_the_nearest_set_and_says_so():
    """19.12.2026: LIVE went to 5.0, the mirror had live 4.10.3 and ptu 5.0.0. LIVE then gets the ptu 5.0.0 set;
    the files say dataChannel 'ptu' and the real version, so the label reads 'PTU 5.0.0', never 'LIVE 5.0'."""
    from tools.update_scmdb import data_channel_for
    versions = {"live": "4.10.3-live.13220821", "ptu": "5.0.0-ptu.13461600"}
    assert data_channel_for("live", "5.0", versions) == "ptu"
    assert data_channel_for("live", "4.10", versions) == "live"
    assert data_channel_for("live", None, versions) == "live"
    assert data_channel_for("ptu", None, versions) == "ptu"
    assert data_channel_for("live", "5.1", versions) == "live"     # nothing nearer: keep its own set
    versions["live"] = "5.0.1-live.1"
    assert data_channel_for("live", "5.0", versions) == "live"      # a real LIVE 5.0 set wins as soon as it exists


def test_nearest_set_manifest_names_what_it_serves(tmp_path):
    manifest = build(FIXTURE, tmp_path, channel="ptu", commit=PINNED_COMMIT, exported_on="2026-12-19", serves="live")
    assert manifest["channel"] == "live" and manifest["dataChannel"] == "ptu" and "nearest set" in manifest["note"]
    index = json.loads((tmp_path / "blueprints.json").read_text(encoding="utf-8"))
    assert index["channel"] == "live" and index["dataChannel"] == "ptu"    # folder identity + label source
    assert "data: ptu" in source_markdown(manifest)
