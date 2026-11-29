from pathlib import Path

import pytest

from sc_signature.matcher import collisions, load_table, match, parse_table

ROOT = Path(__file__).resolve().parent.parent
TABLE = load_table(ROOT / "shared" / "signatures.csv")


def names(res):
    return [(c.entry.name, c.count) for c in res.candidates]


def test_table_loads_all_rows():
    ship = [e for e in TABLE if e.category == "ship"]
    assert len(ship) == 26
    assert {e.category for e in TABLE} == {"ship", "ground", "debris"}
    gold = next(e for e in TABLE if e.name == "Gold")
    assert gold.base == 3585
    assert gold.source and gold.source_url.startswith("https://")


@pytest.mark.parametrize("value,expected", [
    (3585, ("Gold", 1)),
    (10755, ("Gold", 3)),
    (3170 * 2, ("Quantainium", 2)),
    (4300 * 6, ("Ice", 6)),
    (8570, ("Aluminium", 2)),
])
def test_exact_ship(value, expected):
    res = match(value, TABLE, categories=["ship"])
    assert res.exact
    assert names(res)[0] == expected


def test_headline_format():
    assert match(10755, TABLE).headline() == "Gold ×3"


def test_every_exact_group_fit_is_shown():
    hits = names(match(19200, TABLE, categories=["ship"], max_count=15, near_tolerance_pct=0))
    assert ("Savrilium", 6) in hits and ("Aslarite", 5) in hits
    assert names(match(3170 * 4, TABLE, categories=["ship"], near_tolerance_pct=0))[0] == ("Quantainium", 4)


def test_ground_signature_is_size_not_mineral():
    res = match(8000, TABLE)
    assert ("ROC deposit", 2) in names(res)
    assert ("Hand deposit", 0) not in names(res)
    res = match(6000, TABLE, categories=["ground"])
    assert names(res) == [("Hand deposit", 2)]


def test_category_filter():
    debris = names(match(6000, TABLE, categories=["debris"]))
    assert ("Salvage panel", 3) in debris and ("Wreck debris capital", 2) in debris
    assert not match(10755, TABLE, categories=["ground"]).exact


def test_near_only_without_exact():
    res = match(10760, TABLE, categories=["ship"], near_tolerance_pct=0.5)
    assert not res.exact and res.found
    assert names(res)[0] == ("Gold", 3)
    assert res.headline().startswith("≈ ")


def test_unknown():
    res = match(12345, TABLE, categories=["ship"], near_tolerance_pct=0.0)
    assert not res.found
    assert res.headline() == "unknown signature 12345"
    assert match(0, TABLE).headline() == "unknown signature 0"


def test_only_global_count_limit_applies():
    assert match(3585 * 5, TABLE, categories=["ship"], near_tolerance_pct=0).exact
    assert match(4000 * 15, TABLE, categories=["ground"], max_count=15).exact
    assert not match(4000 * 16, TABLE, categories=["ground"], max_count=15, near_tolerance_pct=0).found


def test_aluminium_and_aluminum():
    e = next(e for e in TABLE if e.base == 4285)
    assert e.name == "Aluminium" and "Aluminum" in e.note


def test_short_form_and_placeholders():
    t = parse_table("тип;сигнатура_одного;примечание\nGranite;1920;old\nFoo;заполнить;\n# c\n")
    assert [(e.name, e.category, e.base) for e in t] == [("Granite", "ship", 1920)]


def test_collisions_are_kept_for_the_ui():
    assert 19200 in collisions([e for e in TABLE if e.category == "ship"], 15)


def test_source_columns_parse():
    t = parse_table("name;category;base;note;source;source_url\nX;ship;1000;n;Open table;https://example.test\n")
    assert t[0].source == "Open table" and t[0].source_url == "https://example.test"
    assert match(3000, t).exact and match(4000, t, near_tolerance_pct=0).exact


def test_payload_keeps_every_exact_variant():
    from sc_signature.scanner import result_payload
    res = match(19200, TABLE, categories=["ship"], max_count=15, near_tolerance_pct=0)
    payload = result_payload(res)
    assert len(payload["candidates"]) == len(res.candidates)
    assert payload["more"] == 0


# ---- context: several kinds can make the same sum; the situation orders them, none is hidden

def _ctx(in_space=None, context="ship"):
    ins = {"in_space": True} if in_space else {"altitude": 120.0}
    tel = {"context": context, "age": {"vehicle": 0.2},
           "frames": {"vehicle": {"state": {"flight": {"instruments": ins}}}}}
    return tel, None


def _eval(value, tel=None, hud=None, mode="all"):
    from sc_signature.matcher import load_table, match
    from sc_signature.scanner import scan_context
    from pathlib import Path
    table = load_table(Path(__file__).resolve().parent.parent / "shared" / "signatures.csv")
    allowed, prefer, why = scan_context(mode, tel, hud)
    return match(value, table, max_count=15, categories=allowed, prefer=prefer)


def test_8000_in_space_is_debris():
    r = _eval(8000, *_ctx(in_space=True))
    assert r.candidates[0].entry.category == "debris" and r.candidates[0].count == 4
    assert all(c.entry.category != "ground" for c in r.candidates)     # no ROC in space


def test_8000_in_a_ground_vehicle_on_the_surface_is_roc_first():
    r = _eval(8000, *_ctx(in_space=False, context="vehicle"))
    assert r.candidates[0].entry.name == "ROC deposit" and r.candidates[0].count == 2
    assert any(c.entry.category == "debris" for c in r.candidates)    # the other fit is still listed
    assert "or" in r.headline()


def test_12000_in_space_without_a_mode_lists_every_fit():
    r = _eval(12000, *_ctx(in_space=True))
    cats = {c.entry.category for c in r.candidates}
    assert "ground" not in cats and "debris" in cats     # by the table: only debris kinds fit 12000 in space
    assert len(r.candidates) >= 2 and " · or " in r.headline()


def test_context_does_not_hide_candidates():
    r = _eval(8000, *_ctx(in_space=False, context="ship"))
    assert {c.entry.category for c in r.candidates} >= {"ground", "debris"}


def test_auto_signature_search_uses_short_non_extending_bursts():
    from sc_signature.scanner import auto_search_window

    # Normal row gets the first 0.8 s.
    assert auto_search_window(10.7, True, 10.0, float("-inf"), 0.0)[0] is False
    wide, started, until = auto_search_window(10.8, True, 10.0, float("-inf"), 0.0)
    assert wide and started == 10.8 and until == 12.05
    # Calls during the burst do not extend its deadline.
    assert auto_search_window(11.9, True, 10.0, started, until) == (True, started, until)
    # The normal row is restored between bursts, then search may run again after three seconds.
    assert auto_search_window(12.1, True, 10.0, started, until)[0] is False
    assert auto_search_window(13.8, True, 10.0, started, until)[0] is True


def test_auto_signature_search_stops_outside_scan_modes_or_after_a_pin():
    from sc_signature.scanner import auto_search_window

    assert auto_search_window(20.0, False, 0.0, 10.0, 22.0) == (False, 10.0, 0.0)
    assert auto_search_window(20.5, True, 20.0, 10.0, 0.0)[0] is False
