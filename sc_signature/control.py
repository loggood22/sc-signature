"""iPad controls: one tap on the iPad = one game action or one bound key press.

Rules (the owner's, and checked by tests):
* only actions from WHITELIST; nothing else can be sent;
* one command = one action RPC or one key press (down, ~65 ms, up), never a sequence, repeat,
  timer, loop, or anything decided from game state, telemetry or the screen;
* refused unless "Allow control from the tablet" is switched on on the PC (tray menu, or Settings -> Controls)
  (off by default), the sender is a paired device (lanserver.py), and
  Star Citizen is the foreground window;
* at most one command per 150 ms; extra ones are dropped, never queued;
* every command and refusal goes into the PC's command log.

Key bindings are READ from the player's actionmaps.xml (only overrides are
stored there); everything else falls back to the game's defaults
(defaultProfile.xml of 4.10.2, as published in the open-source sc-mapper
project) and is labelled "default".
"""
from __future__ import annotations

import os
import threading
import time
import xml.etree.ElementTree as ET
from collections import deque
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Deque, Dict, List, Optional, Tuple

MIN_INTERVAL_S = 0.15


@dataclass(frozen=True)
class Action:
    name: str          # game action id, e.g. v_toggle_landing_system
    group: str
    label: str
    default: str       # default keyboard/mouse input from defaultProfile.xml 4.10.2 ("" = unbound)
    hint: str = ""     # telemetry hint key shown on the iPad (display only)


