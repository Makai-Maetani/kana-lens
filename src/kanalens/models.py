"""Locate / download the offline translation model.

The model is Helsinki-NLP's OPUS-MT ja->en converted to CTranslate2 int8
(see ``tools/convert_model.py``). It is published as a GitHub release asset
by the ``model.yml`` workflow and fetched once on first run.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Callable

from . import _build_info
from .config import Settings, data_dir

MODEL_NAME = "opus-mt-ja-en-int8"
MODEL_TAG = "models-v1"
REQUIRED_FILES = ("model.bin", "source.spm", "target.spm")

Progress = Callable[[float, str], None]


class ModelError(RuntimeError):
    pass


def _ready(d: Path) -> bool:
    return all((d / name).is_file() for name in REQUIRED_FILES)


def bundled_model_dir() -> Path | None:
    """Model shipped next to the executable in release builds (works offline)."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "models" / MODEL_NAME
    return None


def translation_model_dir() -> Path:
    override = os.environ.get("KANALENS_MODEL_DIR")
    if override:
        return Path(override)
    bundled = bundled_model_dir()
    if bundled is not None and _ready(bundled):
        return bundled
    return data_dir() / "models" / MODEL_NAME


def translation_model_ready() -> bool:
    return _ready(translation_model_dir())


def model_url(settings: Settings) -> str:
    if settings.model_url:
        return settings.model_url
    if os.environ.get("KANALENS_MODEL_URL"):
        return os.environ["KANALENS_MODEL_URL"]
    if _build_info.GITHUB_REPO:
        return (f"https://github.com/{_build_info.GITHUB_REPO}/releases/download/"
                f"{MODEL_TAG}/{MODEL_NAME}.zip")
    raise ModelError(
        "No model download URL is configured. Set KANALENS_MODEL_URL, set "
        "'model_url' in settings.json, or run tools/convert_model.py --install."
    )


def _fetch(url: str, dest: Path, progress: Progress | None, label: str) -> str:
    """Stream ``url`` to ``dest``; return the SHA-256 of what was written."""
    req = urllib.request.Request(url, headers={"User-Agent": "kana-lens"})
    sha = hashlib.sha256()
    try:
        with urllib.request.urlopen(req, timeout=30) as resp, open(dest, "wb") as out:
            total = int(resp.headers.get("Content-Length") or 0)
            done = 0
            while chunk := resp.read(1 << 16):
                out.write(chunk)
                sha.update(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done / total, f"{label} {done >> 20}/{total >> 20} MB")
    except (urllib.error.URLError, OSError) as exc:
        raise ModelError(f"Could not download {url}: {exc}") from exc
    return sha.hexdigest()


def _safe_extract(archive: Path, dest: Path) -> None:
    dest_resolved = dest.resolve()
    with zipfile.ZipFile(archive) as zf:
        for member in zf.namelist():
            target = (dest / member).resolve()
            if dest_resolved not in target.parents and target != dest_resolved:
                raise ModelError(f"Unsafe path in model archive: {member}")
        zf.extractall(dest)


def download_translation_model(settings: Settings, progress: Progress | None = None) -> Path:
    """Download + verify + unpack the model. No-op if it is already installed."""
    target = translation_model_dir()
    if translation_model_ready():
        return target
    url = model_url(settings)
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=target.parent) as tmp:
        tmp_dir = Path(tmp)
        archive = tmp_dir / "model.zip"
        digest = _fetch(url, archive, progress, "Downloading translation model")

        # The release also carries "<asset>.sha256"; verify when it is there.
        sidecar = tmp_dir / "model.zip.sha256"
        try:
            _fetch(url + ".sha256", sidecar, None, "checksum")
            expected = sidecar.read_text().split()[0].lower()
            if expected != digest:
                raise ModelError("Checksum mismatch - the download is corrupt.")
        except ModelError as exc:
            if "mismatch" in str(exc):
                raise  # a real failure; a missing checksum file is tolerated

        if progress:
            progress(1.0, "Unpacking model...")
        staging = tmp_dir / "unpacked"
        staging.mkdir()
        _safe_extract(archive, staging)
        missing = [n for n in REQUIRED_FILES if not (staging / n).is_file()]
        if missing:
            raise ModelError(f"Model archive is missing: {', '.join(missing)}")
        if target.exists():
            shutil.rmtree(target)
        shutil.move(str(staging), str(target))
    return target
