"""No live inputs. All log events come from the approved anonymised fixture."""
import json
from pathlib import Path

from sc_signature.gamelog import Contracts, GameLog, Session

FIXTURE = Path(__file__).parent / "fixtures/gamelog-5.0.205-anon.log"
LINES = FIXTURE.read_text(encoding="utf-8").splitlines()


def lines(*terms):
    return [line for line in LINES if all(term in line for term in terms)]


def test_session_merges_by_id_and_ignores_markers_without_acceptance():
    session = Session()
    for line in sorted(LINES):
        session.parse(line)
    frames = {}
    session.enrich(frames)
    missions = frames["actor"]["state"]["missions"]
    assert len(missions) == 3
    first, second, third = missions
    assert first["title"] == "Cease and Desist - (Chad Barriga)"
    assert first["current_objective"]["text"] == "Return to Cave"
    assert second["reputation"] == "50"
    assert third["status"] == "done" and third["result"] == "Complete" and third["reputation"] == "100"
    assert session.missions[first["contract_id"]]["contractDefinitionId"].endswith("-916")
    assert session.states and "INPROGRESS" in session.states.values()
    assert session.objectives and session.zone["monitored"] is True
    assert "PlayerId" not in json.dumps(frames) and "10.0.0.1" not in json.dumps(frames)
    state = {"tracked_contract": {"revision": 7, "details": {
        "contract_id": second["contract_id"], "title": second["title"], "giver_name": "Eckhart",
        "objectives_completed": 2, "objectives_total": 3, "ends_at_unix_ms": 1234}}}
    original = {"state": state}
    frames = {"actor": original}
    session.enrich(frames)
    assert "missions" not in state
    merged = frames["actor"]["state"]["missions"]
    assert len(merged) == 3 and merged[0]["status"] == "tracked"
    assert merged[0]["revision"] == 7 and merged[0]["objectives_total"] == 3
    assert merged[0]["reputation"] == "50"
    state["tracked_contract"]["details"]["contract_id"] = "another"
    session.enrich(frames)
    assert len(frames["actor"]["state"]["missions"]) == 4


def test_objective_text_by_id_and_template_does_not_replace_resolved_text():
    s = Session()
    for line in lines("<CLocalMissionPhaseMarker::CreateMarker>") + lines("<ObjectiveUpserted>"):
        s.parse(line)
    s.parse(lines("<SHUDEvent_OnNotification>", "Contract Accepted:")[0])
    s.parse(lines("<CMissionLogEntry::UpdateActiveObjective>", "Go to ~mission(Location)")[0])
    frames = {}
    s.enrich(frames)
    assert frames["actor"]["state"]["missions"][0]["current_objective"]["text"] == "Go to ~mission(Location)"
    s.parse(lines("<SHUDEvent_OnNotification>", "New Objective:")[0])
    s.parse(lines("<CMissionLogEntry::UpdateActiveObjective>", "Go to ~mission(Location)")[0])
    s.enrich(frames)
    assert frames["actor"]["state"]["missions"][0]["current_objective"]["text"] == "Go to Cave"


def test_zone_precedence_shard_and_quantum():
    s = Session()
    for zone, flag in (("Armistice Zone", "armistice_zone"), ("Private Property", "private_property")):
        s.parse(lines("<SHUDEvent_OnNotification>", "Entering " + zone)[0])
        assert s.zone[flag]
        s.parse(lines("<SHUDEvent_OnNotification>", "Leaving " + zone)[0])
        assert not s.zone[flag]
    s.parse(lines("<SHUDEvent_OnNotification>", "Jurisdiction")[0])
    s.parse(lines("<Join PU>")[0])
    assert s.shard.startswith("ptu_")
    s.parse(lines("<Update Shard Id>")[-1])
    s.parse(lines("Requested Fuel")[0])
    s.parse(lines("Selected Quantum Target")[0])
    s.parse(lines("Quantum Drive Arrived")[0])
    frames = {"actor": {"state": {"location": {"armistice_zone": True}}}}
    s.enrich(frames)
    location = frames["actor"]["state"]["location"]
    assert location["armistice_zone"] is False
    assert location["jurisdiction"]["display_name"] == "microTech"
    assert frames["game"]["log_shard"].startswith("pub_")
    assert frames["log_quantum"] == {"target": "99", "fuel_requested": True, "phase": "arrived"}


def test_activity_is_bounded_and_result_matches_shop_request():
    s = Session()
    for line in LINES:
        s.parse(line)
    assert len(s.activity) == 20
    assert {e["kind"] for e in s.activity} == {"hangar", "recovery", "delivery", "shop"}
    shop = s.activity[-1]
    assert "26000 aUEC" in shop["detail"] and "Success" in shop["detail"]
    assert shop["time"] == "07:25:37"
    assert s.activity[0]["kind"] == "hangar"
    for line in lines("Medical Device"):
        s.parse(line)
    assert s.activity[0]["kind"] == "hangar"  # a tutorial is not a medical bed