# LIVE additions have no keyboard fallback. Only the four duration controls
# may pass a measured hold, and only when advertised by the running game.
LIVE_ADDITIONS = (
    Action("mobiglas", "Player", "mobiGlas", ""),
    Action("toggleEquipHelmet", "Player", "Helmet", ""),
    Action("toggle_flashlight", "Player", "Flashlight", ""),
    Action("v_starmap", "Player", "Star map", ""),
    Action("visor_wipe", "Player", "Wipe visor", ""),
    Action("pc_pit_inventory", "Player", "Inventory", ""),
    Action("emote_angry", "Emotes", "Angry", ""),
    Action("emote_atease", "Emotes", "At ease", ""),
    Action("emote_attention", "Emotes", "Attention", ""),
    Action("emote_blah", "Emotes", "Blah blah", ""),
    Action("emote_bored", "Emotes", "Bored", ""),
    Action("emote_bow", "Emotes", "Bow", ""),
    Action("emote_burp", "Emotes", "Burp", ""),
    Action("emote_chicken", "Emotes", "Chicken", ""),
    Action("emote_cry", "Emotes", "Cry", ""),
    Action("emote_failure", "Emotes", "Failure", ""),
    Action("emote_flex", "Emotes", "Flex", ""),
    Action("emote_flirt", "Emotes", "Flirt", ""),
    Action("emote_gasp", "Emotes", "Gasp", ""),
    Action("emote_gloat", "Emotes", "Gloat", ""),
    Action("emote_greet", "Emotes", "Greet", ""),
    Action("emote_launch", "Emotes", "Launch", ""),
    Action("emote_rude", "Emotes", "Rude", ""),
    Action("emote_sleep", "Emotes", "Sleep", ""),
    Action("emote_smell", "Emotes", "Smell", ""),
    Action("emote_taunt", "Emotes", "Taunt", ""),
    Action("emote_threaten", "Emotes", "Threaten", ""),
    Action("emote_whistle", "Emotes", "Whistle", ""),
    Action("foip_cyclechannel", "Head tracking & VR", "FOIP channel", ""),
    Action("foip_viewownplayer", "Head tracking & VR", "View self", ""),
    Action("headtrack_enabled", "Head tracking & VR", "Head tracking", ""),
    Action("headtrack_recenter_device", "Head tracking & VR", "Centre tracking", ""),
    Action("hmd_recenter", "Head tracking & VR", "Centre VR", ""),
    Action("hmd_theater_mode_toggle", "Head tracking & VR", "Theatre mode", ""),
    Action("hmd_toggle", "Head tracking & VR", "VR headset", ""),
    Action("v_enter_remote_turret_1", "Seat", "Remote turret 1", ""),
    Action("v_enter_remote_turret_2", "Seat", "Remote turret 2", ""),
    Action("v_enter_remote_turret_3", "Seat", "Remote turret 3", ""),
    Action("v_light_amplification_toggle", "Lights", "Night vision", ""),
    Action("v_lock_all_ports", "Systems", "Lock ports", ""),
    Action("v_unlock_all_ports", "Systems", "Unlock ports", ""),
    Action("v_toggle_docking_request", "Docking", "Docking request", ""),
    Action("v_mining_use_consumable1", "Mining", "Consumable 1", ""),
    Action("v_mining_use_consumable2", "Mining", "Consumable 2", ""),
    Action("v_mining_use_consumable3", "Mining", "Consumable 3", ""),
    Action("v_mining_use_permanent_modifier", "Mining", "Permanent module", ""),
    Action("v_toggle_mining_laser_type", "Mining", "Laser type", ""),
    Action("v_atc_loading_area_request", "Docking", "Loading area", ""),
    Action("v_atc_request", "Docking", "Call ATC", ""),
    Action("v_flight_advanced_hud_toggle", "Flight", "Advanced HUD", ""),
    Action("v_ifcs_command_toggle", "Flight", "Command behaviour", ""),
    Action("v_ifcs_core_toggle", "Flight", "IFCS core", ""),
    Action("v_ifcs_gravity_compensation_toggle", "Flight", "Gravity compensation", ""),
    Action("v_ifcs_proximity_assist_toggle", "Flight", "Proximity assist", ""),
    Action("v_ifcs_reset_gmeter_max", "Flight", "Reset peak G", ""),
    Action("v_ifcs_speed_limiter_down", "Flight", "Limiter −", ""),
    Action("v_ifcs_speed_limiter_up", "Flight", "Limiter +", ""),
    Action("v_ifcs_stability_toggle", "Flight", "Stability", ""),
    Action("v_ifcs_throttle_set_normal", "Flight", "Normal throttle", ""),
    Action("v_ifcs_throttle_set_sticky", "Flight", "Sticky throttle", ""),
    Action("v_ifcs_toggle_gforce_safety", "Flight", "G-safe", ""),
    Action("v_ifcs_wind_compensation_toggle", "Flight", "Wind compensation", ""),
    Action("v_transform_deploy", "Flight", "Deploy", ""),
    Action("v_transform_retract", "Flight", "Retract", ""),
    Action("tractor_beam_vehicle_decrease_distance", "Salvage", "Tractor closer", ""),
    Action("tractor_beam_vehicle_increase_distance", "Salvage", "Tractor farther", ""),
    Action("v_salvage_cycle_modifiers_focused", "Salvage", "Focused module", ""),
    Action("v_salvage_cycle_modifiers_left", "Salvage", "Left module", ""),
    Action("v_salvage_cycle_modifiers_right", "Salvage", "Right module", ""),
    Action("v_salvage_cycle_modifiers_structural", "Salvage", "Structural module", ""),
    Action("v_salvage_decrease_beam_spacing", "Salvage", "Spacing −", ""),
    Action("v_salvage_focus_all_heads", "Salvage", "All heads", ""),
    Action("v_salvage_focus_disintegrate", "Salvage", "Disintegrate", ""),
    Action("v_salvage_focus_fracture", "Salvage", "Fracture", ""),
    Action("v_salvage_focus_left", "Salvage", "Focus left", ""),
    Action("v_salvage_focus_right", "Salvage", "Focus right", ""),
    Action("v_salvage_increase_beam_spacing", "Salvage", "Spacing +", ""),
    Action("v_salvage_reset_gimbal", "Salvage", "Reset gimbal", ""),
    Action("v_salvage_toggle_beam_spacing_axis", "Salvage", "Spacing axis", ""),
    Action("v_salvage_toggle_gimbal_mode", "Salvage", "Gimbal mode", ""),
    Action("v_dec_scan_focus_level", "Scanner", "Focus −", ""),
    Action("v_inc_scan_focus_level", "Scanner", "Focus +", ""),
    Action("v_scanning_trigger_scan", "Scanner", "Scan target", ""),
    Action("v_target_hail", "Combat", "Hail target", ""),
    Action("v_weapon_pip_combination_type_toggle", "Combat", "Single pips", ""),
    Action("v_weapon_pip_fade_toggle", "Combat", "Fading pips", ""),
    Action("v_weapon_pip_prec_line_toggle", "Combat", "Precision lines", ""),
    Action("v_weapon_pip_toggle_lead_lag", "Combat", "Lag pips", ""),
    Action("v_weapon_staggered_fire_toggle", "Combat", "Staggered fire", ""),
    Action("v_weapon_ui_scale_toggle", "Combat", "Magnified UI", ""),
)
ADDED_NAMES = frozenset(a.name for a in LIVE_ADDITIONS)
DURATION_ACTIONS = frozenset({"v_ifcs_speed_limiter_down", "v_ifcs_speed_limiter_up",
                              "foip_viewownplayer", "v_scanning_trigger_scan"})
