"""``kana-lens --selftest``: prove the packaged app can actually do its job.

Imports every heavy native library, runs the OCR engine on a generated image
and (when a model is present) translates a sentence. CI runs this against the
freshly built executable so a broken build never reaches a release page.
"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path


def run(translate_sample: bool = True) -> int:
    ok = True
    log = Path("selftest.log")
    log.write_text("", encoding="utf-8")

    def out(text: str) -> None:
        if sys.stdout is not None:
            print(text, flush=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(text + "\n")

    def step(name: str, fn) -> None:
        nonlocal ok
        try:
            result = fn()
            out(f"[ ok ] {name}" + (f": {result}" if result else ""))
        except Exception:
            ok = False
            out(f"[FAIL] {name}\n{traceback.format_exc()}")

    def imp(module: str):
        def go():
            mod = __import__(module)
            return getattr(mod, "__version__", "")
        return go

    for mod in ("numpy", "cv2", "onnxruntime", "ctranslate2", "sentencepiece", "PIL", "mss",
                "tkinter"):
        step(f"import {mod}", imp(mod))

    def ocr():
        from PIL import Image, ImageDraw

        from .ocr import OCREngine

        img = Image.new("RGB", (400, 120), "white")
        ImageDraw.Draw(img).text((20, 40), "HELLO 123", fill="black")
        lines = OCREngine(0.3).read(img)
        return f"{len(lines)} line(s) read"

    step("OCR engine runs", ocr)

    if translate_sample:
        def translate():
            from .glossary import Glossary
            from .models import translation_model_dir, translation_model_ready
            from .translate import Translator

            if not translation_model_ready():
                return "skipped (no model installed)"
            t = Translator(translation_model_dir(), Glossary.load())
            out = t.translate(["設定", "今日はいい天気ですね"])
            if not all(out):
                raise RuntimeError(f"empty translation: {out}")
            return " | ".join(out)

        step("translation model runs", translate)

    out("SELFTEST PASSED" if ok else "SELFTEST FAILED")
    return 0 if ok else 1
