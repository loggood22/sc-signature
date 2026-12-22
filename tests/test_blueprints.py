"""Blueprint chain: blueprint -> missions -> ingredient -> ore -> places -> location page.

The fixture checks the importer's rules; the shipped index checks real SCMDB rows that the owner
looked at (Greatsword cannon, Akiro Cluster).  Android BlueprintIndexTest.kt and iOS
BlueprintIndexTests.swift hold the same expectations against the same shipped file.
"""
import json
from pathlib import Path

from sc_signature import blueprints as bp
from tools.update_scmdb import PINNED_COMMIT, build

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "scmdb"
SHIPPED = ROOT / "shared" / "scmdb" / "ptu" / "blueprints.json"


def built(tmp_path):
    build(FIXTURE, tmp_path, channel="ptu", commit=PINNED_COMMIT, exported_on="2026-12-02")
    return bp.load_index(tmp_path / "blueprints.json")


def test_ingredients_carry_units_and_item_ingredients(tmp_path):
    index = built(tmp_path)
    tool = bp.search(index, "mining tool")[0]
    rows = {m["name"]: m for m in tool["materials"]}
    assert bp.quantity(rows["Astatium"]) == "2 SCU" and rows["Astatium"]["minQuality"] == 500
    assert bp.quantity(rows["Boron"]) == "0.25 SCU" and "minQuality" not in rows["Boron"]
    assert bp.quantity(rows["Cobaltite"]) == "4 pcs" and rows["Cobaltite"]["mineable"] is True
    assert rows["Pouchweed"]["mineable"] is False          # an ingredient nobody mines
    assert tool["ores"] == ["Astatium", "Boron", "Cobaltite"]
    assert rows["Astatium"]["slot"] == "Frame"


def test_missions_grouped_by_giver_and_merged_across_systems(tmp_path):
    tool = bp.search(built(tmp_path), "mining tool")[0]
    assert [g["giver"] for g in tool["missionGroups"]] == ["Another Giver", "Sample Giver"]
    sample = tool["missionGroups"][1]["missions"]
    assert [m["name"] for m in sample] == ["Sample Contract", "Hard Sample"]   # by reputation
    assert sample[0]["systems"] == ["Other", "Sample"]                         # one row, both systems
    assert bp.mission_line(sample[0]) == "Applicant · Other, Sample · 50% chance"
    assert bp.mission_line(sample[1]) == "Veteran · rep 15000 · Sample"


def test_rock_type_admixture_and_nq_hq_parts(tmp_path):
    index = built(tmp_path)
    moon = bp.location_page(index, "Sample::Sample moon")
    ores = {o["name"]: o for o in moon["ores"]}
    boron = ores["Boron"]["rocks"][0]
    # two parts of one ore are present at once: summed, the higher-quality part kept as HQ
    assert (boron["rock"], boron["min"], boron["max"], boron["hqMin"], boron["hqMax"]) == ("Boron", 34.0, 90.0, 5.7, 11.7)
    assert boron["share"] == 70.0
    # Astatium is the main ore of its own rock and an admixture (2 x 2-5 %) in the Boron rock
    astatium = [(r["rock"], r["min"], r["max"]) for r in ores["Astatium"]["rocks"]]
    assert astatium == [("Astatium", 10.0, 80.0), ("Boron", 4.0, 10.0)]
    assert ores["Cobaltite"]["methods"] == ["hand"] and ores["Cobaltite"]["signatures"] == {"hand": 3000}
    assert moon["refineries"] == [{"name": "Sample refinery", "bonuses": {"Astatium": -3, "Boron": 7}}]


def test_places_sorted_by_best_yield_and_also_here_lookup(tmp_path):
    index = built(tmp_path)
    tool = bp.search(index, "mining tool")[0]
    astatium = bp.places(index, "Astatium")
    assert [p["location"] for p in astatium] == ["Sample belt", "Sample moon"]   # 100 % of belt rocks vs 30 %
    assert astatium[0]["rockShare"] == 100.0 and astatium[1]["rockShare"] == 30.0
    assert bp.also_here(index, tool, "Astatium", "Sample::Sample moon") == ["Boron", "Cobaltite"]
    assert bp.also_here(index, tool, "Astatium", "Sample::Sample belt") == []
    cannon = bp.search(index, "cannon")[0]
    assert cannon["category"] == "Ship weapon" and cannon["subtypeLabel"] == "Size 2"
    assert bp.also_here(index, cannon, "Astatium", "Sample::Sample moon") == []    # single-ore blueprint