TURRETS = frozenset(a.name for a in LIVE_ADDITIONS if a.group == "Seat")


def valid_hold(action, duration, actions):
    return type(duration) is int and (duration == 0 or (
        0 < duration <= 0xffffffff and action in DURATION_ACTIONS and actions.get(action) is True))


TRANSFORMS = frozenset({"v_transform_deploy", "v_transform_retract"})


def remember_transform(cfg, action: str, status: str, ship: str) -> None:
    if action not in TRANSFORMS or status != "OK" or not ship:
        return
    known = cfg["control"].setdefault("transform_classes", [])
    if ship not in known:
        known.append(ship)
        cfg.save()


WHITELIST: Tuple[Action, ...] = (
    Action("v_toggle_landing_system", "Flight", "Landing gear", "n", "gear"),
    Action("v_vtol_toggle", "Flight", "VTOL", "k", "vtol"),
    Action("v_lights", "Flight", "Lights", "l", "lights"),
    Action("v_ifcs_toggle_esp", "Flight", "ESP", "", "esp"),
    Action("v_ifcs_speed_limiter_toggle", "Flight", "Speed limiter", "", "limiter"),
    Action("v_ifcs_vector_decoupling_toggle", "Flight", "Coupled / decoupled", "c", "coupled"),
    Action("v_set_quantum_mode", "Flight", "Quantum mode", ""),
    Action("v_set_flight_mode", "Flight", "Flight", ""),
    Action("v_set_guns_mode", "Flight", "Guns", ""),
    Action("v_set_mining_mode", "Flight", "Mining", ""),
    Action("v_set_salvage_mode", "Flight", "Salvage", ""),
    Action("v_set_refuel_mode", "Flight", "Refuel", ""),
    Action("v_master_mode_set_nav", "Flight", "NAV", ""),
    Action("v_master_mode_set_scm", "Flight", "SCM", ""),
    # Owner 19.12: "Действие не такое ответственное... Просто прыжок)). Добавляй". LIVE 5.0 offers it as a plain
    # (non-holdable) game action; through the game it is one tap. The key path stays closed: on the keyboard
    # quantum travel is a long press of B, and a long press is not "one tap = one key press" (GAME_ONLY below).
    Action("v_toggle_qdrive_engagement", "Flight", "Quantum jump", "", "quantum"),
    Action("v_flightready", "Flight", "Flight ready", "ralt+r"),
    Action("v_power_toggle", "Systems", "Power", "u", "power"),
    Action("v_power_toggle_shields", "Systems", "Shields", "o", "shields"),
    Action("v_power_toggle_thrusters", "Systems", "Engines", "i", "engines"),
    Action("v_power_toggle_weapons", "Systems", "Weapons power", "p", "weapons_power"),
    Action("v_toggle_all_doors", "Systems", "Doors", "", "doors"),
    Action("v_open_all_doors", "Systems", "Open doors", "", "doors"),
    Action("v_close_all_doors", "Systems", "Close doors", "", "doors"),
    Action("v_toggle_all_doorlocks", "Systems", "Lock / unlock", "", "locks"),
    Action("v_lock_all_doors", "Systems", "Lock doors", "", "locks"),
    Action("v_unlock_all_doors", "Systems", "Unlock doors", "", "locks"),
    # Current resource-network PIPs (defaultProfile.xml 4.10.x). Increase/decrease are tap actions; the separate
    # max/min actions are hold actions and therefore deliberately stay out of this one-tap whitelist.
    Action("v_engineering_assignment_weapons_increase", "Power", "Weapons +", "f5"),
    Action("v_engineering_assignment_weapons_decrease", "Power", "Weapons −", "f5+lalt"),
    Action("v_engineering_assignment_engine_increase", "Power", "Engines +", "f6"),
    Action("v_engineering_assignment_engine_decrease", "Power", "Engines −", "f6+lalt"),
    Action("v_engineering_assignment_shields_increase", "Power", "Shields +", "f7"),
    Action("v_engineering_assignment_shields_decrease", "Power", "Shields −", "f7+lalt"),
    Action("v_engineering_assignment_reset", "Power", "Balance power", "f8"),
    Action("v_weapon_countermeasure_decoy_launch", "Combat", "Decoy", "h", "decoy"),
    Action("v_weapon_countermeasure_noise_launch", "Combat", "Noise", "j", "noise"),
    Action("v_weapon_gimbals_state_toggle", "Combat", "Gimbal lock", "g", "gimbal"),
    Action("v_weapon_preset_next", "Combat", "Next weapon group", "mwheel_down"),
    Action("v_weapon_preset_prev", "Combat", "Previous weapon group", "mwheel_up"),
    Action("v_set_scan_mode", "Scanner", "Scan mode", "v"),
    Action("v_invoke_ping", "Scanner", "Ping", "tab"),
    # LIVE exposes emotes directly. Older builds need a binding in actionmaps.xml.
    Action("emote_wave", "Emotes", "Wave", ""),
    Action("emote_salute", "Emotes", "Salute", ""),
    Action("emote_agree", "Emotes", "Agree", ""),
    Action("emote_disagree", "Emotes", "Disagree", ""),
    Action("emote_point", "Emotes", "Point", ""),
    Action("emote_come", "Emotes", "Come here", ""),
    Action("emote_cheer", "Emotes", "Cheer", ""),
    Action("emote_clap", "Emotes", "Clap", ""),
    Action("emote_laugh", "Emotes", "Laugh", ""),
    Action("emote_dance", "Emotes", "Dance", ""),
    Action("emote_sit", "Emotes", "Sit", ""),
    Action("emote_wait", "Emotes", "Wait", ""),
) + LIVE_ADDITIONS
BY_NAME: Dict[str, Action] = {a.name: a for a in WHITELIST}
# App buttons that press the key of a game action (the binding is read from that action).
LEGACY_BINDING = {"v_set_scan_mode": "v_toggle_scan_mode", "v_set_quantum_mode": "v_toggle_quantum_mode"}
# These taps have no equivalent RPC in LIVE. Even a different server advertising
# a similarly named action cannot promote one of these to a direct command.
KEY_ONLY = frozenset(a.name for a in WHITELIST if a.name.startswith(
    ("v_engineering_assignment_", "v_weapon_countermeasure_", "v_weapon_preset_")))
