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

    def overlay():
        import tkinter as tk

        from PIL import Image

        from .capture import Shot
        from .selector import cancel_active, select_region

        try:
            root = tk.Tk()
        except tk.TclError as exc:
            return f"skipped (no display: {exc})"
        try:
            root.after(400, cancel_active)           # what Esc / the hotkey does
            box = select_region(root, Shot(Image.new("RGB", (320, 200), "gray"), 0, 0, True),
                                timeout=10)
            if box is not None:
                raise RuntimeError("overlay returned a selection nobody made")
            if [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)]:
                raise RuntimeError("overlay window was left open")
            return "opens and closes"
        finally:
            root.destroy()

    step("capture overlay opens and closes", overlay)

    def child_env():
        import subprocess

        from .ostools import clean_env

        if sys.platform == "win32":
            return "not applicable on Windows"
        out = subprocess.run(["sh", "-c", "echo $LD_LIBRARY_PATH"], env=clean_env(),
                             capture_output=True, text=True).stdout
        if "_internal" in out or "_MEI" in out:
            raise RuntimeError(f"app library path leaks into child programs: {out.strip()}")
        return "child programs get a clean environment"

    step("helper programs start cleanly", child_env)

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