def test_search_and_categories(tmp_path):
    index = built(tmp_path)
    assert bp.categories(index)[0] == bp.ALL
    assert [r["name"] for r in bp.search(index, "", "Ship weapon")] == ["Sample Cannon"]
    assert [r["name"] for r in bp.search(index, "cobaltite")] == ["Sample Mining Tool"]


def test_formatting_matches_mobile():
    assert [bp.number(v) for v in (0.64, 4.0, 44.0, 9.7, 0.005, -0.0)] == ["0.64", "4", "44", "9.7", "0.005", "0"]
    assert bp.percent_range(44.0, 100.0) == "44–100%" and bp.percent_range(5.0, 5.0) == "5%"
    assert [bp.signed_percent(v) for v in (0.95, -0.4, 0.0)] == ["+95%", "−40%", "0%"]


def test_shipped_index_greatsword_chain():
    index = bp.load_index(SHIPPED)
    cannon = next(r for r in index["blueprints"] if r["name"] == "10-Series Greatsword Cannon")
    assert [bp.quantity(m) for m in cannon["materials"]] == ["0.64 SCU", "0.09 SCU", "0.32 SCU"]
    assert cannon["missionGroups"][0]["giver"] == "Headhunters"
    iron = bp.places(index, "Iron")
    assert all(a["bestMax"] >= b["bestMax"] for a, b in zip(iron, iron[1:]))
    assert iron[0]["location"] == "Pyro V-c (Adir)"
    assert bp.also_here(index, cannon, "Iron", "Pyro::Akiro Cluster") == ["Riccite"]
    akiro = {o["name"]: o for o in bp.location_page(index, "Pyro::Akiro Cluster")["ores"]}
    # the owner's question: Hephaestanite sits in Silicon rock, Laranite in Riccite rock (admixtures)
    assert [(r["rock"], r["min"], r["max"]) for r in akiro["Hephaestanite"]["rocks"]] == [("Silicon", 4.0, 10.0)]
    assert [(r["rock"], r["min"], r["max"]) for r in akiro["Laranite"]["rocks"]] == [("Riccite", 5.0, 10.0)]
    assert akiro["Copper"]["rocks"][0]["hqMin"] == 5.7 and akiro["Copper"]["rocks"][0]["max"] == 90.0


def test_shipped_index_is_small_enough_for_phones():
    assert SHIPPED.stat().st_size < 5_000_000
    assert json.loads(SHIPPED.read_text(encoding="utf-8"))["schema"] == bp.SCHEMA


def test_reference_search_ore_place_system_and_methods(tmp_path):
    index = built(tmp_path)
    assert [o['name'] for o in bp.reference_ores(index, 'sample moon cobalt', 'hand')] == ['Cobaltite']
    assert bp.reference_ores(index, 'sample belt cobalt', 'hand') == []
    assert [p['location'] for p in bp.reference_places(index, 'cobalt sample', 'hand')] == ['Sample moon']
    assert bp.reference_places(index, 'cobalt', 'ship') == []
    assert bp.reference_ores(index, 'does not exist') == []


def test_material_reverse_lookup_includes_unmineable_and_exact_names(tmp_path):
    index = built(tmp_path)
    assert bp.material_names(index, ' pouch ') == ['Pouchweed']
    assert [b['name'] for b in bp.uses(index, 'Pouchweed')] == ['Sample Mining Tool']
    assert len(bp.uses(index, 'Astatium')) == 2
    assert bp.uses(index, 'Astati') == []
    assert bp.places(index, 'Pouchweed') == []


def test_scan_ore_canonicalization():
    index = bp.load_index(SHIPPED)
    assert bp.ore_name(index, '  TORITE (Ore)') == 'Torite'
    assert bp.ore_name(index, 'Torite') == 'Torite'
    assert bp.ore_name(index, 'Salvage') is None


