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
        self.tokenizer = ""      # "native" or "pure", for the self-test and status

    def load(self) -> None:
        if self._ct is not None:
            return
        import ctranslate2

        threads = max(1, (os.cpu_count() or 4) // 2)
        self._ct = ctranslate2.Translator(
            str(self.model_dir), device="cpu", compute_type="int8",
            inter_threads=1, intra_threads=threads,
        )
        self._src, self._tgt = self._load_tokenizers()

    def _load_tokenizers(self):
        """Use the native SentencePiece when it loads; otherwise the pure-Python one.

        The native package is a compiled extension that fails to load on some Windows
        PCs. Setting KANALENS_PURE_SPM=1 forces the pure-Python tokenizer.
        """
        src, tgt = str(self.model_dir / "source.spm"), str(self.model_dir / "target.spm")
        if not os.environ.get("KANALENS_PURE_SPM"):
            try:
                import sentencepiece as spm

                self.tokenizer = "native"
                return spm.SentencePieceProcessor(model_file=src), spm.SentencePieceProcessor(model_file=tgt)
            except ImportError:       # includes "DLL load failed while importing _sentencepiece"
                pass
        from .spm_lite import PureSentencePiece

        self.tokenizer = "pure"
        return PureSentencePiece(src), PureSentencePiece(tgt)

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
