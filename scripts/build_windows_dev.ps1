# Build and test Kana Lens Lite (the Windows edition) on THIS PC, with no GitHub round trip.
#
#   powershell -ExecutionPolicy Bypass -File scripts\build_windows_dev.ps1
#   powershell -ExecutionPolicy Bypass -File scripts\build_windows_dev.ps1 -SimulateDownload
#
# Needs Python 3.11 (winget install Python.Python.3.11).
# Result: dist\KanaLensLite\KanaLensLite.exe
# -SimulateDownload stamps every file with the "downloaded from the internet" mark first,
# which is what a copy from GitHub looks like.
param([switch]$SimulateDownload)
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")

$pyArgs = @()
if (Get-Command py -ErrorAction SilentlyContinue) { $py = "py"; $pyArgs = @("-3.11") } else { $py = "python" }
& $py @pyArgs -m venv .venv-lite
. .\.venv-lite\Scripts\Activate.ps1
python -m pip install -q --upgrade pip
pip install -q -r requirements-lite.txt pyinstaller pefile

Write-Host "== Building..."
pyinstaller packaging\kanalens-lite.spec --noconfirm | Out-Null

Write-Host "== Adding the Visual C++ runtime..."
foreach ($n in "msvcp140","msvcp140_1","msvcp140_2","vcruntime140","vcruntime140_1","vcomp140","concrt140") {
    $src = Join-Path $env:SystemRoot "System32\$n.dll"
    if (Test-Path $src) { Copy-Item $src dist\KanaLensLite\_internal -Force }
}

Write-Host "== Adding the translation model (downloaded once, cached in model-cache\)..."
New-Item -ItemType Directory -Force model-cache | Out-Null
$zip = "model-cache\opus-mt-ja-en-int8.zip"
if (-not (Test-Path $zip)) {
    Invoke-WebRequest -UseBasicParsing `
        "https://github.com/Makai-Maetani/kana-lens/releases/download/models-v1/opus-mt-ja-en-int8.zip" -OutFile $zip
}
$dest = "dist\KanaLensLite\models\opus-mt-ja-en-int8"
New-Item -ItemType Directory -Force $dest | Out-Null
Expand-Archive $zip -DestinationPath $dest -Force

Write-Host "== Checking DLL dependencies..."
python scripts\check_windows_deps.py dist\KanaLensLite

$dir = (Resolve-Path dist\KanaLensLite).Path
if ($SimulateDownload) {
    Write-Host "== Stamping every file as 'downloaded from the internet'..."
    # (not the .exe itself: a marked .exe pops up a "Do you want to run this file?" dialog)
    Get-ChildItem $dir -Recurse -File | Where-Object { $_.Extension -ne ".exe" } | ForEach-Object {
        Set-Content -Path $_.FullName -Stream Zone.Identifier -Value "[ZoneTransfer]`r`nZoneId=3"
    }
}

Write-Host "== Self-test (translates real sentences)..."
$p = Start-Process -FilePath "$dir\KanaLensLite.exe" -ArgumentList "--selftest" -WorkingDirectory $dir -PassThru
$null = $p.Handle
if (-not $p.WaitForExit(180000)) { $p.Kill(); throw "Self-test timed out: the app hung" }
Get-Content "$dir\selftest.log"
if ($p.ExitCode -eq 0) { Write-Host "`nREADY: $dir\KanaLensLite.exe" } else { Write-Host "`nSELF-TEST FAILED - send me the text above." }
