"""Grab a screenshot of the primary screen.

* Windows / X11:  ``mss`` (fast, no external tools).
* Wayland: the compositor blocks direct capture, so shell out to a screenshot
  tool (gnome-screenshot, grim, spectacle) and fall back to ``mss``.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


class CaptureError(RuntimeError):
    pass


@dataclass
class Shot:
    image: Image.Image
    left: int = 0
    top: int = 0
    # True: image pixels map 1:1 onto screen pixels starting at (left, top)
    # (the mss path, all monitors). False: unknown layout (Wayland tools).
    exact: bool = False


def virtual_screen() -> tuple[int, int, int, int] | None:
    """(left, top, width, height) of all monitors together, if we can tell."""
    try:
        import mss

        with mss.mss() as sct:
            m = sct.monitors[0]
            return m["left"], m["top"], m["width"], m["height"]
    except Exception:
        return None


def _is_wayland() -> bool:
    return sys.platform.startswith("linux") and (
        os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"
        or bool(os.environ.get("WAYLAND_DISPLAY"))
    )


_TOOLS = (
    ("gnome-screenshot", lambda p: ["gnome-screenshot", "-f", p]),
    ("grim", lambda p: ["grim", p]),
    ("spectacle", lambda p: ["spectacle", "-b", "-n", "-f", "-o", p]),
)


def _grab_with_tool() -> Image.Image | None:
    for name, build in _TOOLS:
        if not shutil.which(name):
            continue
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "shot.png"
            try:
                subprocess.run(build(str(path)), check=True, timeout=10,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if path.is_file():
                    return Image.open(path).convert("RGB")
            except (subprocess.SubprocessError, OSError):
                continue
    return None


def _grab_mss() -> Shot:
    import mss

    with mss.mss() as sct:
        monitor = sct.monitors[0]  # every monitor, so you can drag on any of them
        shot = sct.grab(monitor)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        return Shot(img, monitor["left"], monitor["top"], exact=True)


def _looks_blank(img: Image.Image) -> bool:
    small = img.resize((64, 36))
    return small.getextrema() == ((0, 0), (0, 0), (0, 0)) or max(
        hi for _, hi in small.getextrema()) < 4


def grab_screen() -> Shot:
    if _is_wayland():
        img = _grab_with_tool()
        if img is not None:
            return Shot(img)
    try:
        shot = _grab_mss()
    except Exception as exc:  # mss raises ScreenShotError and X errors
        raise CaptureError(f"Screen capture failed: {exc}") from exc
    if _looks_blank(shot.image):
        hint = ("On Wayland install gnome-screenshot (or grim / spectacle), "
                "or log in with an X11 session. " if _is_wayland() else
                "Exclusive-fullscreen games can capture black - switch the game "
                "to borderless/windowed. ")
        raise CaptureError("The screenshot came out black. " + hint)
    return shot
