"""PC visual profiles remain distinct while safety colours keep one meaning."""

from sc_signature.ui_style import PROFILE_IDS, PROFILES, profile


def test_profiles_have_stable_ids_and_complete_palettes():
    assert PROFILE_IDS == ("flight", "tactical", "industrial", "glass")
    required = {"bg", "panel", "panel_hi", "line", "fg", "dim", "accent", "safe", "caution", "alert"}
    assert all(set(PROFILES[key]) == required for key in PROFILE_IDS)


def test_unknown_profile_falls_back_to_flight_copy():
    picked = profile("missing")
    assert picked == PROFILES["flight"]
    assert picked is not PROFILES["flight"]


def test_visual_palettes_differ_but_safety_semantics_do_not():
    visual = {(p["bg"], p["panel"], p["accent"]) for p in PROFILES.values()}
    assert len(visual) == len(PROFILE_IDS)
    assert len({p["caution"] for p in PROFILES.values()}) == 1
    assert len({p["alert"] for p in PROFILES.values()}) == 1
