"""Windows overlay policy/content without a Windows desktop: native calls use a replaceable fake."""
import json
from pathlib import Path
from types import SimpleNamespace

from sc_signature.config import DEFAULTS
from sc_signature.overlay import (
    OVERLAY_EX_STYLE,
    WS_EX_LAYERED,
    WS_EX_TRANSPARENT,
    FocusGrace,
    OverlayText,
    OverlayPolicy,
    PassiveHotkey,
    ThreatPlaquePolicy,
    THREAT_LABEL_BASE_PX,
    THREAT_OPACITY,
    alpha_from_transparency,
    clamp_alpha,
    clamp_threat_width,
    fixed_overlay_size,
    overlay_text,
    overlay_hold_s,
    overlay_label_bitmap,
    label_font_path,
    placement_for,
    position_for,
    safe_position,
    should_show,
    signature_answer,
    threat_accent,
    threat_border_gradient,
    transparency_percent,
    threat_color_setting,
    threat_layout_scale,
    threat_level_style,
    threat_font_path,
    threat_palette,
    threat_plaque_foreground,
    threat_plaque_text,
    threat_plaque_width_cap,
    demo_threat_presentation,
    threat_presentation,
    threat_pulse,
    threat_should_show,
    _shield_gradient_edge_bitmaps,
    _threat_frame_bitmap,
    _threat_label_bitmap,
    _threat_plaque_bitmap,
    tk_geometry,
)


class FakeWindows:
    def __init__(self, affinity=True):
        self.style = 0x40000
        self.affinity = affinity
        self.capture_excluded = False
        self.events = []

    def get_ex_style(self, hwnd):
        return self.style

    def set_ex_style(self, hwnd, style):
        self.style = style
        self.events.append(("style", style))

    def set_alpha(self, hwnd, alpha):
        self.events.append(("alpha", alpha))

    def set_color_alpha(self, hwnd, color, alpha):
        self.events.append(("color_alpha", color, alpha))

    def exclude_from_capture(self, hwnd):
        self.events.append(("affinity", hwnd))
        self.capture_excluded = self.affinity
        return self.affinity, "" if self.affinity else "not supported on this Windows build"

    def set_topmost(self, hwnd):
        self.events.append(("topmost", hwnd))


def test_window_flags_and_capture_exclusion_are_applied_before_show():
    api = FakeWindows()
    policy = OverlayPolicy(api, 123)
    assert policy.apply(0.88)
    assert api.style & OVERLAY_EX_STYLE == OVERLAY_EX_STYLE
    assert ("alpha", round(0.88 * 255)) in api.events
    # SetWindowDisplayAffinity guarantees that the app's mss capture cannot see the plaque.
    assert api.events.index(("affinity", 123)) < api.events.index(("topmost", 123))


def test_app_capture_contract_cannot_see_an_excluded_overlay():
    api = FakeWindows()
    OverlayPolicy(api, 123).apply(0.88)
    # Fake capture follows the same Windows contract as mss/Desktop Duplication: an excluded HWND contributes
    # no pixels.  This keeps the assertion platform-independent while testing the replaceable native boundary.
    captured_hwnds = [] if api.capture_excluded else [123]
    assert 123 not in captured_hwnds


def test_opacity_is_limited_to_zero_through_100_percent():
    assert clamp_alpha(-0.20) == 0.0
    assert clamp_alpha(0.20) == 0.20
    assert clamp_alpha(0.88) == 0.88
    assert clamp_alpha(1.0) == 1.0
    assert clamp_alpha(1.20) == 1.0


def test_transparency_slider_has_user_facing_direction():
    assert alpha_from_transparency(0) == 1.0
    assert alpha_from_transparency(100) == 0.0
    assert alpha_from_transparency(12) == 0.88
    assert transparency_percent(1.0) == 0
    assert transparency_percent(0.0) == 100
    assert transparency_percent(0.88) == 12
    assert 0 < transparency_percent(DEFAULTS["overlay"]["alpha"]) < 100


def test_position_setup_temporarily_accepts_mouse():
    api = FakeWindows()
    policy = OverlayPolicy(api, 123)
    policy.apply(0.88)
    policy.set_interactive(True)
    assert not api.style & WS_EX_TRANSPARENT
    policy.set_interactive(False)
    assert api.style & WS_EX_TRANSPARENT