LIVE_TAPS = BY_NAME.keys() - KEY_ONLY
# Only through the game's own action (5.0 TriggerGameAction), never as a key press.
GAME_ONLY = ADDED_NAMES | {"v_toggle_qdrive_engagement"}
GROUPS = ("Flight", "Power", "Systems", "Combat", "Scanner", "Emotes", "Player", "Head tracking & VR",
          "Seat", "Lights", "Docking", "Mining", "Salvage")

MODIFIERS = ("lalt", "ralt", "lctrl", "rctrl", "lshift", "rshift")


MOUSE_INPUTS = ("mouse1", "mouse2", "mouse3", "mouse4", "mouse5", "mwheel_up", "mwheel_down")


@dataclass(frozen=True)
class Binding:
    keys: Tuple[str, ...]   # modifiers first, main key last; () = unbound
    source: str             # "yours" (actionmaps.xml) | "default" (game default) | "mouse" (see below)
    # source "mouse": the player rebound this action on the MOUSE device (mo1_...). That binding is not
    # pressed, and neither is the stale keyboard default it replaced: the command is refused.
    mouse: Tuple[str, ...] = ()

    @property
    def bound(self) -> bool:
        return bool(self.keys)

    @property
    def text(self) -> str:
        if self.source == "mouse":
            return "on the mouse in your profile (" + (" + ".join(_pretty(k) for k in self.mouse) or "none") + ")"
        return " + ".join(_pretty(k) for k in self.keys) if self.keys else "no key bound"


