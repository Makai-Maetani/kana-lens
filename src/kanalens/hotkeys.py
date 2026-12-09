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
