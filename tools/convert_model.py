#!/usr/bin/env python3
"""Convert Helsinki-NLP/opus-mt-ja-en to a CTranslate2 int8 model and zip it.

This is a *build-time* tool: it needs PyTorch + transformers, which the app
itself never does. Run it once (or let the ``model.yml`` GitHub workflow do it)
and publish the resulting zip as a release asset.

    pip install torch transformers sentencepiece ctranslate2 --extra-index-url https://download.pytorch.org/whl/cpu
    python tools/convert_model.py --out model-out            # build the zip
    python tools/convert_model.py --out model-out --install  # ...and install locally
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sys
import zipfile
from pathlib import Path

HF_MODEL = "Helsinki-NLP/opus-mt-ja-en"
NAME = "opus-mt-ja-en-int8"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("model-out"))
    ap.add_argument("--install", action="store_true",
                    help="also copy the model into the app's data directory")
    args = ap.parse_args()

    from ctranslate2.converters import TransformersConverter

    model_dir = args.out / NAME
    if model_dir.exists():
        shutil.rmtree(model_dir)
    args.out.mkdir(parents=True, exist_ok=True)

    print(f"Converting {HF_MODEL} -> {model_dir} (int8)...")
    TransformersConverter(HF_MODEL, copy_files=["source.spm", "target.spm"]).convert(
        str(model_dir), quantization="int8", force=True)

    needed = ("model.bin", "source.spm", "target.spm")
    missing = [n for n in needed if not (model_dir / n).is_file()]
    if missing:
        print(f"error: conversion output is missing {missing}", file=sys.stderr)
        return 1
    (model_dir / "model_info.json").write_text(json.dumps(
        {"source": HF_MODEL, "quantization": "int8", "format": "ctranslate2"}, indent=2))

    archive = args.out / f"{NAME}.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for f in sorted(model_dir.iterdir()):
            zf.write(f, f.name)  # flat layout: the app unpacks straight into its model dir
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (args.out / f"{NAME}.zip.sha256").write_text(f"{digest}  {archive.name}\n")
    print(f"Wrote {archive} ({archive.stat().st_size >> 20} MB)  sha256={digest[:16]}...")

    if args.install:
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
        from kanalens.models import translation_model_dir

        dest = translation_model_dir()
        if dest.exists():
            shutil.rmtree(dest)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(model_dir, dest)
        print(f"Installed to {dest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
