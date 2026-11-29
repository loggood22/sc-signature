"""Signature table and matching: N -> which type, how many.

A cluster's signature is the single-rock signature times the rock count, so
for a reading N the matcher returns every table row where N == k * base (k = 1..max).
In-game the numbers are exact integers; base values sit only 15 apart
(about 0.4 %), so a wide percentage tolerance would make every reading
ambiguous. Exact matches therefore come first; "near" matches (within
near_tolerance_pct) are only offered when nothing matches exactly, and are
marked as approximate.
"""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

CATEGORIES = ("ship", "ground", "debris")
CATEGORY_LABEL = {"ship": "ship rock", "ground": "ground / ROC", "debris": "wreck / debris"}


@dataclass(frozen=True)
class Entry:
    name: str
    category: str
    base: int
    note: str = ""
    source: str = ""
    source_url: str = ""


@dataclass(frozen=True)
class Candidate:
    entry: Entry
    count: int
    exact: bool
    error_pct: float  # |N - count*base| / (count*base) * 100

    @property
    def expected(self) -> int:
        return self.entry.base * self.count

    @property
    def label(self) -> str:
        return f"{self.entry.name} ×{self.count}"


@dataclass(frozen=True)
class MatchResult:
    value: int
    candidates: Sequence[Candidate]

    @property
    def exact(self) -> bool:
        return bool(self.candidates) and self.candidates[0].exact

    @property
    def found(self) -> bool:
        return bool(self.candidates)

    def headline(self) -> str:
        if not self.candidates:
            return f"unknown signature {self.value}"
        first = self.candidates[0]
        prefix = "" if first.exact else "≈ "
        # a sum that fits other kinds too is never decided silently: "Обломки ×4 · or ROC deposit ×2"
        other = next((c for c in self.candidates[1:] if c.exact == first.exact
                      and c.entry.name != first.entry.name), None)
        return prefix + first.label + (f" · or {other.label}" if other else "")


def load_table(path: Path) -> List[Entry]:
    return parse_table(Path(path).read_text(encoding="utf-8-sig"))


def parse_table(text: str) -> List[Entry]:
    """Parse `name;category;base;note;source;source_url`.

    Lines starting with '#' and blank lines are skipped, as is the header
    row (any row whose signature column is not a number). A 3-column file
    (`тип;сигнатура;примечание`, the short form) is accepted too and treated
    as category `ship`.
    """
    lines = [ln for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    entries: List[Entry] = []
    for row in csv.reader(io.StringIO("\n".join(lines)), delimiter=";"):
        row = [c.strip() for c in row]
        if len(row) >= 4 and row[1].lower() in CATEGORIES:
            name, category, base_s, note = row[0], row[1].lower(), row[2], row[3]
            source = row[4] if len(row) >= 5 else ""
            source_url = row[5] if len(row) >= 6 else ""
        elif len(row) >= 2:
            name, category, base_s = row[0], "ship", row[1]
            note = ";".join(row[2:]) if len(row) > 2 else ""
            source = source_url = ""
        else:
            continue
        base_s = base_s.replace(" ", "").replace("\u00a0", "")
        if not base_s.isdigit():
            continue  # header or a row marked "заполнить"
        base = int(base_s)
        if base <= 0 or not name:
            continue
        entries.append(Entry(name=name, category=category, base=base, note=note,
                             source=source, source_url=source_url))
    return entries


def match(
    value: int,
    table: Iterable[Entry],
    max_count: int = 10,
    near_tolerance_pct: float = 0.5,
    categories: Optional[Iterable[str]] = None,
    max_near: int = 3,
    prefer: Sequence[str] = (),
) -> MatchResult:
    """All exact candidates (sorted), or, failing that, the closest near ones.

    `prefer`: what the situation makes likely, first first: a category ("debris") or
    "category:name" ("ground:ROC"). It only orders; every candidate stays in the list."""
    allowed = set(categories) if categories else None
    exact: List[Candidate] = []
    near: List[Candidate] = []
    if value <= 0:
        return MatchResult(value, ())
    for e in table:
        if allowed is not None and e.category not in allowed:
            continue
        limit = max_count
        if value % e.base == 0:
            k = value // e.base
            if 1 <= k <= limit:
                exact.append(Candidate(e, k, True, 0.0))
                continue
        k = round(value / e.base)
        if 1 <= k <= limit:
            err = abs(value - k * e.base) / (k * e.base) * 100.0
            if err <= near_tolerance_pct:
                near.append(Candidate(e, k, False, err))
    order = {c: i for i, c in enumerate(CATEGORIES)}

    def rank(c: Candidate) -> int:
        for i, p in enumerate(prefer):
            cat, _, name = p.partition(":")
            if c.entry.category == cat and (not name or name.lower() in c.entry.name.lower()):
                return i
        return len(prefer)

    if exact:
        # What the situation prefers first, then ship rocks (the scanner use case), then fewer rocks.
        exact.sort(key=lambda c: (rank(c), order.get(c.entry.category, 9), c.count, c.entry.base))
        return MatchResult(value, tuple(exact))
    near.sort(key=lambda c: (c.error_pct, c.count))
    return MatchResult(value, tuple(near[:max_near]))


def describe(c: Candidate) -> str:
    """One detail line: '3585 × 3 = 10755 · ship rock'."""
    eq = "=" if c.exact else "≈"
    return f"{c.entry.base} × {c.count} {eq} {c.expected} · {CATEGORY_LABEL.get(c.entry.category, c.entry.category)}"


def collisions(table: Sequence[Entry], max_count: int = 10, categories: Optional[Iterable[str]] = None):
    """Values reachable by more than one (type, count) pair — for tests and the README."""
    allowed = set(categories) if categories else None
    seen = {}
    for e in table:
        if allowed is not None and e.category not in allowed:
            continue
        limit = max_count
        for k in range(1, limit + 1):
            seen.setdefault(e.base * k, []).append((e.name, k))
    return {v: hits for v, hits in seen.items() if len({h[0] for h in hits}) > 1}


def nearest(value: int, table: Iterable[Entry], max_count: int = 10, categories: Optional[Iterable[str]] = None,
            n: int = 3) -> List[Dict]:
    """For a number the table cannot decode: the closest group sums (one per kind), so the player sees what it
    is near. They are NOT a decoding - the card says "Unknown signature" above them."""
    allowed = set(categories) if categories else None
    best: Dict[str, Tuple[int, int, Entry]] = {}
    for e in table:
        if allowed is not None and e.category not in allowed:
            continue
        limit = max_count
        for k in range(1, limit + 1):
            d = abs(value - e.base * k)
            if e.name not in best or d < best[e.name][0]:
                best[e.name] = (d, k, e)
    rows = sorted(best.values(), key=lambda t: (t[0], t[1]))[:n]
    return [{"name": e.name, "count": k, "base": e.base, "expected": e.base * k, "diff": value - e.base * k,
             "category": e.category, "category_label": CATEGORY_LABEL.get(e.category, e.category)}
            for _, k, e in rows]
