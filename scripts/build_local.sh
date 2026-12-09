#!/usr/bin/env bash
# Build a standalone Linux folder (app + bundled model) on this machine.
# Result: dist/KanaLens/  and  KanaLens-linux-x86_64.tar.gz
set -euo pipefail
cd "$(dirname "$0")/.."
python3 -m venv .venv-build
source .venv-build/bin/activate
pip install -q --upgrade pip
pip install -q -r requirements.txt pyinstaller
pip install -q torch --index-url https://download.pytorch.org/whl/cpu
pip install -q transformers sentencepiece
python tools/convert_model.py --out model-out
pyinstaller packaging/kanalens.spec --noconfirm
mkdir -p dist/KanaLens/models/opus-mt-ja-en-int8
cp model-out/opus-mt-ja-en-int8/* dist/KanaLens/models/opus-mt-ja-en-int8/
tar -czf KanaLens-linux-x86_64.tar.gz -C dist KanaLens
echo "Done. Run: dist/KanaLens/KanaLens"
