"""Japanese OCR via RapidOCR (PaddleOCR models running on ONNX Runtime).

The multilingual PP-OCRv6 detector + recogniser ship inside the rapidocr
wheel, so there is no separate OCR download.
"""
from __future__ import annotations

from dataclasses import dataclass

from PIL import Image


@dataclass
class OCRLine:
    text: str
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in the *input* image
    score: float


def reading_order(lines: list[OCRLine]) -> list[OCRLine]:
    """Sort top-to-bottom, then left-to-right within a visual row."""
    if not lines:
        return []
    rows: list[list[OCRLine]] = []
    for line in sorted(lines, key=lambda l: (l.box[1] + l.box[3]) / 2):
        cy = (line.box[1] + line.box[3]) / 2
        height = max(1, line.box[3] - line.box[1])
        for row in rows:
            ry = sum((l.box[1] + l.box[3]) / 2 for l in row) / len(row)
            if abs(cy - ry) < height * 0.5:
                row.append(line)
                break
        else:
            rows.append([line])
    rows.sort(key=lambda r: sum((l.box[1] + l.box[3]) / 2 for l in r) / len(r))
    return [l for row in rows for l in sorted(row, key=lambda l: l.box[0])]


def join_lines(lines: list[OCRLine]) -> str:
    """Join lines of a dialogue box into one sentence (Japanese has no spaces)."""
    return "".join(l.text.strip() for l in lines)


class OCREngine:
    def __init__(self, min_score: float = 0.4):
        self.min_score = min_score
        self._ocr = None

    def load(self) -> None:
        if self._ocr is not None:
            return
        from rapidocr import LangRec, RapidOCR  # heavy import, keep lazy

        self._ocr = RapidOCR(
            params={
                "Rec.lang_type": LangRec.JAPAN,
                "Global.use_cls": False,      # game text is upright; saves time
                "Global.text_score": self.min_score,
                "Global.log_level": "warning",
            }
        )

    def read(self, image: Image.Image) -> list[OCRLine]:
        import numpy as np

        self.load()
        img = image.convert("RGB")
        scale = 1
        if min(img.size) < 200:  # tiny selections OCR much better when enlarged
            scale = 2
            img = img.resize((img.width * scale, img.height * scale), Image.LANCZOS)
        result = self._ocr(np.asarray(img)[:, :, ::-1])  # RGB -> BGR for OpenCV
        if result is None or result.txts is None:
            return []
        lines: list[OCRLine] = []
        for box, text, score in zip(result.boxes, result.txts, result.scores):
            text = (text or "").strip()
            if not text or float(score) < self.min_score:
                continue
            xs = [p[0] for p in box]
            ys = [p[1] for p in box]
            lines.append(
                OCRLine(
                    text=text,
                    box=(int(min(xs) / scale), int(min(ys) / scale),
                         int(max(xs) / scale), int(max(ys) / scale)),
                    score=float(score),
                )
            )
        return reading_order(lines)
