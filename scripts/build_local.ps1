# Build a standalone Windows folder (app + bundled model). Run from PowerShell:
#   powershell -ExecutionPolicy Bypass -File scripts\build_local.ps1
$ErrorActionPreference = "Stop"
Set-Location (Join-Path $PSScriptRoot "..")
python -m venv .venv-build
. .\.venv-build\Scripts\Activate.ps1
pip install -q --upgrade pip
pip install -q -r requirements.txt pyinstaller
pip install -q torch --index-url https://download.pytorch.org/whl/cpu
pip install -q transformers sentencepiece
python tools\convert_model.py --out model-out
pyinstaller packaging\kanalens.spec --noconfirm
New-Item -ItemType Directory -Force dist\KanaLens\models\opus-mt-ja-en-int8 | Out-Null
Copy-Item model-out\opus-mt-ja-en-int8\* dist\KanaLens\models\opus-mt-ja-en-int8\
Compress-Archive -Path dist\KanaLens -DestinationPath KanaLens-windows-x64.zip -Force
Write-Host "Done. Run: dist\KanaLens\KanaLens.exe"