def _pretty(k: str) -> str:
    names = {"lalt": "LAlt", "ralt": "RAlt", "lctrl": "LCtrl", "rctrl": "RCtrl", "lshift": "LShift",
             "rshift": "RShift", "mouse1": "LMB", "mouse2": "RMB", "mouse3": "MMB",
             "mouse4": "Mouse 4", "mouse5": "Mouse 5", "mwheel_up": "Wheel up", "mwheel_down": "Wheel down",
             "tab": "Tab", "insert": "Insert", "delete": "Delete", "space": "Space", "enter": "Enter"}
    return names.get(k, k.upper())


def parse_input(text: str) -> Tuple[str, ...]:
    """'kb1_rctrl+n' / 'rctrl+n' / 'f6+lalt' -> ('rctrl', 'n'); 'kb1_ ' / '' -> ()."""
    t = (text or "").strip()
    if t.startswith("kb1_"):
        t = t[4:]
    t = t.strip()
    if not t:
        return ()
    parts = [p.strip().lower() for p in t.split("+") if p.strip()]
    mods = [p for p in parts if p in MODIFIERS]
    keys = [p for p in parts if p not in MODIFIERS]
    return tuple(mods + keys)


def read_rebinds(path: Optional[Path]) -> Dict[str, Dict[str, Tuple[str, ...]]]:
    """Rebinds from actionmaps.xml (read only): {action: {"kb": keys, "mo": keys}}. {} if missing or unreadable."""
    out: Dict[str, Dict[str, Tuple[str, ...]]] = {}
    if not path or not Path(path).exists():
        return out
    try:
        root = ET.parse(str(path)).getroot()
    except (ET.ParseError, OSError):
        return out
    for action in root.iter("action"):
        name = action.get("name", "")
        for rb in action.findall("rebind"):
            inp = rb.get("input", "")
            if inp.startswith("kb1_"):
                out.setdefault(name, {})["kb"] = parse_input(inp)
            elif inp.startswith("mo1_"):
                out.setdefault(name, {})["mo"] = parse_input(inp[4:])
    return out


def read_overrides(path: Optional[Path]) -> Dict[str, Tuple[str, ...]]:
    """Keyboard rebinds only (kb1_), as the mode-key watcher needs them. {} if missing or unreadable."""
    return {name: dev["kb"] for name, dev in read_rebinds(path).items() if "kb" in dev}


