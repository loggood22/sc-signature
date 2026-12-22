# PyInstaller spec for the Windows client: ONE FOLDER, no UPX, version resource, no console.
#
# Why one folder (not --onefile): a onefile exe unpacks itself into %TEMP% and starts from there on
# every launch - the pattern antivirus heuristics flag most. One folder starts the real exe in place,
# is faster to start, and the installer (SCSignature.iss) ships it as one setup file anyway.
# Why no UPX: packed executables are flagged far more often and gain nothing here.
#
# Build: packaging/windows/build.ps1 (it passes --distpath/--workpath on the build disk).
import os
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent.parent          # .../sc-signature
SC = ROOT / "sc_signature"
WORK = Path(os.environ.get("SCSIG_BUILD", ROOT / "build"))

datas = [(str(ROOT / "shared" / "signatures.csv"), "shared")]
datas += [(str(p), "sc_signature") for p in sorted(SC.glob("*.npz")) + sorted(SC.glob("*.json"))]
datas += [(str(ROOT / "shared" / "themes.json"), "shared")]
# Both canonical SCMDB channels, including provenance; preserve their subdirectories.
datas += [(str(p), str(p.parent.relative_to(ROOT)))
          for p in sorted((ROOT / "shared" / "scmdb").rglob("*")) if p.is_file()]
datas += [(str(p), "sc_signature/icons") for p in sorted((SC / "icons").glob("tray-*.png")) + [SC / "icons" / "scsig.ico"]]
datas += [(str(ROOT / "ios" / "SCSignature" / "Fonts" / n), "shared/fonts")
          for n in ("Quicksand-Variable.ttf", "OFL-Quicksand.txt")]
datas += [(str(ROOT / "tools" / "fonts" / n), "shared/fonts")
          for n in ("Roboto-Android.ttf", "APACHE-2.0-Roboto.txt", "NOTICE-Roboto.txt",
                    "Nunito-Variable.ttf", "OFL-nunito.txt")]
datas += [(str(ROOT / "docs" / n), "docs") for n in ("PRIVACY.md", "DISCLAIMER.md")]
datas += [(str(ROOT / ".github" / "SECURITY.md"), "docs")]

kit = ROOT / "ios" / "FankitBundle" / "fankit"
if (kit / "made-by-the-community.png").is_file():
    datas.append((str(kit / "made-by-the-community.png"), "fankit"))
    datas.extend((str(notice), "fankit") for notice in kit.glob("*.pdf"))

hidden = (["PIL.ImageTk"] + collect_submodules("zeroconf") + collect_submodules("winrt") +
          ["pystray._win32", "sc.game.telemetry.v1.api_pb2", "sc.game.telemetry.v1.api_pb2_grpc",
           "sc.game.telemetry.v1.types_pb2", "sc_signature.setupui", "sc_signature.gamesetup", "sc_signature.netguard"])

a = Analysis(
    [str(ROOT / "packaging" / "windows" / "entry.py")],
    pathex=[str(ROOT), str(SC / "gen")],
    datas=datas,
    hiddenimports=hidden,
    excludes=["pytest", "_pytest", "IPython", "matplotlib", "pandas", "scipy", "tkinter.test", "unittest",
              "pydoc", "test", "lib2to3", "grpc_tools", "Vision", "objc"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="SCSignature",
    console=False,
    upx=False,
    icon=str(WORK / "scsig.ico") if (WORK / "scsig.ico").exists() else None,
    version=str(WORK / "version_info.txt") if (WORK / "version_info.txt").exists() else None,
)
coll = COLLECT(exe, a.binaries, a.datas, upx=False, name="SCSignature")
