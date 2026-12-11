"""Paths and user settings."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path

APP_NAME = "kana-lens"


def config_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / APP_NAME


def data_dir() -> Path:
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / APP_NAME


@dataclass
class Settings:
    # pynput syntax. Ctrl+Alt+T is taken by Ubuntu's terminal, so use J.
    hotkey: str = "<ctrl>+<alt>+j"
    dialogue_mode: bool = False      # join OCR lines into one sentence
    show_popup: bool = True          # result bubble next to the selection
    popup_seconds: int = 12
    min_score: float = 0.4           # drop OCR lines below this confidence
    keep_on_top: bool = False        # off by default: behave like a normal window
    ipc_port: int = 47653
    minimize_after_capture: bool = False  # keep the window in the taskbar instead of re-showing it
    capture_timeout: int = 60        # seconds before the capture overlay closes itself
    save_history: bool = True
    history_limit: int = 200
    window_geometry: str = ""        # remembered position, e.g. 560x520+1920+80
    model_url: str = ""              # override the translation-model download

    @classmethod
    def load(cls) -> "Settings":
        path = config_dir() / "settings.json"
        s = cls()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return s
        if not isinstance(raw, dict):
            return s
        known = {f.name for f in fields(cls)}
        for key, value in raw.items():
            if key in known and isinstance(value, type(getattr(s, key))):
                setattr(s, key, value)
        return s

    def save(self) -> None:
        path = config_dir() / "settings.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