def test_tail_from_eof_partial_line_rotation_and_truncation(tmp_path):
    path = tmp_path / "Game.log"
    accepted = lines("<SHUDEvent_OnNotification>", "Contract Accepted:")[0] + "\n"
    path.write_text(accepted)
    tail = GameLog(tmp_path)
    tail.poll()
    assert not tail.session.missions
    with path.open("a") as stream:
        stream.write(accepted[:70])
    tail.poll()
    assert not tail.session.missions
    with path.open("a") as stream:
        stream.write(accepted[70:])
    tail.poll()
    assert len(tail.session.missions) == 1
    path.rename(tmp_path / "old")
    path.write_text(lines("<Join PU>")[0] + "\n")
    tail.poll()
    assert not tail.session.missions and tail.session.shard
    path.write_text(accepted)
    tail.poll()
    assert len(tail.session.missions) == 1 and not tail.session.shard
    assert path.read_text() == accepted


def test_skips_unrecognised_events_and_incomplete_lines():
    s = Session()
    for line in LINES:
        s.parse(line[:37])
    for line in lines("<UpdateNotificationItem>"):
        s.parse(line)
    frames = {}
    s.enrich(frames)
    assert not frames


def test_contracts_exact_id_or_unique_full_template_and_giver():
    a = {"id": "a", "title": "Deliver [ITEM] to [LOCATION].", "contractorName": "Covalex", "rewardUEC": 75}
    b = {**a, "id": "b"}
    db = Contracts([a])
    assert db.match("", "Covalex", "Deliver supplies to ArcCorp.") == a
    assert db.match("absent", "Covalex", "Deliver supplies to ArcCorp.") == a
    assert not db.match("", "Covalex", "Deliver supplies to ArcCorp!")
    assert not db.match("", "Covalex", "Deliver  to ArcCorp.")
    assert not db.match("", "Cova", "Deliver supplies to ArcCorp.")
    db = Contracts([a, b])
    assert not db.match("", "Covalex", "Deliver supplies to ArcCorp.")
    assert db.match("b", None, None) == b
    assert not Contracts([a, a]).match("a", "Covalex", "Deliver supplies to ArcCorp.")


def test_log_first_appears_then_channel_is_replaced(tmp_path):
    live, ptu = tmp_path / "LIVE", tmp_path / "PTU"
    live.mkdir()
    ptu.mkdir()
    tail = GameLog(live)
    tail.poll()
    accepted = lines("<SHUDEvent_OnNotification>", "Contract Accepted:")[0] + "\n"
    (live / "Game.log").write_text(accepted)
    tail.poll()
    assert len(tail.session.missions) == 1
    tail = GameLog(ptu)
    (ptu / "Game.log").write_text(lines("<Join PU>")[0] + "\n")
    tail.poll()
    assert tail.session.shard and not tail.session.missions


def test_definition_enriches_only_the_corresponding_accepted_mission():
    s = Session()
    for line in sorted(LINES):
        s.parse(line)
    mid, row = next((k, v) for k, v in s.missions.items() if v.get("accepted") and v.get("contractDefinitionId"))
    card = {"id": "blueprint-a", "name": "Sample Mining Tool"}
    s.contracts = Contracts([{"id": row["contractDefinitionId"], "contractorName": "Sample Giver",
                              "rewardUEC": 150, "systems": ["Sample"], "missionType": "Delivery",
                              "blueprints": [card]}])
    frames = {}
    s.enrich(frames)
    missions = frames["actor"]["state"]["missions"]
    matched = next(m for m in missions if m["contract_id"] == mid)
    assert matched["giver_name"] == "Sample Giver" and matched["reward"] == "150"
    assert matched["blueprints"] == [card] and matched["systems"] == ["Sample"]
    assert matched["mission_type"] == "Delivery"
    for mission in missions:
        if s.missions[mission["contract_id"]].get("contractDefinitionId") != row["contractDefinitionId"]:
            assert "reward" not in mission and "blueprints" not in mission


def test_no_game_log_events_or_fixture_identity_in_shared_samples():
    samples = FIXTURE.parents[2] / "shared" / "protocol"
    assert (samples / "telemetry.json").exists()
    for sample in samples.glob("*.json"):
        text = sample.read_text(encoding="utf-8")
        assert not any(word in text for word in ("10.0.0.1", "PlayerId", "Player[Player]",
                                                 "<Join PU>", "SHUDEvent", "contractDefinitionId"))
        frames = json.loads(text).get("telemetry")
        if isinstance(frames, dict):
            assert not {"activity", "log_quantum"}.intersection(frames.get("frames", {}))
            assert "log_shard" not in frames.get("frames", {}).get("game", {})
