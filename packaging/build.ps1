# Builds dist\CleanFrame\CleanFrame.exe and a zip for GitHub releases.
# Usage (from the repository root):
#   powershell -ExecutionPolicy Bypass -File packaging\build.ps1 [-WithAI] [-SkipTests]
param([switch]$WithAI, [switch]$SkipTests)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) { throw "Virtual environment not found. See INSTALL.md." }

& $py -m pip install --quiet "pyinstaller>=6.6"
if ($LASTEXITCODE -ne 0) { throw "pip install pyinstaller failed" }

if (-not $SkipTests) {
    & $py -m pytest
    if ($LASTEXITCODE -ne 0) { throw "Tests failed - not building." }
}

& $py packaging\make_icon.py
if ($LASTEXITCODE -ne 0) { throw "Icon generation failed" }

if ($WithAI) { $env:CLEANFRAME_WITH_AI = "1" } else { Remove-Item Env:CLEANFRAME_WITH_AI -ErrorAction SilentlyContinue }
& $py -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\cleanframe.spec
if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed" }

$version = (& $py -c "import cleanframe; print(cleanframe.__version__)").Trim()
$zip = "dist\CleanFrame-$version-win64.zip"
if (Test-Path $zip) { Remove-Item $zip }
Compress-Archive -Path dist\CleanFrame\* -DestinationPath $zip
$hash = (Get-FileHash $zip -Algorithm SHA256).Hash
"$hash  $(Split-Path $zip -Leaf)" | Set-Content "$zip.sha256" -Encoding ascii
Write-Host "Built $zip"
Write-Host "SHA256 $hash"
