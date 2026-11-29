"""Stop a build that would ship without the RSI Fankit (25.11: the APKs 0.5.0 and 0.5.1 had none of its files,
so the manufacturer logos and the Made By The Community mark were silently missing).

The Fankit is NOT in git (the owner's download; README "Fankit"): tools/fankit_prepare.py turns
assets/fankit into ios/FankitBundle/fankit, and every build copies that folder in. A copy of the project made
with `git archive` / `git worktree` does not have it - copy ios/FankitBundle/fankit from the main checkout.

    python tools/check_fankit.py source [ROOT]      # before a build: the prepared folder is complete
    python tools/check_fankit.py apk FILE.apk       # after the Android build
    python tools/check_fankit.py dist DIR           # after PyInstaller (the PC build's folder)

Exit 0 = complete; 1 = something missing (named, with where to get it).
"""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path
from typing import Iterable, List

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from fankit_prepare import LOGOS  # noqa: E402   the one list of manufacturer logos

BADGE = "made-by-the-community.png"
NOTICES = ("06_Fankit_Agreement_2025_11_19.pdf", "08_Fankit_Guidelines.pdf")


def expected_app() -> List[str]:
    """What the apps carry under fankit/ (Android: assets/fankit/, iPad: the bundle folder)."""
    return [BADGE] + [f"manufacturers/{k}.png" for k in sorted(LOGOS)]


def expected_pc() -> List[str]:
    """What the PC build carries under fankit/ (packaging/windows/SCSignature.spec)."""
    return [BADGE] + list(NOTICES)


def missing_in(names: Iterable[str], want: List[str]) -> List[str]:
    have = set(names)
    return [w for w in want if w not in have]


HOW = ("the Fankit is not in git: run tools/fankit_prepare.py on the owner's download (assets/fankit), or copy "
       "ios/FankitBundle/fankit from the main checkout into this copy of the project")


def main(argv: List[str]) -> int:
    if not argv or argv[0] not in ("source", "apk", "dist"):
        print(__doc__)
        return 2
    mode = argv[0]
    if mode == "source":
        root = Path(argv[1]) if len(argv) > 1 else HERE.parent
        folder = root / "ios" / "FankitBundle" / "fankit"
        names = [str(p.relative_to(folder)).replace("\\", "/") for p in folder.rglob("*") if p.is_file()] \
            if folder.is_dir() else []
        miss = missing_in(names, sorted(set(expected_app() + expected_pc())))
        where = folder
    elif mode == "apk":
        with zipfile.ZipFile(argv[1]) as z:
            names = [n[len("assets/fankit/"):] for n in z.namelist() if n.startswith("assets/fankit/")]
        miss = missing_in(names, expected_app())
        where = Path(argv[1])
    else:
        base = Path(argv[1])
        folder = next((p for p in (base / "_internal" / "fankit", base / "fankit") if p.is_dir()), None)
        names = [str(p.relative_to(folder)).replace("\\", "/") for p in folder.rglob("*") if p.is_file()] \
            if folder else []
        miss = missing_in(names, expected_pc())
        where = base
    if miss:
        print(f"FANKIT MISSING in {where}: {len(miss)} file(s): {', '.join(miss)}\n  -> {HOW}", file=sys.stderr)
        return 1
    print(f"fankit complete in {where}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
