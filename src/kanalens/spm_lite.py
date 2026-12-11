"""A small pure-Python reader/tokenizer for SentencePiece ``.spm`` models.

Why: the native ``sentencepiece`` package is a compiled extension with its own
Windows DLL dependencies, and on some PCs it fails to load. The Lite edition has no
compiled tokenizer at all, so there is nothing to fail. Supports the two model types
OPUS-MT uses (unigram and BPE), byte fallback, and the standard normalisation flags.

Normalisation uses Unicode NFKC, which is what SentencePiece's default ``nmt_nfkc``
rule is built on. ``scripts/check_tokenizer_parity.py`` compares this class with the
real library on the real model files, and CI runs it before every release.
"""
from __future__ import annotations

import re
import struct
import unicodedata
from pathlib import Path

SPACE = "\u2581"  # "▁", SentencePiece's visible space

# piece types in the protobuf
NORMAL, UNKNOWN, CONTROL, USER_DEFINED, UNUSED, BYTE = 1, 2, 3, 4, 5, 6
UNIGRAM, BPE = 1, 2

_BYTE_PIECE = re.compile(r"^<0x([0-9A-Fa-f]{2})>$")


def _varint(buf: bytes, pos: int) -> tuple[int, int]:
    result = shift = 0
    while True:
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7


def _fields(buf: bytes):
    """Yield (field_number, value) for every field of a protobuf message."""
    pos = 0
    while pos < len(buf):
        key, pos = _varint(buf, pos)
        number, wire = key >> 3, key & 7
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 1:
            value, pos = buf[pos:pos + 8], pos + 8
        elif wire == 2:
            length, pos = _varint(buf, pos)
            value, pos = buf[pos:pos + length], pos + length
        elif wire == 5:
            value, pos = buf[pos:pos + 4], pos + 4
        else:
            raise ValueError(f"unsupported protobuf wire type {wire}")
        yield number, value


