"""Opt-in self-update. Talks to GitHub ONLY when the user asks it to.

Release builds are PyInstaller one-folder apps. Our own code lives inside the
launcher executable (plus a few data files), so a normal update only needs a
small ``KanaLens-<platform>-update.zip`` asset instead of the full ~250 MB
download. If a release has no such asset, the user is pointed at the full
download instead.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import sys
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import __version__, _build_info

Progress = Callable[[str], None]
API = "https://api.github.com/repos/{repo}/releases?per_page=20"
ALLOWED_PREFIX = "https://github.com/"


class UpdateError(RuntimeError):
    pass


@dataclass
class ReleaseInfo:
    version: str
    notes: str
    page: str
    asset_url: str | None
    sha_url: str | None


def platform_tag() -> str:
    return "windows-x64" if sys.platform == "win32" else "linux-x86_64"


def parse_version(text: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", text.split("-")[0])
    return tuple(int(n) for n in nums[:4]) or (0,)


def is_newer(remote: str, local: str = __version__) -> bool:
    return parse_version(remote) > parse_version(local)


def app_dir() -> Path | None:
    """Folder holding the executable in a packaged build, else None."""
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else None


def default_repo() -> str:
    return _build_info.GITHUB_REPO


def _get_json(url: str):
    req = urllib.request.Request(url, headers={
        "User-Agent": "kana-lens", "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError("No releases found for that repository.") from exc
        raise UpdateError(f"GitHub answered {exc.code}.") from exc
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise UpdateError(f"Could not reach GitHub: {exc}") from exc


def check_latest(repo: str) -> ReleaseInfo:
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo or ""):
        raise UpdateError("Set the GitHub repository (owner/name) first.")
    releases = _get_json(API.format(repo=repo))
    # Only real app releases count. The "models-v1" release (translation model),
    # drafts and pre-releases must never be offered as an app update.
    versions = [r for r in releases if isinstance(r, dict)
                and not r.get("draft") and not r.get("prerelease")
                and re.fullmatch(r"v?\d+(\.\d+){0,3}", str(r.get("tag_name", "")))]
    if not versions:
        raise UpdateError("No app releases found for that repository.")
    data = max(versions, key=lambda r: parse_version(r["tag_name"]))
    wanted = f"KanaLens-{platform_tag()}-update.zip"
    assets = {a.get("name"): a.get("browser_download_url") for a in data.get("assets", [])}
    return ReleaseInfo(
        version=str(data["tag_name"]).lstrip("v"),
        notes=str(data.get("body") or "").strip(),
        page=str(data.get("html_url", "")),
        asset_url=assets.get(wanted),
        sha_url=assets.get(wanted + ".sha256"),
    )


def _download(url: str, dest: Path, progress: Progress | None) -> str:
    if not url.startswith(ALLOWED_PREFIX):
        raise UpdateError("Refusing to download from a non-GitHub address.")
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
                    progress(f"Downloading update... {done >> 20}/{total >> 20} MB")
    except (urllib.error.URLError, OSError) as exc:
        raise UpdateError(f"Download failed: {exc}") from exc
    return sha.hexdigest()


def _allowed(member: str, exe_name: str) -> bool:
    parts = Path(member).parts
    return bool(parts) and ".." not in parts and not Path(member).is_absolute() and (
        member == exe_name or (len(parts) > 2 and parts[0] == "_internal" and parts[1] == "kanalens"))


def apply_zip(archive: Path, target: Path, exe_name: str) -> list[str]:
    """Copy the update's files over ``target``. Returns the files replaced."""
    replaced: list[str] = []
    with zipfile.ZipFile(archive) as zf:
        members = [m for m in zf.namelist() if not m.endswith("/")]
        bad = [m for m in members if not _allowed(m, exe_name)]
        if bad:
            raise UpdateError(f"Update contains unexpected files: {bad[0]}")
        if exe_name not in members:
            raise UpdateError("Update does not contain the application executable.")
        for member in members:
            dest = target / member
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(dest.name + ".new")
            tmp.write_bytes(zf.read(member))
            if member == exe_name:
                tmp.chmod(tmp.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
            try:
                os.replace(tmp, dest)           # Linux: fine even while running
            except PermissionError:             # Windows: a running .exe cannot be overwritten...
                old = dest.with_name(dest.name + ".old")
                if old.exists():
                    old.unlink()
                os.replace(dest, old)           # ...but it can be renamed
                os.replace(tmp, dest)
            replaced.append(member)
    return replaced


def install(info: ReleaseInfo, progress: Progress | None = None) -> list[str]:
    target = app_dir()
    if target is None:
        raise UpdateError("Self-update only works in the packaged app.")
    if not info.asset_url:
        raise UpdateError("This release has no small update file - use the full download.")
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "update.zip"
        digest = _download(info.asset_url, archive, progress)
        if info.sha_url:
            side = Path(tmp) / "update.sha256"
            _download(info.sha_url, side, None)
            if side.read_text().split()[0].lower() != digest:
                raise UpdateError("Checksum mismatch - update was not installed.")
        if progress:
            progress("Installing...")
        return apply_zip(archive, target, Path(sys.executable).name)


def cleanup_old() -> None:
    """Delete leftovers from a previous Windows update (called at startup)."""
    target = app_dir()
    if target is None:
        return
    for pattern in ("*.old", "*.new"):
        for f in target.glob(pattern):
            try:
                f.unlink()
            except OSError:
                pass
