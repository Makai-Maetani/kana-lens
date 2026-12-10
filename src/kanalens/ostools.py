"""Opening folders and links from a packaged app, reliably.

Two traps this module exists for:
  * PyInstaller on Linux points LD_LIBRARY_PATH at the app's own libraries. Any
    program we launch (xdg-open, a file manager, a browser) inherits that and can
    crash or silently do nothing, so child processes get the original value back.
  * Failures here used to be silent. Every function reports what happened.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path


def clean_env() -> dict[str, str]:
    """Environment for child processes, with PyInstaller's library overrides undone."""
    env = dict(os.environ)
    for key in ("LD_LIBRARY_PATH", "DYLD_LIBRARY_PATH"):
        orig = env.get(key + "_ORIG")
        if orig is not None:
            env[key] = orig
        else:
            env.pop(key, None)
    return env


_LINUX_OPENERS = (["xdg-open"], ["gio", "open"], ["nautilus"], ["dolphin"], ["thunar"],
                  ["nemo"], ["caja"], ["pcmanfm"])


def _run_opener(cmd: list[str]) -> bool:
    try:
        proc = subprocess.Popen(cmd, env=clean_env(), stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    except OSError:
        return False
    try:
        return proc.wait(timeout=2.0) == 0
    except subprocess.TimeoutExpired:
        return True          # still running: it is the file manager / browser itself


def open_target(target: str) -> tuple[bool, str]:
    """Open a folder path or URL with the desktop's default program.

    Returns (ok, detail). ``detail`` names the program that worked, or why nothing did.
    """
    if sys.platform == "win32":
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return True, "Windows shell"
        except OSError as exc:
            try:
                subprocess.Popen(["explorer", target])
                return True, "explorer"
            except OSError:
                return False, f"Windows could not open it ({exc})"
    if sys.platform == "darwin":
        return (True, "open") if _run_opener(["open", target]) else (False, "open failed")
    tried = []
    for opener in _LINUX_OPENERS:
        if shutil.which(opener[0]) is None:
            continue
        tried.append(opener[0])
        if _run_opener(opener + [target]):
            return True, opener[0]
    if tried:
        return False, f"none of these worked: {', '.join(tried)}"
    return False, "no file manager or xdg-open was found"


def open_folder(path: Path) -> tuple[bool, str]:
    path.mkdir(parents=True, exist_ok=True)
    return open_target(str(path))
