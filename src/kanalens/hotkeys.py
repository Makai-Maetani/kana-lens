"""Global hotkey via pynput (Windows and X11).

On Wayland there is no portable global-hotkey API, so ``start`` returns a
helpful message instead and the user binds ``kana-lens --capture`` in their
desktop's keyboard-shortcut settings.
"""
from __future__ import annotations

from typing import Callable


def start(hotkey: str, callback: Callable[[], None]):
    """Start listening. Returns (listener_or_None, error_message_or_None)."""
    try:
        from pynput import keyboard

        listener = keyboard.GlobalHotKeys({hotkey: callback})
        listener.daemon = True
        listener.start()
        return listener, None
    except Exception as exc:  # no X server, bad hotkey string, missing permissions
        return None, (f"Global hotkey unavailable ({exc}). On Wayland, bind "
                      f"'kana-lens --capture' in your desktop's keyboard shortcuts.")


_MODS = {"ctrl": "<ctrl>", "control": "<ctrl>", "alt": "<alt>", "shift": "<shift>",
         "cmd": "<cmd>", "super": "<cmd>", "win": "<cmd>"}


def parse_display(text: str) -> str | None:
    """'Ctrl+Alt+J' -> '<ctrl>+<alt>+j'. None if it is not a usable hotkey."""
    parts = [p.strip().lower() for p in text.split("+") if p.strip()]
    if len(parts) < 1 or len(parts) > 4:
        return None
    out: list[str] = []
    for i, p in enumerate(parts):
        last = i == len(parts) - 1
        if p in _MODS and not last:
            out.append(_MODS[p])
        elif last and p.startswith("f") and p[1:].isdigit() and 1 <= int(p[1:]) <= 24:
            out.append(f"<{p}>")
        elif last and len(p) == 1 and p.isprintable() and p not in _MODS:
            out.append(p)
        else:
            return None
    if len(out) == 1 and not out[0].startswith("<f"):
        return None  # a bare letter would fire while typing
    return "+".join(out)


def to_display(hotkey: str) -> str:
    """'<ctrl>+<alt>+j' -> 'Ctrl+Alt+J'."""
    names = {"<cmd>": "Super"}
    out = []
    for p in hotkey.split("+"):
        if p in names:
            out.append(names[p])
        else:
            p = p.strip("<>")
            out.append(p.upper() if len(p) == 1 or p.startswith("f") else p.capitalize())
    return "+".join(out)
