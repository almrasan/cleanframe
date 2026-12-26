<#
.SYNOPSIS
    Run CleanFrame's automated tests.

.EXAMPLE
    .\scripts\test.ps1            # everything (LaMa model tests skip if the model or RAM is missing)
    .\scripts\test.ps1 -Quick     # skip slow tests, for a fast check while editing
    .\scripts\test.ps1 -Model     # only the real LaMa model tests
    .\scripts\test.ps1 -Watch     # re-run the quick tests whenever a .py file changes
#>
param(
    [switch]$Quick,
    [switch]$Model,
    [switch]$Watch
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
$python = Join-Path $root ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Error "No virtual environment at $python. Create it and run: pip install -r requirements.txt"
}

$results = Join-Path $root "test-results"
New-Item -ItemType Directory -Force $results | Out-Null

function Invoke-Tests([string[]]$extra) {
    $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
    $pytestArgs = @("-m", "pytest", "-rs", "--junitxml", (Join-Path $results "junit-$stamp.xml")) + $extra
    Push-Location $root
    try {
        & $python @pytestArgs | Out-Host
        $code = $LASTEXITCODE
    } finally {
        Pop-Location
    }
    if ($code -eq 0) { Write-Host "`nAll tests passed." -ForegroundColor Green }
    else { Write-Host "`nTests failed (exit code $code). Report: $results" -ForegroundColor Red }
    return $code
}

$selection = @()
if ($Model) { $selection = @("-m", "model") }
elseif ($Quick -or $Watch) { $selection = @("-m", "not slow") }

if (-not $Watch) {
    exit (Invoke-Tests $selection)
}

# Watch mode: poll for changed .py files and re-run.
Write-Host "Watching cleanframe\ and tests\ for changes. Ctrl+C to stop." -ForegroundColor Cyan
$last = $null
while ($true) {
    $latest = Get-ChildItem -Path (Join-Path $root "cleanframe"), (Join-Path $root "tests") -Recurse -Filter *.py |
        Measure-Object -Property LastWriteTime -Maximum | Select-Object -ExpandProperty Maximum
    if ($latest -ne $last) {
        $last = $latest
        Clear-Host
        Write-Host ("Run at {0:HH:mm:ss}" -f (Get-Date)) -ForegroundColor Cyan
        Invoke-Tests $selection | Out-Null
    }
    Start-Sleep -Seconds 2
}