class PureSentencePiece:
    def __init__(self, model_file: str | Path):
        data = Path(model_file).read_bytes()
        self.pieces: list[str] = []
        self.scores: list[float] = []
        self.types: list[int] = []
        self.model_type = UNIGRAM
        self.byte_fallback = False
        self.add_dummy_prefix = True
        self.remove_extra_whitespaces = True
        self.escape_whitespaces = True
        for number, value in _fields(data):
            if number == 1:
                piece, score, ptype = "", 0.0, NORMAL
                for n, v in _fields(value):
                    if n == 1:
                        piece = v.decode("utf-8")
                    elif n == 2:
                        score = struct.unpack("<f", v)[0]
                    elif n == 3:
                        ptype = v
                self.pieces.append(piece)
                self.scores.append(score)
                self.types.append(ptype)
            elif number == 2:      # trainer_spec
                for n, v in _fields(value):
                    if n == 3:
                        self.model_type = v
                    elif n == 35:
                        self.byte_fallback = bool(v)
            elif number == 3:      # normalizer_spec
                for n, v in _fields(value):
                    if n == 3:
                        self.add_dummy_prefix = bool(v)
                    elif n == 4:
                        self.remove_extra_whitespaces = bool(v)
                    elif n == 5:
                        self.escape_whitespaces = bool(v)
        if self.model_type not in (UNIGRAM, BPE):
            raise ValueError("only unigram and BPE SentencePiece models are supported")

        self._index: dict[str, int] = {}
        for i, (p, t) in enumerate(zip(self.pieces, self.types)):
            if t in (NORMAL, USER_DEFINED, BYTE):
                self._index.setdefault(p, i)
        normal_scores = [s for s, t in zip(self.scores, self.types) if t == NORMAL]
        self._unk_score = (min(normal_scores) if normal_scores else 0.0) - 10.0
        self._maxlen = max((len(p) for p in self._index), default=1)
        self._byte_ids = {int(m.group(1), 16): p for p in self.pieces
                          if (m := _BYTE_PIECE.match(p))}
        self._byte_pieces = {p: int(m.group(1), 16) for p in self.pieces
                             if (m := _BYTE_PIECE.match(p))}

    # ---------------- normalisation ----------------
    def _normalize(self, text: str) -> str:
        text = unicodedata.normalize("NFKC", text)
        text = "".join(" " if ch in "\t\r\n\u000b\u000c" else ch
                       for ch in text if ch >= " " or ch in "\t\r\n\u000b\u000c")
        if self.remove_extra_whitespaces:
            text = " ".join(text.split(" ")).strip(" ")
            text = re.sub(r" {2,}", " ", text)
        if not text:
            return ""
        if self.add_dummy_prefix:
            text = " " + text
        if self.escape_whitespaces:
            text = text.replace(" ", SPACE)
        return text

    # ---------------- encoding ----------------
    def _unknown(self, ch: str) -> list[tuple[str, bool]]:
        if self.byte_fallback:
            raw = ch.encode("utf-8")
            if all(b in self._byte_ids for b in raw):
                return [(self._byte_ids[b], False) for b in raw]
        return [(ch, True)]   # unknown to the model; the translator maps it to <unk>

    @staticmethod
    def _merge_unknown(flagged: list[tuple[str, bool]]) -> list[str]:
        """Like SentencePiece, a run of unknown characters becomes ONE piece."""
        out: list[str] = []
        prev_unknown = False
        for piece, unknown in flagged:
            if unknown and prev_unknown:
                out[-1] += piece
            else:
                out.append(piece)
            prev_unknown = unknown
        return out

    def _encode_unigram(self, text: str) -> list[str]:
        n = len(text)
        neg = float("-inf")
        best = [neg] * (n + 1)
        back: list[tuple[int, str | None]] = [(0, None)] * (n + 1)
        best[0] = 0.0
        for i in range(n):
            if best[i] == neg:
                continue
            single = False
            for j in range(i + 1, min(n, i + self._maxlen) + 1):
                idx = self._index.get(text[i:j])
                if idx is None:
                    continue
                if j == i + 1:
                    single = True
                score = best[i] + self.scores[idx]
                if score > best[j]:
                    best[j], back[j] = score, (i, text[i:j])
            if not single:
                score = best[i] + self._unk_score
                if score > best[i + 1]:
                    best[i + 1], back[i + 1] = score, (i, None)
        flagged: list[tuple[str, bool]] = []
        j = n
        while j > 0:
            i, piece = back[j]
            if piece is not None:
                flagged.append((piece, False))
            else:
                flagged.extend(reversed(self._unknown(text[i:j])))
            j = i
        flagged.reverse()
        return self._merge_unknown(flagged)

    def _encode_bpe(self, text: str) -> list[str]:
        symbols = list(text)
        while len(symbols) > 1:
            best_score, best_at = None, -1
            for k in range(len(symbols) - 1):
                idx = self._index.get(symbols[k] + symbols[k + 1])
                if idx is None:
                    continue
                score = self.scores[idx]
                if best_score is None or score > best_score:
                    best_score, best_at = score, k
            if best_at < 0:
                break
            symbols[best_at:best_at + 2] = [symbols[best_at] + symbols[best_at + 1]]
        flagged: list[tuple[str, bool]] = []
        for sym in symbols:
            if sym in self._index:
                flagged.append((sym, False))
            else:
                for ch in sym:
                    flagged.extend(self._unknown(ch))
        return self._merge_unknown(flagged)

    def encode(self, text: str, out_type=str) -> list[str]:
        """Same call shape as ``sentencepiece.SentencePieceProcessor.encode(out_type=str)``."""
        norm = self._normalize(text)
        if not norm:
            return []
        return self._encode_unigram(norm) if self.model_type == UNIGRAM else self._encode_bpe(norm)

    # ---------------- decoding ----------------
    def decode_pieces(self, pieces: list[str]) -> str:
        buf = bytearray()
        out: list[str] = []

        def flush() -> None:
            if buf:
                out.append(buf.decode("utf-8", errors="replace"))
                buf.clear()

        for p in pieces:
            if p in self._byte_pieces:
                buf.append(self._byte_pieces[p])
                continue
            flush()
            idx = self._index.get(p)
            if idx is None and p in self.pieces:   # control / unknown pieces print nothing
                continue
            out.append(p)
        flush()
        text = "".join(out).replace(SPACE, " ")
        if self.add_dummy_prefix and text.startswith(" "):
            text = text[1:]
        return text