def test_overlay_is_off_by_default_and_focus_has_a_short_grace():
    assert DEFAULTS["overlay"]["show"] is False
    assert "content" not in DEFAULTS["overlay"]      # the multi-line plaque is gone, not just hidden
    assert DEFAULTS["overlay"]["hold_s"] == 8.0
    assert not should_show(False, False, 10, 10)
    assert should_show(True, False, 10, 10)
    assert not should_show(True, False, 10, 10, content_ready=False)
    assert not should_show(True, False, 10, 20)
    assert not should_show(True, False, None, 10)
    assert should_show(False, True, None, 20)  # tray position setup must remain visible
    focus = FocusGrace(0.75)
    assert focus.allows(10, 10, now=100)
    assert focus.allows(10, 20, now=100.74)
    assert not focus.allows(10, 20, now=100.76)
    assert not focus.allows(11, 20, now=100.1)


def _telemetry(**annunciators):
    return {"frames": {"vehicle": {"state": {
        "theme": "gatac", "annunciators": annunciators,
    }}}}


def test_threat_frame_is_off_by_default_and_width_is_clamped():
    assert DEFAULTS["threat_frame"]["enabled"] is False
    assert "width" not in DEFAULTS["threat_frame"] and "color" not in DEFAULTS["threat_frame"]  # per rule now
    assert DEFAULTS["threat_frame"]["rules"]["shld"]["minor"] is False
    assert DEFAULTS["threat_frame"]["rules"]["shld"]["major"] is True
    assert clamp_threat_width(None) == 4
    assert clamp_threat_width(-10) == 2
    assert clamp_threat_width(7.4) == 7
    assert clamp_threat_width(99) == 20
    assert THREAT_OPACITY == 1.0  # fully saturated like the tablet, not the former faint 0.45


def test_annunciators_choose_shape_and_priority_without_using_colour():
    major = threat_presentation(_telemetry(prox="MAJOR_FLASHING", misl="MAJOR_ON", hit="MAJOR_ON"))
    assert major is not None
    assert (major.severity, major.annunciator) == ("major", "prox")
    assert not major.striped and major.pattern == "solid_corners"
    assert major.flashes and major.perimeter and major.level == "strong"

    # Any MAJOR wins over any MINOR; within the level PROX/MISL/HIT have stable priority.
    mixed = threat_presentation(_telemetry(prox="MINOR_FLASHING", misl="MAJOR_ON"))
    assert mixed is not None and (mixed.severity, mixed.annunciator) == ("major", "misl")
    shields = threat_presentation(_telemetry(prox="MINOR_ON", shld="MAJOR_ON", hit="MAJOR_ON"))
    assert shields is not None
    assert (shields.severity, shields.annunciator) == ("major", "shld")
    assert shields.active == ("shld", "hit")
    assert not shields.striped and not shields.flashes and shields.perimeter and shields.level == "medium"
    minor = threat_presentation(_telemetry(prox="MINOR_ON"))
    assert minor is not None and minor.level == "weak"
    assert threat_presentation(_telemetry(prox="NOMINAL", misl="OFF")) is None


def test_threat_frame_rejects_disconnected_or_stale_telemetry():
    live = _telemetry(prox="MAJOR_FLASHING")
    live.update(status="live", age={"vehicle": 0.2})
    assert threat_presentation(live) is not None
    unavailable = dict(live, status="unavailable")
    assert threat_presentation(unavailable) is None
    stale = dict(live, age={"vehicle": 1000.0})
    assert threat_presentation(stale) is None


def test_proximity_and_missile_use_different_shapes_and_large_plaque_contract():
    prox = threat_presentation(_telemetry(prox="MAJOR_ON"))
    missile = threat_presentation(_telemetry(misl="MINOR_ON"))
    assert prox and missile
    assert (prox.pattern, prox.striped) == ("solid_corners", False)
    assert (missile.pattern, missile.striped) == ("zebra", True)
    assert THREAT_LABEL_BASE_PX == 20  # owner 23.11: label must not grow with screen height