def bindings(path: Optional[Path]) -> Dict[str, Binding]:
    rebinds = read_rebinds(path)
    res = {}
    for a in WHITELIST:
        devices = rebinds.get(a.name, rebinds.get(LEGACY_BINDING.get(a.name, ""), {}))
        default = parse_input(a.default)
        if "kb" in devices:
            res[a.name] = Binding(devices["kb"], "yours")
        elif "mo" in devices and (not default or default[-1] in MOUSE_INPUTS):
            # The game default lived on the mouse and the player moved it there: the saved copy of the default
            # may now mean another action. Refuse rather than press a key the player no longer uses.
            res[a.name] = Binding((), "mouse", devices["mo"])
        else:
            res[a.name] = Binding(default, "default")
    return res


def find_actionmaps(configured: Optional[str] = None) -> Optional[Path]:
    """The configured file, else the usual install places (only looked at, never written)."""
    cands: List[Path] = []
    if configured:
        cands.append(Path(configured))
    tail = Path("user") / "client" / "0" / "Profiles" / "default" / "actionmaps.xml"
    try:   # the channels the setup step found (setup_state.json): LIVE first
        from .gamesetup import SetupState, state_path
        dirs = sorted({Path(p).parent for p in SetupState(state_path()).files}, key=lambda d: d.name != "LIVE")
        cands += [d / tail for d in dirs]
    except Exception:
        pass
    for drive in ("C:", "D:", "E:", "F:", "G:"):
        for root in (r"\Program Files\Roberts Space Industries\StarCitizen\LIVE", r"\Roberts Space Industries\StarCitizen\LIVE",
                     r"\SC\StarCitizen\LIVE", r"\StarCitizen\LIVE", r"\Games\StarCitizen\LIVE",
                     r"\Games\Roberts Space Industries\StarCitizen\LIVE"):
            cands.append(Path(drive + root) / tail)
    for c in cands:
        try:
            if c.exists():
                return c
        except OSError:
            continue
    return None


def actionmaps_label(path: Optional[Path]) -> Optional[str]:
    """'LIVE · actionmaps.xml' for the devices; None = game defaults."""
    if not path:
        return None
    parts = Path(path).parts
    chan = next((p for p in reversed(parts) if p.upper() in ("LIVE", "PTU", "EPTU", "TECH-PREVIEW", "HOTFIX")), None)
    return f"{chan} · {Path(path).name}" if chan else Path(path).name


