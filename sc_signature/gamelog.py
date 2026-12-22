"""Session-only Game.log state. Never keep raw lines in events or diagnostic output."""
from __future__ import annotations

import json
import os
import re
import threading
from collections import defaultdict, deque
from pathlib import Path


class Contracts:
    def __init__(self, rows=()):
        self.ids = defaultdict(list)
        self.givers = defaultdict(list)
        self.cache = {}
        for row in rows:
            if row.get("id"):
                self.ids[row["id"]].append(row)
            if row.get("title") and row.get("contractorName"):
                self.givers[row["contractorName"]].append(row)

    @classmethod
    def load(cls, channel):
        from .blueprints import data_channel
        from .config import bundled_dir
        path = bundled_dir() / "shared" / "scmdb" / data_channel(channel) / "contracts.json"
        try:
            return cls(json.loads(path.read_text(encoding="utf-8"))["contracts"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return cls()

    def match(self, definition, giver, title):
        matches = self.ids.get(definition)
        if matches:
            return matches[0] if len(matches) == 1 else None
        if not giver or not title:
            return None
        # One lookup per observed title, even at 20 telemetry updates per second.
        key = (giver, title)
        if key not in self.cache:
            matches = [r for r in self.givers.get(giver, ()) if template_matches(r["title"], title)]
            self.cache[key] = matches[0] if len(matches) == 1 else None
        return self.cache[key]


def template_matches(template, title):
    # Each token must occupy at least one character. Literal punctuation, anchored ends,
    # no regular expression constructed from the input or exponential backtracking.
    parts = re.split(r"\[[^\[\]]+\]", template)
    if len(parts) == 1:
        return template == title
    if not title.startswith(parts[0]) or not title.endswith(parts[-1]):
        return False
    pos = len(parts[0])
    for part in parts[1:-1]:
        pos = title.find(part, pos + 1)
        if pos < 0:
            return False
        pos += len(part)
    return pos < len(title) - len(parts[-1])


def field(line, name):
    m = re.search(r"\b" + name + r":?\s*\[([^\]]{1,256})\]", line, re.I)
    return m[1].strip() if m else ""


def capture(pattern, line):
    m = re.search(pattern, line, re.I)
    return m[1].strip() if m else ""


class Session:
    def __init__(self, contracts=None):
        self.contracts = contracts or Contracts()
        self.missions = {}
        self.objectives = {}
        self.states = {}
        self.zone = {}
        self.quantum = {}
        self.shard = ""
        self.activity = deque(maxlen=20)
        self.orders = {}

    def parse(self, line):
        tag = re.match(r"<[^T>]+T(\d\d:\d\d:\d\d)[^>]*>\s*\[\w+\]\s*<([^>]+)>", line)
        if not tag:
            return
        time, event = tag.groups()
        if event == "SHUDEvent_OnNotification":
            text = capture(r'Added notification "(.*?)"\s*\[', line).rstrip(": ")
            self.notification(time, text, field(line, "MissionId"), field(line, "ObjectiveId"))
        elif event.endswith("::CreateMarker") and "MissionPhaseMarker" in event:
            mid = field(line, "missionId")
            if mid:
                row = self.missions.setdefault(mid, {})
                for key in ("contractDefinitionId", "contract", "generator name"):
                    if value := field(line, key):
                        row[key] = value
                if oid := field(line, "objectiveId"):
                    self.objectives[oid] = mid
        elif event == "ObjectiveUpserted":
            mid = capture(r"mission_id\s+([\w-]+)", line)
            oid = capture(r"objective_id\s+([\w-]+)", line)
            state = capture(r"state MISSION_OBJECTIVE_STATE_(\w+)", line)
            if mid and oid and state:
                self.objectives[oid] = mid
                self.states[oid] = state
        elif event.endswith("::UpdateActiveObjective"):
            oid = capture(r"\bid=([\w-]+)", line)
            mid = self.objectives.get(oid)
            text = capture(r"\[Text=([^\]]+)\]", line)
            if mid and text and "UNINITIALIZED" not in text and "hiddenInUI=1" not in line:
                row = self.missions.setdefault(mid, {})
                if row.get("oid") != oid or not row.get("objective") or "~mission(" not in text:
                    row.update(oid=oid, objective=text)
        elif event in ("MissionEnded", "EndMission"):
            mid = field(line, "MissionId") or capture(r"mission_id\s+([\w-]+)", line)
            result = field(line, "CompletionType") or capture(r"mission_state MISSION_STATE_(\w+)", line)
            if mid and result:
                status = {"complete": "done", "completed": "done", "success": "done",
                          "abandoned": "abandoned", "abandon": "abandoned", "cancelled": "abandoned",
                          "failed": "failed", "fail": "failed", "failure": "failed"}.get(result.lower())
                if status:
                    self.missions.setdefault(mid, {}).update(status=status, result=result)
        elif event in ("Join PU", "Update Shard Id"):
            shard = field(line, "shard") or capture(r"New Shard Id:\s*([\w-]+)", line)
            if shard:
                self.shard = shard
        elif "Quantum" in event or "[QuantumTravel]" in line:
            target = capture(r"(?:selected point|fuel calculation to destination) (.+?)(?: as their destination| \[|$)", line)
            if not target:
                target = field(line, "targetName") or field(line, "destinationName")
            if target and ("Selected Quantum Target" in event or "Requested Fuel" in event):
                if target != self.quantum.get("target") or self.quantum.get("phase") in ("arrived", "cancelled"):
                    self.quantum = {"target": target[:120]}
                if "Requested Fuel" in event:
                    self.quantum["fuel_requested"] = True
            for token, phase in (("arrived", "arrived"), ("cancel", "cancelled"),
                                 ("spooling", "spooling"), ("calibrat", "calibrating")):
                if token in event.lower():
                    self.quantum["phase"] = phase
                    break
        elif event.startswith("CEntityComponentShopUIProvider::"):
            key = (field(line, "shopId"), field(line, "kioskId"))
            if "Request" in event and field(line, "client_price"):
                self.orders[key] = [field(line, "itemName"), field(line, "quantity"),
                                    field(line, "client_price").removesuffix(".000000") + " aUEC"]
            elif "Response" in event and field(line, "result"):
                self.add(time, "shop", field(line, "shopName"), *self.orders.pop(key, []), field(line, "result"))
        elif "RmTokenResponse" in event and re.search("Claim|Deliver|Insurance", event):
            if result := capture(r"result:\s*(\w+)", line):
                self.add(time, "delivery" if "Deliver" in event else "insurance", result)
        elif "ItemRecovery" in event:
            self.add(time, "recovery", capture(r"Class\(([\w-]+)\)", line))
        elif re.search("MedBed|MedicalBed|Medical Bed", event, re.I):
            self.add(time, "medical", field(line, "result"))
        # Actor death / kills: not verified on 5.0. No player names in the event.
        elif event in ("Actor Death", "Actor Kill", "Actor Killed"):
            self.add(time, "death" if event == "Actor Death" else "kill")

    def add(self, time, kind, *parts):
        self.activity.appendleft({"time": time, "kind": kind, "detail": " · ".join(filter(None, parts))})

    def notification(self, time, text, mid, oid):
        if mid and (text.startswith(("Contract Accepted:", "New Objective:")) or " Rep]" in text):
            row = self.missions.setdefault(mid, {})
            if rep := capture(r"\[([+-]?\d+) Rep\]", text):
                row["reputation"] = rep
            if text.startswith("Contract Accepted:"):
                title = re.sub(r"<[^>]*>|\[[+-]?\d+ Rep\]", "", text.partition(":")[2]).strip()
                if title:
                    row.update(accepted=True, title=title)
            elif text.startswith("New Objective:"):
                row.update(oid=oid, objective=text.partition(":")[2].strip())
                if oid:
                    self.objectives[oid] = mid
        elif text.startswith("Hangar Request Completed"):
            self.add(time, "hangar")
        elif "Medical Bed" in text:
            self.add(time, "medical")
        elif "Insurance Claim" in text:
            self.add(time, "insurance", text.partition(":")[2].strip())
        elif jurisdiction := capture(r"^Entered (.+) Jurisdiction$", text):
            self.zone["jurisdiction"] = {"display_name": jurisdiction}
        else:
            for name, key in (("Armistice Zone", "armistice_zone"), ("Monitored Space", "monitored"),
                              ("Private Property", "private_property")):
                if re.match(r"^(Entering|Entered|Leaving|Left) " + name, text):
                    self.zone[key] = text.startswith("Enter")
                    if key == "armistice_zone":
                        self.zone["log_armistice"] = True

    def enrich(self, frames):
        # Replace just the affected nodes. TelemetryState caches and shares its frame dicts.
        actor = frames.get("actor", {})
        state = actor.get("state", {})
        tracked = state.get("tracked_contract", {})
        details = tracked.get("details", {})
        if not any(details.get(key) for key in ("contract_id", "title", "giver_name", "current_objective")):
            details = {}
        current = details.get("contract_id") or "tracked"
        missions = []
        ids = ([current] if details else []) + [mid for mid, row in self.missions.items()
                                                if row.get("accepted") and mid != current]
        for mid in ids:
            row = self.missions.get(mid, {})
            active = mid == current and bool(details)
            d = {"contract_id": mid, "title": row.get("title", ""), "giver_name": row.get("giver", ""),
                 "current_objective": {"text": row.get("objective", "")}}
            if active:
                d.update(details)
                if not d.get("current_objective", {}).get("text") and row.get("objective"):
                    d["current_objective"] = {"text": row["objective"]}
                if row.get("accepted") and d.get("giver_name"):
                    row["giver"] = d["giver_name"]
            status = row.get("status", "tracked" if active else "active")
            if status != "tracked":
                d.pop("ends_at_unix_ms", None)
            match = self.contracts.match(row.get("contractDefinitionId"), d.get("giver_name"), d.get("title"))
            if match:
                d["giver_name"] = d.get("giver_name") or match.get("contractorName")
                reward = match.get("rewardUEC")
                if isinstance(reward, (float, int)):
                    d["reward"] = str(reward)
                d["systems"] = [s for s in match.get("systems") or [] if isinstance(s, str)]
                if isinstance(match.get("missionType"), str):
                    d["mission_type"] = match["missionType"]
                d["blueprints"] = match.get("blueprints", [])
            d.update(status=status, reputation=row.get("reputation"), result=row.get("result"),
                     revision=tracked.get("revision") if active else None,
                     objective_state=self.states.get(row.get("oid")))
            missions.append(d)
        if self.zone or missions:
            state = {**state, "missions": missions}
            if self.zone:
                state["location"] = {**state.get("location", {}), **self.zone}
            frames["actor"] = {**actor, "state": state}
        if self.shard:
            frames["game"] = {**frames.get("game", {}), "log_shard": self.shard}
        if self.quantum:
            frames["log_quantum"] = dict(self.quantum)
        if self.activity:
            frames["activity"] = list(self.activity)


class GameLog:
    """Short-lived read handles let Windows replace the log. Never scan other files."""
    def __init__(self, directory: Path | None, contracts=None):
        self.path = directory / "Game.log" if directory else None
        self.lock = threading.Lock()
        self.session = Session(contracts)
        self.identity = None
        self.offset = 0
        self.partial = b""
        self.checkpoint = b""
        self.modified = None
        self.poll(initial=True)

    def enrich(self, frames):
        with self.lock:
            self.session.enrich(frames)

    def poll(self, initial=False):
        if not self.path:
            return
        try:
            with self.lock, self.path.open("rb") as stream:
                stat = os.fstat(stream.fileno())
                identity = (stat.st_dev, stat.st_ino)
                if identity == self.identity and self.offset == stat.st_size and self.modified == stat.st_mtime_ns:
                    return
                self.modified = stat.st_mtime_ns
                if initial:
                    self.offset = stat.st_size
                stream.seek(self.offset - len(self.checkpoint))
                if not initial and (identity != self.identity or stat.st_size < self.offset or
                                    stream.read(len(self.checkpoint)) != self.checkpoint):
                    self.session.contracts.cache.clear()
                    self.session = Session(self.session.contracts)
                    self.partial = self.checkpoint = b""
                    self.offset = 0
                self.identity = identity
                stream.seek(self.offset)
                chunk = stream.read(512 * 1024)
                if not initial and not chunk:
                    return
                self.offset = stream.tell()
                stream.seek(max(0, self.offset - 64))
                self.checkpoint = stream.read(min(64, self.offset))
                lines = (self.partial + chunk).split(b"\n")
                self.partial = lines.pop()[:16384]
                for line in lines:
                    if len(line) <= 16384:
                        self.session.parse(line.decode("utf-8", "replace").strip())
        except OSError:
            pass  # missing, locked during startup, or being replaced