def test_alert_levels_have_fixed_semantic_colour_width_and_strongest_wins():
    weak = threat_presentation(_telemetry(prox="MINOR_ON"))
    medium = threat_presentation(_telemetry(prox="MAJOR_ON"))
    strong = threat_presentation(_telemetry(prox="MAJOR_ON", misl="MAJOR_FLASHING"))
    assert weak and medium and strong
    assert (weak.level, threat_level_style(weak)[0].main, threat_level_style(weak)[1]) == ("weak", "#F2C14E", 2)
    assert (medium.level, threat_level_style(medium)[0].main, threat_level_style(medium)[1]) == ("medium", "#EA1F1A", 3)
    assert (strong.level, strong.annunciator, threat_level_style(strong)[1]) == ("strong", "misl", 4)
    assert not medium.flashes and strong.flashes


def test_pc_threat_label_uses_the_tablet_font_and_supersampled_icon():
    font = threat_font_path()
    assert font is not None and font.name == "Quicksand-Variable.ttf"
    image = _threat_label_bitmap("PROXIMITY", 20, "#EA1F1A", "#111820", font_path=font)
    assert image is not None
    assert image.width > image.height * 4
    shield = _threat_label_bitmap("SHIELDS", 20, "#EA1F1A", "#111820", font_path=font, kind="shld")
    assert shield is not None and shield.getpixel((shield.height // 2, shield.height // 2)) == (0xEA, 0x1F, 0x1A)
    assert image.height >= 30
    assert image.getpixel((image.width - 1, image.height - 1)) == (17, 24, 32)

    plaque = overlay_label_bitmap("14 000 · Gold ×3", 22, "#E8E8E8", "#15171A", font_path=font)
    assert plaque is not None
    assert plaque.width > plaque.height * 6
    assert plaque.height >= 20

    russian_font = label_font_path("СБЛИЖЕНИЕ")
    assert russian_font is not None and russian_font.name == "Roboto-Android.ttf"
    russian = _threat_label_bitmap("СБЛИЖЕНИЕ", 20, "#EA1F1A", "#111820")
    assert russian is not None and russian.width > russian.height * 4
    whole = _threat_plaque_bitmap("СБЛИЖЕНИЕ", 20, "#EA1F1A", "#111820", 2)
    assert whole is not None and whole.width >= 320 and whole.height >= 68
    assert whole.mode == "RGBA"
    assert whole.getpixel((whole.width // 2, 0))[0] > 150  # antialiased full-width top edge
    assert whole.getpixel((0, whole.height - 1))[3] == 0  # transparent tapered lower corner


def test_complete_threat_warning_is_one_transparent_rgba_surface():
    presentation = demo_threat_presentation("prox")
    palette, line_width = threat_level_style(presentation)
    image = _threat_frame_bitmap(
        800, 450, presentation, palette, line_width, 1.0, 4.0 / 3.0)

    assert image.mode == "RGBA"
    assert image.size == (800, 450)
    assert image.getpixel((400, 225))[3] == 0  # game remains visible through the centre
    assert image.getpixel((2, 225))[3] > 0     # frame belongs to the same surface
    assert max(image.getpixel((x, 10))[3] for x in range(300, 500)) > 0  # plaque too


def test_single_surface_shield_warning_contains_soft_edge_without_opaque_centre():
    presentation = demo_threat_presentation("shld")
    palette, line_width = threat_level_style(presentation)
    image = _threat_frame_bitmap(
        800, 450, presentation, palette, line_width, 1.0, 4.0 / 3.0)

    assert image.getpixel((400, 225))[3] == 0
    # Sample away from the opaque warning plaque in the top centre.
    edge_alphas = [image.getpixel((100, y))[3] for y in range(0, 60)]
    assert max(edge_alphas) > 0
    assert len({alpha for alpha in edge_alphas if alpha}) > 1


def test_threat_color_choices_default_to_red_and_ship_color_is_explicit():
    assert threat_color_setting(None) == "red"
    assert threat_color_setting("unknown") == "red"
    assert threat_palette("red").main == "#EA1F1A"
    assert threat_palette("yellow_black").stripe == "#111820"
    assert threat_palette("white").main == "#F4F4F4"
    assert threat_palette("turquoise").main == "#27D7D0"
    assert threat_palette("ship", "#123abc").main == "#123ABC"
    assert threat_plaque_foreground("#EA1F1A") == "#F38481"
    gradient = threat_border_gradient("#EA1F1A", 4)
    assert gradient[0] == "#EA1F1A"
    assert gradient[-1] == "#620D0B"
    assert len(gradient) == 4


def test_ultrawide_plaque_and_pattern_scale_only_from_height():
    assert threat_layout_scale(1080) == 1.5
    assert threat_layout_scale(1440) == 2.0
    assert threat_plaque_width_cap(3840, 1080) == 626
    assert threat_plaque_width_cap(5120, 1440) == 835
    assert threat_plaque_width_cap(5120, 1080) == threat_plaque_width_cap(3840, 1080)


def test_major_pulse_blinks_like_the_tablet_three_hz_and_can_be_disabled():
    assert threat_pulse(0.0, True, True) == 1.0
    assert threat_pulse(1 / 6 + 0.01, True, True) == 0.12      # second half of each 1/3 s cycle is dim
    assert threat_pulse(1 / 3, True, True) == 1.0              # exactly three cycles per second
    assert threat_pulse(0.125, True, False) == 1.0
    assert threat_pulse(0.125, False, True) == 1.0


def test_shield_pulse_is_smooth_and_gets_faster_and_louder_by_level():
    assert threat_presentation(_telemetry(shld="MINOR_ON")) is None  # steady normal state on some ships
    assert threat_presentation(_telemetry(shld="MINOR_FLASHING")) is None  # yellow shield never frames the screen
    medium = threat_presentation(_telemetry(shld="MAJOR_ON"))
    strong = threat_presentation(_telemetry(shld="MAJOR_FLASHING"))
    assert medium and strong
    assert threat_pulse(0.0, medium.flashes, True, medium) == 0.30
    assert threat_pulse(0.0, strong.flashes, True, strong) == 0.12
    assert 0.12 < threat_pulse(0.05, strong.flashes, True, strong) < 1.0
    assert threat_pulse(0.05, strong.flashes, False, strong) == 1.0


def test_shields_and_hit_at_the_same_level_are_both_named():
    combined = threat_presentation(_telemetry(shld="MAJOR_ON", hit="MAJOR_ON"))
    assert combined is not None
    assert combined.active == ("shld", "hit")
    assert "SHIELDS" in combined.label and "HIT" in combined.label


def test_each_immediate_threat_has_a_forced_visual_review_state():
    assert demo_threat_presentation("prox").annunciator == "prox"
    assert demo_threat_presentation("misl").pattern == "zebra"
    assert demo_threat_presentation("shld").pattern == "shield_segments"
    assert demo_threat_presentation("hit").pattern == "impact_ticks"


def test_threat_frame_requires_telemetry_alert_and_game_process_focus():
    alert = threat_presentation(_telemetry(misl="MAJOR_ON"))
    assert threat_should_show(True, True, alert, 10, 10)
    assert not threat_should_show(False, True, alert, 10, 10)
    assert not threat_should_show(True, False, alert, 10, 10)
    assert not threat_should_show(True, True, None, 10, 10)
    assert not threat_should_show(True, True, alert, 10, 20)
    # Windowed mode may focus a sibling HWND from the same StarCitizen.exe process.
    assert threat_should_show(True, True, alert, 10, 20, focus_allowed=True)
    assert not threat_should_show(True, True, alert, 10, 10, focus_allowed=False)
    assert not threat_should_show(True, True, alert, None, 10)


def test_threat_frame_has_its_own_click_through_capture_excluded_policy():
    plaque_api = FakeWindows()
    plaque = ThreatPlaquePolicy(plaque_api, 789)
    assert plaque.apply(1.0)
    assert plaque_api.style & WS_EX_LAYERED == WS_EX_LAYERED
    assert plaque_api.style & OVERLAY_EX_STYLE == OVERLAY_EX_STYLE
    assert not any(event[0] == "alpha" for event in plaque_api.events)
    assert not any(event[0] == "color_alpha" for event in plaque_api.events)


def test_shield_gradient_fades_to_real_alpha_not_opaque_black():
    top, bottom, left, right, reach = _shield_gradient_edge_bitmaps(
        320, 180, 4, "#EA1F1A", 1.0, "strong")
    assert top.size == bottom.size == (320, reach)
    assert left.size == right.size == (reach, 180)
    assert top.getchannel("A").getextrema()[1] > 0
    assert top.getpixel((0, 6))[:3] == (234, 31, 26)
    assert top.getpixel((0, reach - 1))[3] == 0


def test_threat_frame_uses_manufacturer_accent_and_game_window_geometry():
    themes = Path(__file__).resolve().parents[1] / "shared" / "themes.json"
    data = json.loads(themes.read_text(encoding="utf-8"))
    gatac = next(row["accent"] for row in data["themes"] if row["id"] == "gatac")
    assert threat_accent(_telemetry(), themes) == gatac
    assert threat_accent({"frames": {}}, themes) == "#A9C7E3"


def test_corner_percentages_follow_a_changed_game_resolution():
    placement = {"anchor": "bottom_right", "x_pct": 0.10, "y_pct": 0.05}
    small = {"left": 100, "top": 50, "width": 1000, "height": 500}
    large = {"left": 300, "top": 100, "width": 2000, "height": 1000}
    assert position_for(small, (200, 100), placement) == (800, 425)
    assert position_for(large, (200, 100), placement) == (1900, 950)
    dragged = {"left": 1900, "top": 950, "width": 200, "height": 100}
    assert placement_for(large, dragged) == placement
    assert tk_geometry((-1200, 55)) == "-1200+55"


def test_switching_overlay_text_cannot_change_fixed_window_coordinates():
    from sc_signature.matcher import load_table

    table = load_table(Path(__file__).resolve().parent.parent / "shared" / "signatures.csv")
    size = fixed_overlay_size(table, DEFAULTS["max_count"], DEFAULTS["overlay"]["font_size"])
    game = {"left": 100, "top": 50, "width": 1920, "height": 1080}
    placement = {"anchor": "top_right", "x_pct": 0.02, "y_pct": 0.04}
    short = overlay_text(_scan("ship"), None, now=100).main
    long = overlay_text(_scan("debris"), None, now=100).main
    assert short != long
    short_coords = position_for(game, size, placement)
    long_coords = position_for(
        game, fixed_overlay_size(table, DEFAULTS["max_count"], DEFAULTS["overlay"]["font_size"]), placement)
    assert short_coords == long_coords
    assert size[1] == max(48, round(DEFAULTS["overlay"]["font_size"] * 2.1))  # one text line plus padding


def test_affinity_fallback_moves_plaque_out_of_read_rectangles():
    game = {"left": 0, "top": 0, "width": 1000, "height": 600}
    position = {"anchor": "top_right", "x_pct": 0.02, "y_pct": 0.04}
    top_right_capture = {"left": 700, "top": 0, "width": 300, "height": 200}
    assert safe_position(game, (200, 80), position, [top_right_capture]) == (20, 24)


def test_configurable_hotkey_is_passive_and_fires_once_per_press():
    down = set()
    hotkey = PassiveHotkey("Ctrl+Shift+O", down.__contains__)
    assert not hotkey.poll()
    down.update((0x11, 0x10, ord("O")))
    assert hotkey.poll()
    assert not hotkey.poll()
    down.clear()
    assert not hotkey.poll()
    down.update((0x11, 0x10, ord("O")))
    assert hotkey.poll()


def _scan(category, timestamp=100.0):
    name = {"ship": "Gold", "ground": "ROC deposit", "debris": "Обломки"}[category]
    return {"value": 4000, "status": "exact", "headline": f"{name} ×1",
            "candidates": [{"name": name, "count": 1, "category": category,
                            "detail": f"4000 × 1 = 4000 · {category}"}],
            "more": 0, "time": timestamp, "answer": f"{name} ×1"}


def test_compact_content_shows_every_recognized_tablet_answer_as_one_line():
    debris = overlay_text(_scan("debris"), None, now=100)
    assert debris.visible and debris.main.endswith(signature_answer(_scan("debris"))) and "Обломки ×1" in debris.main
    assert not overlay_text({"status": "unknown", "candidates": []}, None, now=100).visible
    ship = overlay_text(_scan("ship"), None, now=100)
    ground = overlay_text(_scan("ground"), None, now=100)
    assert ship.visible and ship.main.endswith("Gold ×1")       # «сигнатура · название» (owner 23.11)
    assert ground.visible and ground.main.endswith("ROC deposit ×1")
    ambiguous = _scan("debris")
    ambiguous["candidates"].append(_scan("ground")["candidates"][0])   # the answer names the first one
    assert overlay_text(ambiguous, None, now=100).main.endswith("Обломки ×1")


def test_compact_name_is_held_for_configured_eight_seconds():
    scan = _scan("ship", timestamp=100)
    assert overlay_hold_s("bad") == 8.0
    assert overlay_text(scan, None, now=108, hold_s=8).visible
    assert not overlay_text(scan, None, now=108.001, hold_s=8).visible
    assert overlay_text(scan, None, now=112, hold_s=12).visible
    scan["seen_time"] = 110
    assert overlay_text(scan, None, now=118, hold_s=8).visible


def test_14000_uses_the_same_debris_answer_as_the_tablet_payload():
    from sc_signature.matcher import load_table, match
    from sc_signature.scanner import result_payload

    table = load_table(Path(__file__).resolve().parent.parent / "shared" / "signatures.csv")
    tablet_scan = result_payload(match(14000, table, max_count=15))
    view = overlay_text(tablet_scan, None, now=tablet_scan["time"])
    assert tablet_scan["answer"] == "Salvage panel ×7"
    assert view == OverlayText(main="14 000 · " + tablet_scan["answer"], visible=True)


def test_retired_waiting_plaque_text_is_gone_from_code_and_strings():
    """Testers saw «Жду сигнатуру…» on a 0.4.x PC: only a stale copy can show it, never this build."""
    root = Path(__file__).resolve().parents[1] / "sc_signature"
    strings = (root / "i18n.json").read_text(encoding="utf-8")
    code = "".join(p.read_text(encoding="utf-8") for p in root.glob("*.py"))
    for text in (strings, code):
        assert "Жду сигнатуру" not in text and "Waiting for a signature" not in text
        assert "overlay.waiting" not in text


def test_warning_event_style_is_scoped_to_level():
    rules = {"prox": {"levels": {"minor": {"show": False}, "major": {
        "show": True, "width": 7, "motion": "steady", "shape": "impact", "color": "turquoise"}}}}
    assert threat_presentation(_telemetry(prox="MINOR_ON"), rules) is None
    p = threat_presentation(_telemetry(prox="MAJOR_FLASHING"), rules)
    assert (p.width, p.motion, p.shape, p.color) == (7, "steady", "impact", "turquoise")
    assert threat_presentation(_telemetry(shld="MINOR_ON"), rules) is None
    assert threat_presentation(_telemetry(shld="MAJOR_ON"), rules).annunciator == "shld"


def test_corrupt_shield_flag_cannot_activate_minor_warning():
    assert threat_presentation(_telemetry(shld="MINOR_ON"), {"shld": {"minor": "false"}}) is None


def test_threat_level_is_told_by_a_glyph_not_only_by_colour():
    """The owner is colour-blind: minor and major PROX share shape and motion, so the plaque names the level."""
    minor = threat_presentation(_telemetry(prox="MINOR_ON"))
    major = threat_presentation(_telemetry(prox="MAJOR_ON"))
    assert minor.pattern == major.pattern and minor.motion == major.motion
    assert threat_plaque_text(minor).endswith(" !") and threat_plaque_text(major).endswith(" !!")
    assert threat_plaque_text(minor) != threat_plaque_text(major)


def test_missile_frame_bitmap_is_built_once_not_per_animation_tick(monkeypatch):
    import sc_signature.overlay as ov

    built = []
    monkeypatch.setattr(ov, "_threat_frame_bitmap", lambda *a, **k: built.append(a) or object())

    class Window:
        def state(self):
            return "normal"

    class Api:
        def __init__(self):
            self.alphas = []

        def update_rgba_window(self, hwnd, x, y, image, opacity=1.0):
            self.alphas.append(opacity)

        def set_topmost(self, hwnd):
            pass

    frame = object.__new__(ov.ThreatFrameWindow)
    frame.window, frame.pixels_per_point = Window(), 4.0 / 3.0
    frame.policy = SimpleNamespace(api=Api(), hwnd=1)
    frame._draw_key, frame._frame_bitmap = None, None
    game = {"left": 0, "top": 0, "width": 5120, "height": 1440}
    missile = demo_threat_presentation("misl")
    for tick in range(40):                       # about three seconds of 80 ms ticks
        frame.update(game, missile, "#A9C7E3", True, 100.0 + tick * 0.08)
    assert len(built) == 1
    assert len(set(frame.policy.api.alphas)) > 1  # blinking still happens, through window alpha only