def test_reference_has_all_rocks_not_just_richest(tmp_path):
    index = built(tmp_path)
    moon = bp.location_page(index, 'Sample::Sample moon')
    ore = next(o for o in moon['ores'] if o['name'] == 'Astatium')
    assert len(ore['rocks']) == 2
    assert {r['share'] for r in ore['rocks']} == {30, 70}


def quality_slot(minimum=0):
    return {'name': 'Frame', 'minimumQuality': minimum, 'modifiers': [
        {'propertyKey': 'damage', 'propertyName': 'Damage', 'startQuality': 0, 'endQuality': 500,
         'modifierAtStart': 0.8, 'modifierAtEnd': 1},
        {'propertyKey': 'damage', 'propertyName': 'Damage', 'startQuality': 500, 'endQuality': 1000,
         'modifierAtStart': 1, 'modifierAtEnd': 1.4},
    ]}


def test_quality_interpolation_boundaries_and_minimum():
    slot = quality_slot()
    assert [bp.slot_effects(slot, q)['damage'][1] for q in (-1, 0, 250, 500, 750, 1000, 1100)] == [0.8, 0.8, 0.9, 1, 1.2, 1.4, 1.4]
    assert bp.slot_effects(quality_slot(750), 0)['damage'][1] == 1.2


def test_quality_aggregates_deltas_and_rounds_additive_once():
    import pytest
    slot = quality_slot()
    assert bp.quality_effects({'qualitySlots': [slot, slot]}, [750, 750])[0][1] == pytest.approx(1.4)
    additive = {'name': 'Pips', 'minimumQuality': 0, 'modifiers': [
        {'propertyKey': 'power', 'propertyName': 'Power', 'startQuality': 0, 'endQuality': 1000,
         'modifierAtStart': 0, 'modifierAtEnd': 3, 'additive': True}]}
    assert bp.quality_effects({'qualitySlots': [additive, additive]}, [250, 250]) == [('Power', 2, True)]
    assert bp.quality_effects({'qualitySlots': []}, []) == []
    assert bp.effect_text(1.2, False) == '×1.200 · +20.00%'


def test_shipped_quality_profiles_and_source_minimums():
    import pytest
    index = bp.load_index(SHIPPED)
    arms = next(b for b in index['blueprints'] if b['name'] == 'Aves Arms')
    effects = dict((n, v) for n, v, _ in bp.quality_effects(arms, [1000]*3))
    assert effects['Damage Mitigation'] == pytest.approx(1.1)
    assert effects['Max Temp'] == pytest.approx(1.2)
    metamaterial = next(b for b in index['blueprints'] if b['name'] == 'Metamaterial Test #146')
    assert [s['minimumQuality'] for s in metamaterial['qualitySlots']] == [700, 700]
    assert all(len(b['qualitySlots']) == len({m['slot'] for m in b['materials']}) for b in index['blueprints'])


def test_importer_retains_quality_curves_and_deduplicates_profiles():
    from tools.update_scmdb import blueprint_index
    crafting = json.loads((FIXTURE / 'data/crafting_blueprints-5.0.0-ptu.sample.json').read_text())
    mining = json.loads((FIXTURE / 'data/mining_data-5.0.0-ptu.sample.json').read_text())
    merged = json.loads((FIXTURE / 'data/merged-5.0.0-ptu.sample.json').read_text())
    modifier = quality_slot()['modifiers'][0]
    crafting['blueprints'][0]['tiers'][0]['slots'][0]['modifiers'] = [modifier]
    duplicate = dict(crafting['blueprints'][0], guid='duplicate')
    crafting['blueprints'].append(duplicate)
    index = blueprint_index(crafting, mining, merged)
    a = next(b for b in index['blueprints'] if b['id'] == 'blueprint-a')
    other = next(b for b in index['blueprints'] if b['id'] == 'duplicate')
    assert a['qualityKey'] == other['qualityKey']
    profile = index['qualityProfiles'][a['qualityKey']]
    assert profile[0] == {'name': 'Frame', 'minimumQuality': 500, 'modifiers': [modifier]}
    assert len(index['qualityProfiles']) == 2
