"""The setup window for Star Citizen telemetry.

Opened by the installer at the end (and from the tray: "Game folders & telemetry..."). Every change
is shown before it is made. Telemetry is selected by default but can be declined. The firewall rule for the
tablet is a separate installer task (`--firewall add`); this window never needs administrator rights.
"""
from __future__ import annotations

import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog
from typing import Dict, List

from . import gamesetup
from .i18n import system_language
from .ui_style import ACCENT, BG, DIM, FG, LINE, PANEL

FONT = "Segoe UI" if sys.platform == "win32" else "Helvetica"

def run_setup_window(state: gamesetup.SetupState, parent=None,
                     language: str | None = None, config=None) -> List[str]:
    """Blocks until the window is closed; returns what was done, in words.

    `config`: the running app's Config, so the telemetry switch lands in the settings the app uses
    (None = load config.json, as the standalone `--setup` does)."""
    own_root = parent is None
    root = tk.Tk() if own_root else tk.Toplevel(parent)
    ru = (language or system_language()) == "ru"
    root.title("SC Signature — настройка" if ru else "SC Signature — set up")
    root.configure(bg=BG, padx=24, pady=20)
    try:
        root.attributes("-topmost", False)
    except tk.TclError:
        pass
    done: List[str] = []
    rows: List[Dict] = []
    def local(en: str, ru_text: str) -> str:
        return ru_text if ru else en

    def label(parent_, text, size=10, fg=FG, bold=False, wrap=620, **kw):
        w = tk.Label(parent_, text=text, bg=BG, fg=fg, font=(FONT, size, "bold" if bold else "normal"),
                     justify="left", anchor="w", wraplength=wrap)
        w.pack(fill="x", **kw)
        return w

    header = tk.Frame(root, bg=PANEL, padx=18, pady=14, highlightbackground=LINE, highlightthickness=1)
    header.pack(fill="x", pady=(0, 16))
    tk.Frame(header, bg=ACCENT, width=4, height=22).pack(side="left", padx=(0, 12))
    tk.Label(header, text="SC SIGNATURE  /  PC BRIDGE", bg=PANEL, fg=FG,
             font=(FONT, 14, "bold"), anchor="w").pack(side="left")

    label(root, local("1 / Game telemetry", "1 / Телеметрия игры"), 14, bold=True)
    label(root, local(
        "Allow SC Signature to receive the ship and character telemetry that Star Citizen sends to this PC only "
        "(127.0.0.1). Select the installed game channels below.",
        "Разрешить SC Signature получать телеметрию корабля и персонажа, которую Star Citizen отправляет только "
        "на этот ПК (127.0.0.1). Ниже выберите установленные версии игры.",
    ), fg=DIM, pady=(4, 6))

    label(root, local("Choose the LIVE / PTU channels where telemetry should be allowed:",
                      "Отметьте LIVE / PTU, где нужно разрешить телеметрию:"),
          11, bold=True, pady=(0, 6))
    label(root, local(
        f"SC Signature adds only `{gamesetup.LINE}` to USER.cfg, keeps a backup, and removes its change on uninstall. "
        "It does not read accounts, credentials, chat, or other game files.",
        f"SC Signature добавляет в USER.cfg только строку `{gamesetup.LINE}`, сохраняет резервную копию и удаляет "
        "своё изменение при деинсталляции. Учётные данные, переписка и другие файлы игры не читаются.",
    ), fg=DIM, pady=(0, 8))

    box = tk.Frame(root, bg=PANEL, padx=14, pady=12, highlightbackground=LINE, highlightthickness=1)
    box.pack(fill="x")
    status = label(root, "", 9, fg=DIM)

    def state_text(st: str) -> str:
        return {
            "on": local("telemetry is already allowed", "телеметрия уже разрешена"),
            "off": local("currently blocked in USER.cfg — tick this channel to allow it",
                         "сейчас запрещена в USER.cfg — отметьте эту версию, чтобы разрешить"),
            "absent": local("will add the one telemetry line", "будет добавлена одна строка телеметрии"),
            "nofile": local("will create USER.cfg with that one line", "USER.cfg будет создан с этой одной строкой"),
            "unreadable": local("USER.cfg could not be read — tick to retry",
                                "USER.cfg сейчас не читается — отметьте, чтобы повторить"),
        }.get(st, st)

    def add_row(inst: gamesetup.Install) -> None:
        st = gamesetup.grpc_state(inst.user_cfg)
        var = tk.BooleanVar(value=st in ("on", "absent", "nofile"))
        f = tk.Frame(box, bg=PANEL)
        f.pack(fill="x", pady=2)
        cb = tk.Checkbutton(f, variable=var, bg=PANEL, fg=FG, selectcolor=BG, activebackground=PANEL,
                            text=f"{inst.channel}   {inst.channel_dir}", font=(FONT, 10), anchor="w")
        cb.pack(fill="x")
        if st == "on":
            cb.configure(state="disabled")
        how = ", ".join(sorted(inst.sources))
        tk.Label(f, text=f"      {state_text(st)}  ({how})", bg=PANEL, fg=DIM, font=(FONT, 9),
                 anchor="w").pack(fill="x")
        rows.append({"inst": inst, "var": var, "state": st, "check": cb})

    def search() -> None:
        status.configure(text=local(
            "Looking for Star Citizen (launcher log, usual folders, a quick look at the drives)…",
            "Ищу Star Citizen (журнал лаунчера, обычные папки, быстрый просмотр дисков)…",
        ))
        # The launcher log and the drive scan take up to ~8 s: off the Tk thread, which in the running app
        # also draws the overlay and forwards the scans to the tablet.
        found: List = []

        def scan() -> None:
            try:
                found.extend(gamesetup.find_installs())
            except Exception:
                pass
            finally:
                found.append(None)            # the end marker

        def collect() -> None:
            try:
                if not root.winfo_exists():
                    return
            except tk.TclError:
                return
            if not found or found[-1] is not None:
                root.after(100, collect)
                return
            known = {str(r["inst"].channel_dir).lower() for r in rows}
            for inst in found[:-1]:
                if str(inst.channel_dir).lower() not in known:
                    add_row(inst)
            status.configure(text="" if rows else local(
                "Star Citizen was not found. Use “Add folder…” if it is installed.",
                "Star Citizen не найден. Если игра установлена, нажмите «Добавить папку…».",
            ))

        threading.Thread(target=scan, name="find-games", daemon=True).start()
        root.after(100, collect)

    def add_folder() -> None:
        d = filedialog.askdirectory(parent=root, title=local(
            "The StarCitizen folder (or LIVE / PTU in it)",
            "Папка StarCitizen (или LIVE / PTU внутри неё)",
        ))
        if not d:
            return
        found = gamesetup.channels_in(Path(d))
        known = {str(r["inst"].channel_dir).lower() for r in rows}
        new = [i for i in found if str(i.channel_dir).lower() not in known]
        for i in new:
            i.sources.add("manual")
            add_row(i)
        if not found:
            status.configure(text=local(f"No Star Citizen in {d} (Bin64\\StarCitizen.exe or Data.p4k)",
                                        f"В папке {d} нет Star Citizen (Bin64\\StarCitizen.exe или Data.p4k)"))

    bar = tk.Frame(root, bg=BG, pady=6)
    bar.pack(fill="x")
    tk.Button(bar, text=local("Add folder…", "Добавить папку…"), command=add_folder).pack(side="left")

    telemetry_applied = False

    def apply_telemetry() -> None:
        nonlocal telemetry_applied
        if telemetry_applied:
            return
        selected = [r for r in rows if r["var"].get()]
        failed = []
        for r in selected:
            if r["state"] != "on":
                done.append(gamesetup.enable(
                    r["inst"].channel_dir, state, override_off=r["state"] == "off"
                ))
            verified = gamesetup.grpc_state(r["inst"].user_cfg)
            r["state"] = verified
            if verified == "on":
                r["var"].set(True)
                r["check"].configure(state="disabled")
            else:
                failed.append(f"{r['inst'].channel}: {verified}")
        if selected and not failed:
            gamesetup.enable_client_telemetry(config)
            done.append("telemetry: enabled")
            status.configure(text=local(
                "Telemetry is enabled in Star Citizen and SC Signature. Restart the game if it was open.",
                "Телеметрия включена в Star Citizen и SC Signature. Если игра была запущена — перезапустите её.",
            ), fg=FG)
        elif failed:
            status.configure(text=local(
                "Could not verify USER.cfg: ", "Не удалось подтвердить USER.cfg: "
            ) + ", ".join(failed), fg="#ffb347")
        telemetry_applied = True

    def apply() -> None:
        apply_telemetry()
        root.destroy()

    end = tk.Frame(root, bg=BG, pady=12)
    end.pack(fill="x")
    apply_button = tk.Button(end, text=local("Apply", "Применить"),
                             command=apply, default="active")
    apply_button.pack(side="right")
    tk.Button(end, text=local("Skip", "Пропустить"), command=root.destroy).pack(side="right", padx=8)
    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.after(50, search)
    if own_root:
        root.mainloop()
    else:
        root.wait_window()
    return done
