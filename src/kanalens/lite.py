"""Kana Lens Lite: paste Japanese text, read English. That is all it does.

The Windows edition. It deliberately has no screen capture, no OCR, no hotkeys, no
history, no updater and no network code, so there is very little that can break:
just the window, the glossary and the offline translation model.

This module must stay light: it must not import PIL, OCR/ONNX libraries, mss, pynput,
the native sentencepiece, or anything that touches the network.
"""
from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

from . import __version__
from .config import data_dir
from .glossary import Glossary
from .translate import Translator

MODEL_NAME = "opus-mt-ja-en-int8"
REQUIRED = ("model.bin", "source.spm", "target.spm")


def model_dir() -> Path:
    """The translation model shipped next to the program (never downloaded)."""
    override = os.environ.get("KANALENS_MODEL_DIR")
    if override:
        return Path(override)
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / "models" / MODEL_NAME
    return data_dir() / "models" / MODEL_NAME


def model_ready(path: Path | None = None) -> bool:
    d = path or model_dir()
    return all((d / name).is_file() for name in REQUIRED)


def _log_error(text: str) -> str:
    try:
        log = data_dir() / "error.log"
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text(text, encoding="utf-8")
        return f"  (details: {log})"
    except OSError:
        return ""


# Background workers take only plain objects, never Tk widgets: Tk objects must be
# released on the main thread (see test_background_threads_do_not_keep_the_window_alive).
def _load_worker(translator: Translator, events: queue.Queue) -> None:
    import traceback

    try:
        if not model_ready(translator.model_dir):
            raise FileNotFoundError(f"translation model not found in {translator.model_dir}")
        translator.load()
        events.put(("ready", translator.tokenizer))
    except Exception as exc:
        events.put(("error", f"Setup failed: {exc}{_log_error(traceback.format_exc())}"))


def _translate_worker(translator: Translator, events: queue.Queue, text: str) -> None:
    import traceback

    try:
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        events.put(("result", list(zip(lines, translator.translate(lines)))))
    except Exception as exc:
        events.put(("error", f"Translation failed: {exc}{_log_error(traceback.format_exc())}"))


class LiteApp:
    def __init__(self, translator: Translator | None = None):
        self.translator = translator or Translator(model_dir(), Glossary.load())
        self.events: queue.Queue = queue.Queue()
        self.ready = False
        self.last_translation = ""

        self.root = tk.Tk()
        self.root.title(f"Kana Lens Lite {__version__}")
        self.root.geometry("560x520")
        self.root.minsize(420, 380)
        self.root.report_callback_exception = self._on_callback_error
        self._build_ui()
        self.root.after(100, self._poll)
        threading.Thread(target=_load_worker, args=(self.translator, self.events),
                         daemon=True).start()

    # ---------- UI ----------
    def _build_ui(self) -> None:
        pad = {"padx": 10, "pady": 4}
        ttk.Label(self.root, text="Paste Japanese text:").pack(anchor="w", padx=10, pady=(10, 0))

        # bottom rows are packed first so a small window can never push them out of view
        self.status = ttk.Label(self.root, text="Loading the translation model...", anchor="w")
        self.status.pack(side="bottom", fill="x", **pad)
        row = ttk.Frame(self.root)
        row.pack(side="bottom", fill="x", **pad)
        ttk.Button(row, text="Copy translation", command=self._copy).pack(side="left")
        ttk.Label(row, text="Offline - nothing leaves this computer",
                  foreground="#1a8a3a").pack(side="right")

        box = ttk.Frame(self.root)
        box.pack(fill="x", **pad)
        buttons = ttk.Frame(box)
        buttons.pack(side="right", anchor="n", padx=(6, 0))
        self.btn_translate = ttk.Button(buttons, text="Translate", command=self.translate,
                                        state="disabled")
        self.btn_translate.pack(fill="x")
        self.btn_paste = ttk.Button(buttons, text="Paste && translate", command=self.paste,
                                    state="disabled")
        self.btn_paste.pack(fill="x", pady=4)
        ttk.Button(buttons, text="Clear", command=self.clear).pack(fill="x")
        self.input = tk.Text(box, height=6, width=10, wrap="word")
        self.input.pack(side="left", fill="x", expand=True)
        self.input.bind("<Control-Return>", lambda _e: (self.translate(), "break")[1])
        self.input.focus_set()

        out = ttk.Frame(self.root)
        out.pack(fill="both", expand=True, **pad)
        self.output = tk.Text(out, wrap="word", state="disabled", padx=8, pady=6, height=6,
                              relief="flat", background="#f3f3f3")
        scroll = ttk.Scrollbar(out, command=self.output.yview)
        self.output.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.output.pack(side="left", fill="both", expand=True)
        self.output.tag_configure("jp", foreground="#777777", font=("TkDefaultFont", 9))
        self.output.tag_configure("en", font=("TkDefaultFont", 12, "bold"), spacing3=8)

    def set_status(self, text: str) -> None:
        self.status.configure(text=text)

    def _on_callback_error(self, exc_type, exc, tb) -> None:
        import traceback

        where = _log_error("".join(traceback.format_exception(exc_type, exc, tb)))
        try:
            self.set_status(f"Something went wrong: {exc}{where}")
        except tk.TclError:
            pass

    # ---------- actions ----------
    def translate(self) -> None:
        text = self.input.get("1.0", "end").strip()
        if not text:
            self.set_status("Type or paste some Japanese text first.")
            return
        if not self.ready:
            self.set_status("Still loading the model...")
            return
        self.set_status("Translating...")
        threading.Thread(target=_translate_worker, args=(self.translator, self.events, text),
                         daemon=True).start()

    def paste(self) -> None:
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            self.set_status("The clipboard is empty.")
            return
        self.input.delete("1.0", "end")
        self.input.insert("1.0", text)
        self.translate()

    def clear(self) -> None:
        self.input.delete("1.0", "end")
        self._show([])
        self.set_status("Ready.")
        self.input.focus_set()

    def _copy(self) -> None:
        self.root.clipboard_clear()
        self.root.clipboard_append(self.last_translation)
        self.set_status("Copied to clipboard.")

    def _show(self, pairs) -> None:
        self.output.configure(state="normal")
        self.output.delete("1.0", "end")
        for jp, en in pairs:
            self.output.insert("end", jp + "\n", "jp")
            self.output.insert("end", en + "\n", "en")
        self.output.configure(state="disabled")
        self.last_translation = "\n".join(en for _jp, en in pairs)

    # ---------- event loop ----------
    def _poll(self) -> None:
        try:
            while True:
                kind, *payload = self.events.get_nowait()
                getattr(self, f"_on_{kind}")(*payload)
        except queue.Empty:
            pass
        self.root.after(100, self._poll)

    def _on_ready(self, tokenizer: str) -> None:
        self.ready = True
        self.btn_translate.configure(state="normal")
        self.btn_paste.configure(state="normal")
        self.set_status("Ready. Paste Japanese text and press Ctrl+Enter.")

    def _on_error(self, message: str) -> None:
        self.set_status(message)

    def _on_result(self, pairs) -> None:
        self._show(pairs)
        self.set_status(f"Translated {len(pairs)} line(s).")

    def run(self) -> None:
        self.root.mainloop()


