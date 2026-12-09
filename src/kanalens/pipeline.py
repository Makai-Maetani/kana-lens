"""Glue: image/text in, (Japanese, English) pairs out."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PIL import Image

from .config import Settings
from .glossary import Glossary
from .models import (Progress, download_translation_model, translation_model_dir,
                     translation_model_ready)
from .ocr import OCREngine, join_lines
from .translate import Translator


@dataclass
class Pair:
    original: str
    translation: str


class Pipeline:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.ocr = OCREngine(settings.min_score)
        self.translator = Translator(translation_model_dir(), Glossary.load())

    def prepare(self, progress: Progress | None = None) -> None:
        """Download the model if needed, then load both engines into memory."""
        if not translation_model_ready():
            download_translation_model(self.settings, progress)
        if progress:
            progress(1.0, "Loading models...")
        self.translator.load()
        self.ocr.load()

    def translate_text(self, text: str, dialogue: bool = False) -> list[Pair]:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if dialogue and lines:
            lines = ["".join(lines)]
        return [Pair(o, t) for o, t in zip(lines, self.translator.translate(lines))]

    def translate_image(self, image: Image.Image, dialogue: bool = False) -> list[Pair]:
        found = self.ocr.read(image)
        if not found:
            return []
        texts = [join_lines(found)] if dialogue else [l.text for l in found]
        return [Pair(o, t) for o, t in zip(texts, self.translator.translate(texts))]
