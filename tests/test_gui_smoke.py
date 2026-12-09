"""Drives the real Tk UI with a fake pipeline. Skipped without a display."""
import os
import sys
import time

import pytest
from PIL import Image

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="needs a display (run under xvfb-run)")

from kanalens.config import Settings
from kanalens.pipeline import Pair


class FakePipeline:
    def prepare(self, progress=None):
        if progress:
            progress(1.0, "fake")

    def translate_image(self, image, dialogue=False):
        return [Pair("設定", "Settings"), Pair("音量", "Volume")]

    def translate_text(self, text, dialogue=False):
        return [Pair(text, "translated: " + text)]


def pump(app, seconds=1.0):
    end = time.time() + seconds
    while time.time() < end:
        app.root.update()
        time.sleep(0.01)


def test_capture_flow(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from kanalens import app as app_mod

    shot = Image.new("RGB", (800, 600), (30, 30, 60))
    monkeypatch.setattr(app_mod, "grab_screen", lambda: shot)
    monkeypatch.setattr(app_mod, "select_region", lambda root, img: (10, 10, 300, 100))

    a = app_mod.App(Settings(), pipeline=FakePipeline(), use_hotkey=False)
    pump(a, 0.5)
    assert a.ready
    a.events.put(("cmd", "capture"))
    pump(a, 1.0)
    assert "Settings" in a.last_translation and "Volume" in a.last_translation
    assert a.popup is not None            # bubble opened
    a.input.insert("1.0", "こんにちは")
    a._translate_input()
    pump(a, 0.5)
    assert a.last_translation == "translated: こんにちは"
    a.quit()


def test_selector_drag(tmp_path):
    import tkinter as tk
    from kanalens.selector import select_region

    root = tk.Tk()
    img = Image.new("RGB", (root.winfo_screenwidth(), root.winfo_screenheight()), "gray")
    result = {}

    def drive():
        top = [w for w in root.winfo_children() if isinstance(w, tk.Toplevel)][0]
        canvas = top.winfo_children()[0]
        canvas.event_generate("<ButtonPress-1>", x=100, y=100)
        canvas.event_generate("<B1-Motion>", x=300, y=200)
        canvas.event_generate("<ButtonRelease-1>", x=300, y=200)

    root.after(300, drive)
    result["box"] = select_region(root, img)
    root.destroy()
    assert result["box"] == (100, 100, 300, 200)
