"""History and pinned translations, stored as one small JSON file.

Plain JSON in the user's data folder: no database, no extra dependency.
Everything stays on the machine.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

from .config import data_dir


@dataclass
class Entry:
    id: str
    jp: str
    en: str
    ts: float
    edited: bool = False


def _new_id() -> str:
    return uuid.uuid4().hex[:12]


class Library:
    def __init__(self, path: Path | None = None, limit: int = 200):
        self.path = path or (data_dir() / "library.json")
        self.limit = limit
        self.history: list[Entry] = []   # newest first
        self.pinned: list[Entry] = []    # newest first
        self.load()

    # ---- persistence ----
    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            self.history = [Entry(**e) for e in raw.get("history", [])]
            self.pinned = [Entry(**e) for e in raw.get("pinned", [])]
        except (OSError, ValueError, TypeError):
            self.history, self.pinned = [], []

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(
                {"history": [asdict(e) for e in self.history],
                 "pinned": [asdict(e) for e in self.pinned]},
                ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(tmp, self.path)  # atomic: never leaves a half-written file
        except OSError:
            pass

    # ---- history ----
    def add_history(self, pairs: Iterable[tuple[str, str]]) -> None:
        now = time.time()
        for jp, en in pairs:
            if not jp.strip():
                continue
            if self.history and (self.history[0].jp, self.history[0].en) == (jp, en):
                continue  # same capture twice in a row
            self.history.insert(0, Entry(_new_id(), jp, en, now))
        del self.history[self.limit:]
        self.save()

    def clear_history(self) -> None:
        self.history.clear()
        self.save()

    def trim(self, limit: int) -> None:
        self.limit = max(10, limit)
        del self.history[self.limit:]
        self.save()

    # ---- pins ----
    def pin(self, entry: Entry) -> Entry | None:
        """Copy an entry into the pinned list. None if it is already pinned."""
        if any((p.jp, p.en) == (entry.jp, entry.en) for p in self.pinned):
            return None
        copy = Entry(_new_id(), entry.jp, entry.en, time.time(), entry.edited)
        self.pinned.insert(0, copy)
        self.save()
        return copy

    def unpin(self, entry_id: str) -> None:
        self.pinned = [p for p in self.pinned if p.id != entry_id]
        self.save()

    # ---- shared ----
    def find(self, entry_id: str) -> Entry | None:
        for e in self.pinned + self.history:
            if e.id == entry_id:
                return e
        return None

    def edit(self, entry_id: str, new_en: str) -> bool:
        e = self.find(entry_id)
        if e is None:
            return False
        e.en = new_en.strip()
        e.edited = True
        self.save()
        return True

    def delete_history(self, entry_id: str) -> None:
        self.history = [h for h in self.history if h.id != entry_id]
        self.save()
