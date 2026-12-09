"""Offline Japanese -> English translation.

Pipeline per string:  glossary exact match  ->  (otherwise) OPUS-MT on
CTranslate2 int8 with SentencePiece tokenisation. No PyTorch, no
transformers - just ``ctranslate2`` and ``sentencepiece`` at runtime.
"""
from __future__ import annotations

import os
from pathlib import Path

from .glossary import Glossary


class Translator:
    def __init__(self, model_dir: Path, glossary: Glossary | None = None):
        self.model_dir = Path(model_dir)
        self.glossary = glossary or Glossary()
        self._ct = None
        self._src = None
        self._tgt = None

    def load(self) -> None:
        if self._ct is not None:
            return
        import ctranslate2
        import sentencepiece as spm

        threads = max(1, (os.cpu_count() or 4) // 2)
        self._ct = ctranslate2.Translator(
            str(self.model_dir), device="cpu", compute_type="int8",
            inter_threads=1, intra_threads=threads,
        )
        self._src = spm.SentencePieceProcessor(model_file=str(self.model_dir / "source.spm"))
        self._tgt = spm.SentencePieceProcessor(model_file=str(self.model_dir / "target.spm"))

    def translate(self, texts: list[str]) -> list[str]:
        """Translate each string independently; order is preserved."""
        out: list[str | None] = [None] * len(texts)
        pending: list[tuple[int, str]] = []
        for i, text in enumerate(texts):
            hit = self.glossary.lookup(text)
            if hit is not None:
                out[i] = hit
            elif text.strip():
                pending.append((i, text.strip()))
            else:
                out[i] = ""
        if pending:
            self.load()
            batches = [self._src.encode(t, out_type=str) + ["</s>"] for _, t in pending]
            results = self._ct.translate_batch(
                batches, beam_size=4, max_decoding_length=256, repetition_penalty=1.1,
            )
            for (i, _), res in zip(pending, results):
                pieces = [p for p in res.hypotheses[0] if p not in ("</s>", "<pad>")]
                out[i] = self._tgt.decode_pieces(pieces).strip()
        return [o or "" for o in out]