def selftest() -> int:
    """``KanaLensLite --selftest``: prove the packaged app can translate. Used by CI."""
    import traceback

    ok = True
    log = Path("selftest.log")
    log.write_text("", encoding="utf-8")

    def out(text: str) -> None:
        if sys.stdout is not None:
            print(text, flush=True)
        with log.open("a", encoding="utf-8") as f:
            f.write(text + "\n")

    def step(name, fn) -> None:
        nonlocal ok
        try:
            result = fn()
            out(f"[ ok ] {name}" + (f": {result}" if result else ""))
        except Exception:
            ok = False
            out(f"[FAIL] {name}\n{traceback.format_exc()}")

    step("import ctranslate2", lambda: __import__("ctranslate2").__version__)
    step("import tkinter", lambda: __import__("tkinter").TkVersion)

    def window():
        try:
            root = tk.Tk()
        except tk.TclError as exc:
            return f"skipped (no display: {exc})"
        root.destroy()
        return "can open a window"

    step("window", window)

    def translate():
        d = model_dir()
        if not model_ready(d):
            raise FileNotFoundError(f"model missing in {d}")
        t = Translator(d, Glossary.load())
        result = t.translate(["設定", "今日はいい天気ですね", "ゲームを終了しますか？"])
        if not all(result):
            raise RuntimeError(f"empty translation: {result}")
        if getattr(sys, "frozen", False) and t.tokenizer != "pure":
            raise RuntimeError(f"expected the pure-Python tokenizer, got {t.tokenizer}")
        if not any(c.isascii() and c.isalpha() for c in result[1]):
            raise RuntimeError(f"translation looks wrong: {result[1]!r}")
        return f"[{t.tokenizer} tokenizer] " + " | ".join(result)

    step("translate with the bundled model", translate)
    out("SELFTEST PASSED" if ok else "SELFTEST FAILED")
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if sys.platform == "win32" and getattr(sys, "frozen", False):
        try:   # clear "downloaded from the internet" marks on our own files, before loading libs
            from .unblock import clear_download_marks

            clear_download_marks(Path(sys.executable).parent)
        except Exception:
            pass
    if "--version" in argv:
        print(f"kana-lens-lite {__version__}")
        return 0
    if "--selftest" in argv:
        return selftest()
    LiteApp().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
