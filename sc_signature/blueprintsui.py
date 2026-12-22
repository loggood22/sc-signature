"""PC BLUEPRINTS window: blueprint -> how to get it -> ingredient -> where to mine -> the place.

Renders the generated SCMDB index (``shared/scmdb/{live,ptu}/blueprints.json``) only; every join is made by
``tools/update_scmdb.py`` and looked up through :mod:`sc_signature.blueprints`.  Back returns to the
previous page with its search, filter and scroll position kept.
"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk
from typing import Any

from . import blueprints as bp
from .config import bundled_dir
from .i18n import t
from .ui_style import ACCENT, BG, DIM, FG, LINE, PANEL, PANEL_HI

LIST_LIMIT = 60
DATA = "Data: SCMDB (scmdb.net)"   # the attribution the data's author agreed to; never translated


def method(name: str) -> str:
    return t({"ship": "bp.method.ship", "ROC": "bp.method.ROC", "hand": "bp.method.hand"}.get(name, "bp.method.ship"))


class BlueprintsWindow:
    def __init__(self, app) -> None:
        self.app = app
        self.win = tk.Toplevel(app.root, bg=BG)
        self.win.title(t("bp.window"))
        self.win.geometry("980x820")
        self.win.minsize(720, 520)
        self.win.protocol("WM_DELETE_WINDOW", self.close)
        try:
            self.index: dict[str, Any] | None = bp.load_index(bundled_dir() / "shared" / "scmdb" / bp.data_channel(app.hub.active_channel.get("channel")) / "blueprints.json")
        except (OSError, ValueError):
            self.index = None
        self.mode = "blueprints"
        self.reference_mode = "ore"
        self.mining_method = bp.ALL
        self.filters = bp.OreFilters()
        self.resource_sections: dict[tuple[str, str], bool] = {}
        self.qualities: dict[str, list[int]] = {}
        self.queries = {mode: tk.StringVar() for mode in ("blueprints", "materials", "reference")}
        self.query = self.queries[self.mode]
        self.category = tk.StringVar(value=bp.ALL)
        self.stack: list[tuple[Any, ...]] = [("list",)]
        self.scroll: list[float] = [0.0]
        self.page_modes = [self.mode]
        self._build_frame()
        self._render()
        self._channel_job = self.win.after(1000, self._watch_channel)

    # --- window plumbing -------------------------------------------------------------------------
    def exists(self) -> bool:
        try: return bool(self.win.winfo_exists())
        except tk.TclError: return False

    def focus(self) -> None:
        self.win.deiconify(); self.win.lift(); self.win.focus_force()

    def _watch_channel(self) -> None:
        if self.index and self.index.get("channel") != bp.data_channel(self.app.hub.active_channel.get("channel")):
            self._render()
        self._channel_job = self.win.after(1000, self._watch_channel)

    def close(self) -> None:
        if getattr(self, "_channel_job", None): self.win.after_cancel(self._channel_job)
        self.app._blueprints = None
        self.win.destroy()

    def _font(self, size: int = 10, bold: bool = False):
        return (self.app.font_name, size, "bold" if bold else "normal")

    def _build_frame(self) -> None:
        self.header = tk.Frame(self.win, bg=BG, padx=18, pady=12)
        self.header.pack(fill="x")
        holder = tk.Frame(self.win, bg=BG)
        holder.pack(fill="both", expand=True)
        self.canvas = tk.Canvas(holder, bg=BG, highlightthickness=0)
        bar = ttk.Scrollbar(holder, orient="vertical", command=self.canvas.yview)
        bar.pack(side="right", fill="y")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.configure(yscrollcommand=bar.set)
        self.body = tk.Frame(self.canvas, bg=BG, padx=18, pady=6)
        item = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(item, width=e.width))
        self.body.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.win.bind("<MouseWheel>", self._wheel)
        self.win.bind("<Escape>", lambda _e: self._back())
        self.win.bind("<Alt-Left>", lambda _e: self._back())

    def _wheel(self, event) -> None:
        if isinstance(event.widget, ttk.Combobox):
            return
        if self.canvas.yview() != (0.0, 1.0) and event.delta:
            self.canvas.yview_scroll(-1 if event.delta > 0 else 1, "units")

    def _go(self, *page: Any) -> None:
        if page[0] == "blueprint" and self.mode == "reference":
            self.mode = "blueprints"; self.query = self.queries[self.mode]
        self.scroll[-1] = self.canvas.yview()[0]
        self.stack.append(page)
        self.page_modes.append(self.mode)
        self.scroll.append(0.0)
        self._render()

    def _back(self) -> None:
        if len(self.stack) > 1:
            self.stack.pop(); self.scroll.pop(); self.page_modes.pop()
            self.mode = self.page_modes[-1]; self.query = self.queries[self.mode]
            self._render()

    def _render(self) -> None:
        for child in (*self.header.winfo_children(), *self.body.winfo_children()):
            child.destroy()
        channel = bp.data_channel(self.app.hub.active_channel.get("channel"))
        if self.index is not None and self.index.get("channel") != channel:
            try:
                self.index = bp.load_index(bundled_dir() / "shared" / "scmdb" / channel / "blueprints.json")
            except (OSError, ValueError):
                self.index = None
            self.stack = [("list",)]; self.scroll = [0.0]; self.page_modes = [self.mode]
        page = self.stack[-1]
        tabs = tk.Frame(self.header, bg=BG); tabs.pack(fill="x", pady=4)
        for label, mode in (("BLUEPRINTS", "blueprints"), ("ORES", "reference")):
            selected = (self.mode == "reference") == (mode == "reference")
            ttk.Button(tabs, text=("✓ " if selected else "") + label, command=lambda m=mode: self._set_mode(m)).pack(side="left", padx=4)
        if self.index is None:
            self._text(self.body, t("bp.unavailable"), fg=DIM)
        elif page[0] == "list":
            self._list_page()
        elif page[0] == "resource":
            self._resource_page(page[1])
        elif page[0] == "reference_place":
            self._reference_place(page[1])
        elif page[0] == "blueprint":
            self._blueprint_page(page[1])
        elif page[0] == "ore":
            self._ore_page(page[1], page[2])
        elif page[0] == "location":
            self._location_page(page[1], page[2], page[3])
        self.win.update_idletasks()
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        self.canvas.yview_moveto(self.scroll[-1])

    # --- small widgets ---------------------------------------------------------------------------
    def _text(self, parent, text: str, *, fg=FG, size: int = 10, bold: bool = False, wrap: int = 900, pady=1) -> tk.Label:
        label = tk.Label(parent, text=text, bg=parent.cget("bg"), fg=fg, justify="left", anchor="w",
                         wraplength=wrap, font=self._font(size, bold))
        label.pack(fill="x", pady=pady)
        return label

    def _section(self, title: str, trailing: str = "") -> None:
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", pady=(14, 4))
        tk.Label(row, text=title.upper(), bg=BG, fg=DIM, font=self._font(9, True)).pack(side="left")
        if trailing:
            tk.Label(row, text=trailing.upper(), bg=BG, fg=DIM, font=self._font(9)).pack(side="right")
        tk.Frame(self.body, bg=LINE, height=1).pack(fill="x", pady=(0, 6))

    def _chip(self, parent, text: str, *, strong: bool = False) -> tk.Label:
        """A framed word: never colour alone (the owner cannot tell red from green)."""
        chip = tk.Label(parent, text=text, bg=PANEL_HI if strong else PANEL, fg=ACCENT if strong else FG,
                        font=self._font(9, strong), padx=6, pady=1, highlightthickness=1,
                        highlightbackground=ACCENT if strong else LINE)
        chip.pack(side="left", padx=(0, 6), pady=2)
        return chip

    def _card(self, parent=None, command=None) -> tk.Frame:
        card = tk.Frame(parent or self.body, bg=PANEL, padx=12, pady=8, highlightthickness=1, highlightbackground=LINE)
        card.pack(fill="x", pady=3)
        if command is not None:
            card.configure(cursor="hand2")
            card.bind("<Enter>", lambda _e: card.configure(highlightbackground=ACCENT))
            card.bind("<Leave>", lambda _e: card.configure(highlightbackground=LINE))
        return card

    @staticmethod
    def _clickable(widget, command) -> None:
        """Every label of a card reaches the card's action (call after the card is filled)."""
        pending = [widget]
        while pending:
            current = pending.pop()
            current.bind("<Button-1>", lambda _e: command())
            pending.extend(current.winfo_children())

    def _header(self, title: str, subtitle: str = "") -> None:
        if len(self.stack) > 1:
            ttk.Button(self.header, text=t("bp.back"), command=self._back).pack(anchor="w", pady=(0, 6))
        top = tk.Frame(self.header, bg=BG)
        top.pack(fill="x")
        tk.Label(top, text=title, bg=BG, fg=FG, font=self._font(15, True), anchor="w").pack(side="left")
        tk.Label(self.header, text=DATA + (" · " + (self.index.get("dataChannel") or self.index.get("channel", "live")).upper() + " " + self.index.get("gameVersion", "").split("-")[0] if self.index else ""), bg=BG, fg=DIM, font=self._font(9), anchor="w").pack(fill="x")
        if subtitle:
            tk.Label(self.header, text=subtitle, bg=BG, fg=DIM, font=self._font(10), anchor="w").pack(fill="x")

    # --- pages -----------------------------------------------------------------------------------
    def _list_page(self) -> None:
        assert self.index is not None
        self._header("ORES" if self.mode == "reference" else t("bp.title"))
        modes = tk.Frame(self.header, bg=BG)
        modes.pack(fill="x", pady=6)
        for mode in (() if self.mode == "reference" else ("blueprints", "materials")):
            ttk.Button(modes, text=("✓ " if mode == self.mode else "") + t(f"lib.{mode}"),
                       command=lambda mode=mode: self._set_mode(mode)).pack(side="left", padx=(0, 8))
        if self.mode != "blueprints":
            return self._library_list()
        controls = tk.Frame(self.header, bg=BG)
        controls.pack(fill="x", pady=(8, 0))
        entry = ttk.Entry(controls, textvariable=self.query)
        entry.pack(side="left", fill="x", expand=True)
        tk.Label(controls, text=t("bp.type"), bg=BG, fg=DIM, font=self._font(9)).pack(side="left", padx=(12, 4))
        names = bp.categories(self.index)
        shown = {name: (t("bp.all") if name == bp.ALL else name) for name in names}
        reverse = {v: k for k, v in shown.items()}
        picker = ttk.Combobox(controls, state="readonly", width=18, values=[shown[n] for n in names])
        picker.set(shown.get(self.category.get(), shown[bp.ALL]))
        picker.pack(side="left")
        count = tk.Label(self.header, bg=BG, fg=DIM, font=self._font(9), anchor="w")
        count.pack(fill="x", pady=(6, 0))
        results = tk.Frame(self.body, bg=BG)
        results.pack(fill="x")

        def refresh(*_ignored) -> None:
            for child in results.winfo_children():
                child.destroy()
            rows = bp.search(self.index, self.query.get(), self.category.get())
            count.configure(text=t("bp.count", shown=min(len(rows), LIST_LIMIT), total=len(rows)))
            for row in rows[:LIST_LIMIT]:
                self._blueprint_card(results, row)
            if len(rows) > LIST_LIMIT:
                self._text(results, t("bp.more", shown=LIST_LIMIT, total=len(rows)), fg=DIM, pady=(8, 4))
            if not rows:
                self._text(results, t("bp.none"), fg=DIM, pady=8)

        def typed(*_ignored) -> None:
            refresh(); self.canvas.yview_moveto(0)

        def picked(_event=None) -> None:
            self.category.set(reverse.get(picker.get(), bp.ALL)); typed()

        picker.bind("<<ComboboxSelected>>", picked)
        trace = self.query.trace_add("write", typed)
        entry.bind("<Destroy>", lambda _e, variable=self.query: variable.trace_remove("write", trace))
        refresh()
        entry.focus_set()

    def _blueprint_card(self, parent, row: dict[str, Any]) -> None:
        open_it = lambda row=row: self._go("blueprint", row["id"])
        card = self._card(parent, open_it)
        tk.Label(card, text=row["name"], bg=PANEL, fg=FG, font=self._font(11, True), anchor="w").pack(fill="x")
        detail = " · ".join(x for x in (row.get("category"), row.get("subtypeLabel"), row.get("manufacturer")) if x)
        tk.Label(card, text=detail, bg=PANEL, fg=DIM, font=self._font(9), anchor="w").pack(fill="x")
        chips = tk.Frame(card, bg=PANEL)
        chips.pack(fill="x", pady=(4, 0))
        for name in dict.fromkeys(m["name"] for m in row.get("materials", [])):
            self._chip(chips, name)
        self._clickable(card, open_it)

    def _blueprint_page(self, blueprint_id: str) -> None:
        row = bp.blueprint(self.index, blueprint_id)
        if row is None:
            return self._back()
        self._header(row["name"], " · ".join(x for x in (row.get("category"), row.get("subtypeLabel"), row.get("manufacturer")) if x))
        self._quality_planner(row)
        self._section(t("bp.ingredients"))
        for material in row.get("materials", []):
            go = lambda m=material: self._go("ore", blueprint_id, m["name"]) if m.get("mineable") else self._go("resource", m["name"])
            card = self._card(command=go)
            line = tk.Frame(card, bg=PANEL)
            line.pack(fill="x")
            tk.Label(line, text=(t("lib.or") + " " if material.get("alternative") else "") + material["name"], bg=PANEL, fg=FG, font=self._font(11, True)).pack(side="left")
            tk.Label(line, text="›", bg=PANEL, fg=ACCENT, font=self._font(13, True)).pack(side="right")
            tk.Label(line, text=bp.quantity(material), bg=PANEL, fg=FG, font=self._font(11)).pack(side="right", padx=10)
            extra = [material.get("slot")]
            if (material.get("minQuality") or 0) > 1:
                extra.append(t("bp.min_quality", q=bp.number(material["minQuality"])))
            if any(extra):
                tk.Label(card, text=" · ".join(x for x in extra if x), bg=PANEL, fg=DIM, font=self._font(9), anchor="w").pack(fill="x")
            self._clickable(card, go)
        self._section(t("bp.how_to_get"))
        groups = row.get("missionGroups") or []
        if not groups:
            self._text(self.body, t("bp.no_missions"), fg=DIM)
        for group in groups:
            card = self._card()
            tk.Label(card, text=group["giver"], bg=PANEL, fg=ACCENT, font=self._font(10, True), anchor="w").pack(fill="x", pady=(0, 2))
            for mission in group["missions"]:
                tk.Label(card, text=mission.get("name") or "—", bg=PANEL, fg=FG, font=self._font(10), anchor="w",
                         justify="left", wraplength=860).pack(fill="x")
                line = bp.mission_line(mission, rep=t("bp.rep", n="{n}"), chance=t("bp.chance", pct="{pct}"))
                if line:
                    tk.Label(card, text=line, bg=PANEL, fg=DIM, font=self._font(9), anchor="w").pack(fill="x", pady=(0, 3))

    def _ore_facts(self, parent, ore: dict[str, Any]) -> None:
        facts = []
        if ore.get("rarity"):
            facts.append((t("bp.rarity"), str(ore["rarity"]).capitalize()))
        for method_name, value in (ore.get("signatures") or {}).items():
            facts.append((f"{t('bp.signature')} · {method(method_name)}", bp.number(value)))
        if ore.get("instability") is not None:
            facts.append((t("bp.instability"), bp.number(ore["instability"])))
        if ore.get("resistance") is not None:
            facts.append((t("bp.resistance"), bp.signed_percent(ore["resistance"])))
        row = tk.Frame(parent, bg=parent.cget("bg"))
        row.pack(fill="x", pady=(6, 0))
        for label, value in facts:
            cell = tk.Frame(row, bg=row.cget("bg"))
            cell.pack(side="left", padx=(0, 22))
            tk.Label(cell, text=label.upper(), bg=row.cget("bg"), fg=DIM, font=self._font(8)).pack(anchor="w")
            tk.Label(cell, text=value, bg=row.cget("bg"), fg=FG, font=self._font(12, True)).pack(anchor="w")

    def _content_text(self, rock: dict[str, Any]) -> str:
        text = f"{t('bp.rock', ore=rock['rock'])} {bp.percent_range(rock.get('min'), rock.get('max'))}"
        if rock.get("hqMin") is not None:
            text += f" ({t('bp.hq', range=bp.percent_range(rock['hqMin'], rock['hqMax']))})"
        return text

    def _ore_page(self, blueprint_id: str, ore_name: str) -> None:
        row = bp.blueprint(self.index, blueprint_id)
        ore = bp.ore(self.index, ore_name)
        if row is None or ore is None:
            return self._back()
        self._header(f"{t('bp.where')}: {ore_name}", t("bp.for", name=row["name"]))
        self._ore_facts(self.header, ore)
        ttk.Button(self.header, text=t("lib.open_reference"), command=lambda: self.open_reference(ore_name)).pack(anchor="w", pady=6)
        places = bp.places(self.index, ore_name)
        self._section(t("bp.where"), str(len(places)))
        for place in places:
            location_id = place["locationId"]
            go = lambda location_id=location_id: self._go("location", blueprint_id, ore_name, location_id)
            card = self._card(command=go)
            top = tk.Frame(card, bg=PANEL)
            top.pack(fill="x")
            tk.Label(top, text=bp.place_title(place), bg=PANEL, fg=FG, font=self._font(11, True)).pack(side="left")
            if place.get("locationType"):
                tk.Label(top, text=place["locationType"], bg=PANEL, fg=DIM, font=self._font(9)).pack(side="left", padx=8)
            tk.Label(top, text="›", bg=PANEL, fg=ACCENT, font=self._font(13, True)).pack(side="right")
            methods = " / ".join(method(m) for m in place.get("methods", []))
            rock = {"rock": place.get("bestRock"), "min": place.get("bestMin"), "max": place.get("bestMax"),
                    "hqMin": place.get("hqMin"), "hqMax": place.get("hqMax")}
            parts = [methods, self._content_text(rock)]
            if place.get("rockShare") is not None:
                parts.append(t("bp.share", pct=bp.number(place["rockShare"])))
            tk.Label(card, text=" · ".join(p for p in parts if p), bg=PANEL, fg=DIM, font=self._font(9), anchor="w").pack(fill="x")
            others = bp.also_here(self.index, row, ore_name, location_id)
            if others:
                badges = tk.Frame(card, bg=PANEL)
                badges.pack(fill="x", pady=(4, 0))
                self._chip(badges, "◆ " + t("bp.here_too", ores=", ".join(others)), strong=True)
            self._clickable(card, go)

    def _location_page(self, blueprint_id: str, ore_name: str, location_id: str) -> None:
        row = bp.blueprint(self.index, blueprint_id)
        page = bp.location_page(self.index, location_id)
        if row is None or page is None:
            return self._back()
        self._header(bp.place_title(page), " · ".join(x for x in (page.get("locationType"), t("bp.for", name=row["name"])) if x))
        wanted = [ore_name, *bp.also_here(self.index, row, ore_name, location_id)]
        by_name = {o["name"]: o for o in page.get("ores", [])}
        self._section(t("bp.for_this"))
        card = self._card()
        for name in wanted:
            ore = by_name.get(name)
            if ore is None:
                continue
            line = tk.Frame(card, bg=PANEL)
            line.pack(fill="x", pady=1)
            self._chip(line, "◆ " + name, strong=True)
            best = ore["rocks"][0]
            tk.Label(line, text=f"{method(best['method'])} · {self._content_text(best)}", bg=PANEL, fg=FG,
                     font=self._font(10)).pack(side="left")
        self._section(t("bp.all_ores"), str(len(page.get("ores", []))))
        table = tk.Frame(self.body, bg=BG)
        table.pack(fill="x")
        heads = (t("bp.col.ore"), t("bp.rarity"), t("bp.col.content"), t("bp.instability"), t("bp.resistance"), t("bp.signature"))
        for col, head in enumerate(heads):
            tk.Label(table, text=head.upper(), bg=BG, fg=DIM, font=self._font(8), anchor="w").grid(row=0, column=col, sticky="w", padx=(0, 14))
        table.grid_columnconfigure(2, weight=1)
        for r, ore in enumerate(page.get("ores", []), start=1):
            mine = ore["name"] in wanted
            content = "\n".join(f"{method(rock['method'])}{' · ' + t('ores.rare_group') if rock.get('rareGroup') else ''} · {self._content_text(rock)}"
                                + (f" · {t('bp.share', pct=bp.number(rock['share']))}" if rock.get("share") is not None else "")
                                for rock in ore["rocks"])
            cells = (("◆ " if mine else "") + ore["name"], str(ore.get("rarity") or "").capitalize(), content,
                     bp.number(ore.get("instability")), bp.signed_percent(ore.get("resistance")),
                     " / ".join(bp.number(v) for v in (ore.get("signatures") or {}).values()))
            for col, value in enumerate(cells):
                tk.Label(table, text=value, bg=BG, fg=ACCENT if (mine and col == 0) else FG if col in (0, 2) else DIM,
                         font=self._font(10, mine and col == 0), anchor="nw", justify="left").grid(
                    row=r, column=col, sticky="nw", padx=(0, 14), pady=3)
        refineries = page.get("refineries") or []
        if refineries:
            self._section(t("bp.refineries", system=page.get("system") or ""))
            for refinery in refineries:
                bonuses = refinery.get("bonuses") or {}
                mine = [f"{name} {'+' if bonuses[name] > 0 else '−' if bonuses[name] < 0 else ''}{abs(bonuses[name])}%"
                        for name in wanted if name in bonuses]
                text = refinery["name"] + (f"  ·  {t('bp.refinery_bonus')}: " + ", ".join(mine) if mine else "")
                self._text(self.body, text, fg=FG if mine else DIM)


    def _set_mode(self, mode: str) -> None:
        self.mode = mode
        self.query = self.queries[mode]
        self.stack = [("list",)]
        self.scroll = [0.0]
        self.page_modes = [self.mode]
        self._render()

    def open_reference(self, name: str) -> None:
        self.filters = bp.OreFilters(); self.mining_method = bp.ALL
        self._set_mode("reference")
        canonical = bp.ore_name(self.index, name) if self.index else None
        if canonical:
            self._go("resource", canonical)
        else:
            self.query.set(name)
            self._render()
        self.focus()

    def _library_list(self) -> None:
        if self.mode == "reference":
            controls = tk.Frame(self.header, bg=BG)
            controls.pack(fill="x", pady=4)
            def select_mode(mode):
                self.reference_mode = mode; self._render()
            def select_method(method):
                self.mining_method = method; self.filters.method = method; self._render()
            for mode in ("ore", "place"):
                ttk.Button(controls, text=("✓ " if self.reference_mode == mode else "") + t(f"lib.by_{mode}"),
                           command=lambda mode=mode: select_mode(mode)).pack(side="left", padx=(0, 8))
            for way in (bp.ALL, "ship", "ROC", "hand"):
                ttk.Button(controls, text=("✓ " if way == self.mining_method else "") + (t("bp.all") if way == bp.ALL else method(way)),
                           command=lambda way=way: select_method(way)).pack(side="left", padx=(0, 4))
        if self.mode == "reference": self._filter_controls()
        entry = ttk.Entry(self.header, textvariable=self.query)
        entry.pack(fill="x", pady=4)
        self._text(self.header, t("lib.search_material") if self.mode == "materials" else t("lib.search"), fg=DIM, size=9)
        results = tk.Frame(self.body, bg=BG); results.pack(fill="x")
        def refresh(*_):
            for child in results.winfo_children(): child.destroy()
            if self.mode == "materials":
                rows = [(n, t("lib.uses", n=len(bp.uses(self.index, n))), ("resource", n))
                        for n in bp.material_names(self.index, self.query.get())]
            elif self.reference_mode == "ore":
                rows = [(o["name"], t("lib.places", n=len([p for p in o["places"] if self.mining_method == bp.ALL or self.mining_method in p["methods"]])),
                         ("resource", o["name"])) for o in bp.filtered_ores(self.index, self.query.get(), self.filters)]
            else:
                rows = [(bp.place_title(p), self._type(p.get("locationType")), ("reference_place", p["id"]))
                        for p in bp.filtered_pages(self.index, self.query.get(), self.filters)]
            self._text(results, t("lib.results", n=len(rows)), fg=DIM)
            for title, detail, page in rows:
                go = lambda page=page: self._go(*page)
                card = self._card(results, go)
                self._text(card, title + " ›", bold=True)
                self._text(card, detail, fg=DIM, size=9)
                self._clickable(card, go)
            if not rows: self._text(results, t("bp.none"), fg=DIM)
        trace = self.query.trace_add("write", refresh)
        entry.bind("<Destroy>", lambda _, variable=self.query: variable.trace_remove("write", trace))
        refresh()

    @staticmethod
    def _type(value) -> str:
        return t(f"lib.type.{value}") if value in ("belt", "lagrange", "moon", "planet", "cluster", "cave", "event") else (value or "—")

    def _reference_rows(self, parent, name: str, location_id: str) -> None:
        page = bp.location_page(self.index, location_id)
        row = next((o for o in page["ores"] if o["name"] == name), None)
        for rock in (self.filters.rocks(row) if row and self.mode == "reference" else (row or {}).get("rocks", [])):
            if self.mode == "reference" and self.mining_method not in (bp.ALL, rock["method"]): continue
            chance = "—" if rock.get("share") is None else bp.number(rock["share"]) + "%"
            self._text(parent, f"{method(rock['method'])}{' · ' + t('ores.rare_group') if rock.get('rareGroup') else ''} · {rock['rock']} · {t('lib.chance')}: {chance} · {t('lib.share')}: {bp.percent_range(rock.get('min'), rock.get('max'))}", size=9)

    def _resource_page(self, name: str) -> None:
        ore = bp.ore(self.index, name)
        self._header(name)
        if ore:
            if self.mode != "reference":
                ttk.Button(self.header, text="ORES ›", command=lambda: self.open_reference(name)).pack(anchor="w")
            self._ore_facts(self.header, ore)
            if ore.get("qualityBands"):
                self._text(self.body, t("ores.quality_bands"), fg=DIM)
                for i, value in enumerate(ore["qualityBands"]):
                    self._text(self.body, f"{i+1} · {bp.number(value)} / 1000", size=9)
                    bar = ttk.Progressbar(self.body, maximum=1000, value=value); bar.pack(fill="x")
        places = next((o["places"] for o in bp.filtered_ores(self.index, filters=self.filters) if o["name"] == name), []) if self.mode == "reference" else (ore or {}).get("places", [])
        show_uses = self.resource_sections.get((self.mode, name), self.mode == "materials")
        controls = tk.Frame(self.header, bg=BG); controls.pack(fill="x", pady=6)
        uses = bp.uses(self.index, name)
        def select(value):
            self.resource_sections[(self.mode, name)] = value; self.scroll[-1] = 0; self._render()
        for value, title, count in ((False, t("bp.where"), len(places)), (True, t("lib.blueprints"), len(uses))):
            ttk.Button(controls, text=("✓ " if show_uses == value else "") + f"{title} ({count})",
                       command=lambda value=value: select(value)).pack(side="left", padx=(0, 8))
        if show_uses:
            self._section(t("lib.used_in"))
            for row in uses: self._blueprint_card(self.body, row)
            if not uses: self._text(self.body, t("lib.no_uses"), fg=DIM)
            return
        self._section(t("bp.where"), t("lib.places", n=len(places)))
        self._text(self.body, t("lib.probability_note"), fg=DIM, size=9)
        for place in places:
            go = lambda place=place: self._go("reference_place", place["locationId"])
            card = self._card(command=go)
            self._text(card, bp.place_title(place) + " ›", bold=True)
            self._text(card, self._type(place.get("locationType")), fg=DIM, size=9)
            self._reference_rows(card, name, place["locationId"])
            self._clickable(card, go)
        if not places: self._text(self.body, t("lib.no_places"), fg=DIM)

    def _reference_place(self, location_id: str) -> None:
        page = next((p for p in bp.filtered_pages(self.index, filters=self.filters) if p["id"] == location_id), None) if self.mode == "reference" else bp.location_page(self.index, location_id)
        if page is None:
            self._header(t("bp.none")); return
        self._header(bp.place_title(page), self._type(page.get("locationType")))
        self._section(t("bp.all_ores"))
        for ore in page["ores"]:
            if self.mode == "reference" and self.mining_method != bp.ALL and not any(r["method"] == self.mining_method for r in ore["rocks"]): continue
            go = lambda ore=ore: self._go("resource", ore["name"])
            card = self._card(command=go)
            self._text(card, ore["name"] + " ›", bold=True)
            self._reference_rows(card, ore["name"], location_id)
            self._text(card, t("lib.elsewhere", name=ore["name"]), fg=ACCENT, size=9)
            self._clickable(card, go)

    def _quality_planner(self, row: dict[str, Any]) -> None:
        slots = row.get("qualitySlots", [])
        if not slots: return
        values = self.qualities.setdefault(row["id"], [max(500, s["minimumQuality"]) for s in slots])
        self._section(t("lib.quality"))
        self._text(self.body, t("lib.quality_note"), fg=DIM, size=9)
        presets = tk.Frame(self.body, bg=BG); presets.pack(fill="x")
        result = tk.Frame(self.body, bg=BG)
        sliders = []
        preset_buttons = {}
        def refresh():
            for q, button in preset_buttons.items():
                selected = all(values[i] == max(q, slot["minimumQuality"]) for i, slot in enumerate(slots))
                button.configure(text=("✓ " if selected else "") + f"Q{q}")
            for child in result.winfo_children(): child.destroy()
            self._text(result, t("lib.finished"), bold=True)
            effects = bp.quality_effects(row, values)
            for name, value, additive in effects:
                self._text(result, f"{name}  {bp.effect_text(value, additive)}")
            if not effects: self._text(result, t("lib.no_effects"), fg=DIM)
        def preset(q):
            for i, slot in enumerate(slots):
                values[i] = max(q, slot["minimumQuality"]); sliders[i].set(values[i])
            refresh()
        for q in (500, 750, 1000):
            button = ttk.Button(presets, text=f"Q{q}", command=lambda q=q: preset(q))
            button.pack(side="left", padx=(0, 8))
            preset_buttons[q] = button
        for i, slot in enumerate(slots):
            minimum = slot["minimumQuality"]
            self._text(self.body, f"{slot['name']} · min Q{minimum}", size=9)
            def change(v, i=i):
                values[i] = int(float(v)); refresh()
            slider = tk.Scale(self.body, from_=minimum, to=1000, orient="horizontal", resolution=1,
                bg=BG, fg=FG, highlightthickness=0, troughcolor=PANEL, command=change)
            slider.set(values[i]); slider.pack(fill="x"); sliders.append(slider)
        result.pack(fill="x", pady=6); refresh()

    def _filter_controls(self) -> None:
        controls = tk.Frame(self.header, bg=BG); controls.pack(fill="x")
        fields = (("system", sorted({p.get("system") for p in self.index["locationPages"] if p.get("system")})),
                  ("location_type", sorted({p.get("locationType") for p in self.index["locationPages"] if p.get("locationType")})),
                  ("rarity", [v for v in bp.RARITY_ORDER if any(o.get("rarity") == v for o in self.index["ores"].values())]),
                  ("sort", ["name", "chance", "content", "rarity", "places"]))
        for col, (field, values) in enumerate(fields):
            tk.Label(controls, text=t(f"ores.{field}"), bg=BG, fg=DIM).grid(row=0, column=col, sticky="w")
            values = values if field == "sort" else [bp.ALL, *values]
            labels = {v: (t("bp.all") if v == bp.ALL else self._type(v) if field == "location_type" else t(f"ores.sort.{v}") if field == "sort" else v) for v in values}
            selected = getattr(self.filters, field)
            shown = {("✓ " if v == selected else "") + labels[v]: v for v in values}
            picker = ttk.Combobox(controls, state="readonly", width=16, values=list(shown)); picker.set(next(k for k,v in shown.items() if v == selected)); picker.grid(row=1, column=col, sticky="ew", padx=3)
            def pick(_, widget=picker, field=field, choices=shown):
                setattr(self.filters, field, choices[widget.get()]); self._render()
            picker.bind("<<ComboboxSelected>>", pick)
        for field in ("chance", "content"):
            row = tk.Frame(self.header, bg=BG); row.pack(fill="x")
            self._text(row, t(f"ores.min_{field}"), fg=DIM, size=9)
            buttons = tk.Frame(row, bg=BG); buttons.pack(fill="x")
            for n in (0, 1, 5, 10, 25, 50, 75):
                def set_value(field=field, n=n):
                    setattr(self.filters, field, n); self._render()
                ttk.Button(buttons, text=("✓ " if getattr(self.filters, field) == n else "") + str(n) + "%", command=set_value).pack(side="left")
        row = tk.Frame(self.header, bg=BG); row.pack(fill="x", pady=4)
        def refinery(): self.filters.refinery = not self.filters.refinery; self._render()
        def reset(): self.filters = bp.OreFilters(); self.mining_method = bp.ALL; self.query.set(""); self._render()
        ttk.Button(row, text=("✓ " if self.filters.refinery else "") + t("ores.refinery"), command=refinery).pack(side="left")
        ttk.Button(row, text=t("ores.reset"), command=reset).pack(side="left", padx=8)
