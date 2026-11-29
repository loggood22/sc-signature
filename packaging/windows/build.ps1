# Build the Windows client and its installer. Everything goes to the build disk ($Work), nothing to C:.
# Runs below normal priority (the owner may be playing). Usage, from the sc-signature folder:
#   powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1 -Work D:\SCSignature-build
param(
    [string]$Work = "D:\SCSignature-build",
    [string]$Python = "3.13",
    [string]$Iscc = "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe"
)
$ErrorActionPreference = "Stop"
(Get-Process -Id $PID).PriorityClass = "BelowNormal"       # children inherit it
$Root = (Resolve-Path "$PSScriptRoot\..\..").Path
New-Item -ItemType Directory -Force -Path "$Work\tmp", "$Work\out" | Out-Null
$env:TEMP = "$Work\tmp"; $env:TMP = "$Work\tmp"
$env:PIP_CACHE_DIR = "$Work\pip-cache"
$env:PYINSTALLER_CONFIG_DIR = "$Work\pyi-config"
$env:SCSIG_BUILD = $Work
$env:PYTHONDONTWRITEBYTECODE = "1"

$venv = "$Work\venv"
if (-not (Test-Path "$venv\Scripts\python.exe")) { & py "-$Python" -m venv $venv }
$py = "$venv\Scripts\python.exe"
& $py -m pip install -q --disable-pip-version-check -r "$Root\requirements.txt" "pyinstaller>=6.10,<7"
if ($LASTEXITCODE) { throw "pip failed" }

Push-Location $Root
try {
    $version = (& $py -c "import sc_signature; print(sc_signature.__version__)").Trim()
    Copy-Item -Force packaging\windows\scsig.ico "$Work\scsig.ico"   # drawn by tools/icon/export.py, per-size art for 16..256
    $v = ($version.Split('.') + @('0','0','0'))[0..3] -join ','
    @"
VSVersionInfo(
  ffi=FixedFileInfo(filevers=($v), prodvers=($v), mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[StringFileInfo([StringTable('040904B0', [
    StringStruct('CompanyName', 'SC Signature (community fan project)'),
    StringStruct('FileDescription', 'SC Signature - Star Citizen companion (screen + telemetry reader)'),
    StringStruct('FileVersion', '$version'),
    StringStruct('InternalName', 'SCSignature'),
    StringStruct('LegalCopyright', 'Fan project. Star Citizen is a trademark of Cloud Imperium Rights LLC.'),
    StringStruct('OriginalFilename', 'SCSignature.exe'),
    StringStruct('ProductName', 'SC Signature'),
    StringStruct('ProductVersion', '$version')])]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])]
)
"@ | Set-Content -Encoding UTF8 "$Work\version_info.txt"
    # The Fankit is not in git (README "Fankit"): no badge / notices = no build.
    & $py tools\check_fankit.py source $Root
    if ($LASTEXITCODE) { throw "Fankit missing: copy ios\FankitBundle\fankit into $Root (tools\check_fankit.py)" }
    & $py -m PyInstaller --noconfirm --clean --log-level WARN --distpath "$Work\dist" --workpath "$Work\pyi-work" packaging\windows\SCSignature.spec
    if ($LASTEXITCODE) { throw "PyInstaller failed" }
    & $py tools\check_fankit.py dist "$Work\dist\SCSignature"
    if ($LASTEXITCODE) { throw "Fankit missing in the built program folder" }
    Copy-Item -Force shared\signatures.csv "$Work\dist\SCSignature\signatures.csv"   # editable copy next to the exe, as before
    & $Iscc /Q "/DAppVersion=$version" "/DSourceDir=$Work\dist\SCSignature" "/DIconFile=$Work\scsig.ico" "/O$Work\out" packaging\windows\SCSignature.iss
    if ($LASTEXITCODE) { throw "Inno Setup failed" }
    Get-FileHash "$Work\out\SCSignature-Setup-$version.exe" -Algorithm SHA256 | Format-List
} finally { Pop-Location }
