"""Exact-match glossary for short UI strings.

General-purpose MT is poor at one-word menu labels, so common game/menu
terms are looked up first and only unknown text goes to the neural model.
Users can extend it with ``glossary.user.json`` in the config directory
(same format as ``data/glossary.json``).
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from .config import config_dir

_STRIP = re.compile(r"[\s\u3000「」『』【】\[\]()（）<>＜＞▶▷◀◁►◄・:：…\.。、,]+")
_LABEL_VALUE = re.compile(r"^(?P<label>\D+?)\s*(?P<value>\d+(?:\.\d+)?\s*[%x×]?)$")


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).casefold()
    return _STRIP.sub("", text)


class Glossary:
    def __init__(self, entries: dict[str, str] | None = None,
                 corrections_path: Path | None = None):
        self._map: dict[str, str] = {}
        # Corrections are the user's own fixes ("ロビー" -> "Lobby"); they beat the
        # built-in glossary and the neural model.
        self._fixes: dict[str, str] = {}
        self._fixes_path = corrections_path
        for jp, en in (entries or {}).items():
            self._map[normalize(jp)] = en

    @classmethod
    def load(cls) -> "Glossary":
        g = cls(corrections_path=config_dir() / "corrections.json")
        paths = [
            Path(__file__).parent / "data" / "glossary.json",
            config_dir() / "glossary.user.json",
        ]
        for path in paths:
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for section, items in data.items():
                if section.startswith("_") or not isinstance(items, dict):
                    continue
                for jp, en in items.items():
                    g._map[normalize(jp)] = en
        try:
            fixes = json.loads(g._fixes_path.read_text(encoding="utf-8"))
            g._fixes = {normalize(k): v for k, v in fixes.items() if isinstance(v, str)}
        except (OSError, ValueError, AttributeError):
            pass
        return g

    def add_correction(self, jp: str, en: str) -> None:
        """Remember the user's preferred English for this exact Japanese text."""
        self._fixes[normalize(jp)] = en
        if self._fixes_path is None:
            return
        try:
            existing = {}
            try:
                existing = json.loads(self._fixes_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
            existing[jp] = en
            self._fixes_path.parent.mkdir(parents=True, exist_ok=True)
            self._fixes_path.write_text(
                json.dumps(existing, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    def _get(self, key: str) -> str | None:
        return self._fixes.get(key) or self._map.get(key)

    def __len__(self) -> int:
        return len(self._map)

    def lookup(self, text: str) -> str | None:
        """Return the English term, or None if the text is not a known label.

        Also handles "label + number" rows such as 音量 80 or 明るさ 50%.
        """
        key = normalize(text)
        if not key:
            return None
        hit = self._get(key)
        if hit is not None:
            return hit
        m = _LABEL_VALUE.match(unicodedata.normalize("NFKC", text).strip())
        if m:
            label = self._get(normalize(m.group("label")))
            if label is not None:
                return f"{label} {m.group('value').strip()}"
        return None