class Controller:
    """Turns one allowed command into one key press, or refuses with a reason."""

    def __init__(self, cfg, sender, foreground: Callable[[], bool],
                 clock: Callable[[], float] = time.monotonic, on_log: Callable[[Dict], None] = lambda e: None) -> None:
        self.cfg = cfg
        self.sender = sender
        self.foreground = foreground
        self.clock = clock
        self.on_log = on_log
        self.log: Deque[Dict] = deque(maxlen=100)
        self._lock = threading.Lock()
        self._last = -1e9
        self.path: Optional[Path] = None
        self._mtime: Optional[float] = None
        self.table: Dict[str, Binding] = {}
        # Populated only after 5.0 ListTriggerableActions succeeds.  An empty
        # map means unknown/unavailable and preserves the 4.10 key path.
        self.game_actions: Dict[str, bool] = {}
        self.trigger_game_action: Optional[Callable[[str, int], Tuple[bool, str]]] = None
        # extra check per action from the screen state (set by the hub): None = fine, else the refusal
        self.operator = lambda: None
        self.guard: Callable[[str], Optional[str]] = lambda action: None
        self.reload()

    @property
    def allowed(self) -> bool:
        return bool(self.cfg["control"]["allow"])

    def reload(self, force: bool = False) -> bool:
        """Re-read actionmaps.xml when it changed. Returns True if the table changed."""
        path = find_actionmaps(self.cfg["control"].get("actionmaps"))
        try:
            mtime = os.path.getmtime(path) if path else None
        except OSError:
            mtime = None
        if not force and path == self.path and mtime == self._mtime and self.table:
            return False
        self.path, self._mtime = path, mtime
        self.table = bindings(path)
        return True

    def catalogue(self) -> Dict:
        groups = []
        in_turret = self.operator() == "TURRET"
        for g in GROUPS:
            buttons = []
            if g == "Seat" and not in_turret:
                groups.append({"name": g, "buttons": []})
                continue
            for a in WHITELIST:
                if a.group != g:
                    continue
                b = self.table[a.name]
                direct = a.name in LIVE_TAPS and a.name in self.game_actions
                if a.name in GAME_ONLY and not direct:
                    continue
                buttons.append({"action": a.name, "label": a.label,
                                "binding": "Game action" if direct else b.text, "bound": b.bound or direct,
                                "source": "game" if direct else b.source, "hint": a.hint,
                                "holdable": a.name in DURATION_ACTIONS and self.game_actions.get(a.name) is True})
            groups.append({"name": g, "buttons": buttons})
        # only "which channel's file", never the full path (it may contain the Windows user name)
        return {"type": "controls", "allowed": self.allowed, "groups": groups,
                "actionmaps": actionmaps_label(self.path)}

    def _record(self, action: str, ok: bool, reason: str, source: str = "") -> Tuple[bool, str]:
        a = BY_NAME.get(action)
        entry = {"time": time.time(), "action": action, "label": a.label if a else action[:40], "ok": ok,
                 "reason": reason, "source": source}
        self.log.appendleft(entry)
        self.on_log(entry)
        try:
            from . import cmdlog
            extra = {}
            if reason == "Star Citizen is not the active window":
                from .sendinput import foreground_owner
                extra["foreground"] = foreground_owner()
            cmdlog.write("command", action=action, ok=ok, reason=reason, device=source,
                         direct=action in LIVE_TAPS and action in self.game_actions,
                         game_actions=len(self.game_actions), allowed=self.allowed, **extra)
        except Exception:
            pass
        return ok, reason

    def handle(self, action: str, source: Optional[str] = None, hold_ms: int = 0) -> Tuple[bool, str]:
        """Exactly one game action or key press, or a refusal. Never queues, never repeats. `source`: the device's name (log only)."""
        src = source or ""
        if not self.allowed:
            return self._record(action, False, "control from iPad is off on the PC", src)
        if action not in BY_NAME:
            return self._record(action, False, "not an allowed action", src)
        if not valid_hold(action, hold_ms, self.game_actions):
            return self._record(action, False, "HOLD_NOT_ALLOWED", src)
        if action in TURRETS and self.operator() != "TURRET":
            return self._record(action, False, "MAP_INACTIVE", src)
        b = self.table.get(action)
        direct = action in LIVE_TAPS and action in self.game_actions
        if direct and self.trigger_game_action is None:
            return self._record(action, False, "FAILED", src)
        if action in GAME_ONLY and not direct:
            return self._record(action, False, "only through the game's action (Star Citizen 5.0 telemetry)", src)
        if not direct:
            if b is not None and b.source == "mouse":
                return self._record(action, False, "bound to the mouse in your profile: not pressed", src)
            if b is None or not b.bound:
                return self._record(action, False, "no key bound", src)
            if not self.sender.supports(b.keys):
                return self._record(action, False, f"binding not supported ({b.text})", src)
        why = self.guard(action)
        if why:
            return self._record(action, False, why, src)
        if not self._lock.acquire(blocking=False):
            return self._record(action, False, "busy: previous press still running (dropped)", src)
        try:
            now = self.clock()
            if now - self._last < MIN_INTERVAL_S:
                return self._record(action, False, "too fast: dropped (one command per 150 ms)", src)
            if not self.foreground():
                return self._record(action, False, "Star Citizen is not the active window", src)
            self._last = now
            if direct:
                ok, status = self.trigger_game_action(action, hold_ms)
                return self._record(action, ok, status, src)
            self.sender.press(b.keys)
            return self._record(action, True, f"pressed {b.text}", src)
        finally:
            self._lock.release()
