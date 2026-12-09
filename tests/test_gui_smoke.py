"""Drives the real Tk UI with a fake pipeline. Skipped without a display."""
import os
import sys
import time

import pytest
from PIL import Image

pytestmark = pytest.mark.skipif(
    sys.platform.startswith("linux") and not os.environ.get("DISPLAY"),
    reason="needs a display (run under xvfb-run)")

from kanalens.capture import Shot
from kanalens.config import Settings
from kanalens.glossary import Glossary
from kanalens.library import Library
from kanalens.pipeline import Pair


class FakeTranslator:
    def __init__(self, path):
        self.glossary = Glossary(corrections_path=path)


class FakePipeline:
    def __init__(self, tmp):
        self.translator = FakeTranslator(tmp / "corrections.json")

    def prepare(self, progress=None):
        if progress:
            progress(1.0, "fake")

    def translate_image(self, image, dialogue=False):
        return [Pair("ロビー", "Lobiu"), Pair("音量", "Volume")]

    def translate_text(self, text, dialogue=False):
        return [Pair(text, "translated: " + text)]


def pump(app, seconds=1.0):
    end = time.time() + seconds
    while time.time() < end:
        app.root.update()
        time.sleep(0.01)


@pytest.fixture
def app(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    from kanalens import app as app_mod

    shot = Shot(Image.new("RGB", (800, 600), (30, 30, 60)), left=0, top=0, exact=True)
    monkeypatch.setattr(app_mod, "grab_screen", lambda: shot)
    monkeypatch.setattr(app_mod, "select_region", lambda root, s: (10, 10, 300, 100))
    a = app_mod.App(Settings(), pipeline=FakePipeline(tmp_path), use_hotkey=False,
                    library=Library(tmp_path / "lib.json"))
    pump(a, 0.4)
    assert a.ready
    yield a
    try:
        a.root.destroy()
    except Exception:
        pass


def capture(a):
    a.events.put(("cmd", "capture"))
    pump(a, 1.0)


def test_capture_history_pin_edit_correction(app):
    capture(app)
    assert "Lobiu" in app.last_translation and app.popup is not None
    assert [e.jp for e in app.library.history] == ["音量", "ロビー"] or len(app.library.history) == 2
    # history tab shows the rows
    assert len(app.history_tab.tree.get_children()) == 2
    # pin the Lobiu line from the history tab
    lobby = next(e for e in app.library.history if e.jp == "ロビー")
    app.history_tab.tree.selection_set(lobby.id)
    app.history_tab.pin()
    assert len(app.pinned_tab.tree.get_children()) == 1
    # edit it through the real dialog: change the text and press save
    app.pinned_tab.tree.selection_set(app.library.pinned[0].id)
    app.pinned_tab.edit()
    app._last_edit_text.delete("1.0", "end")
    app._last_edit_text.insert("1.0", "Lobby")
    app._last_edit_save()
    assert app.library.pinned[0].en == "Lobby" and app.library.pinned[0].edited
    assert app.pipeline.translator.glossary.lookup("ロビー") == "Lobby"   # remembered


def test_window_returns_to_same_spot(app):
    app.root.geometry("600x560+137+91")
    pump(app, 0.3)
    before = app.root.geometry()
    capture(app)
    assert app.root.geometry() == before


def test_minimize_after_capture_setting(app):
    # Xvfb has no window manager, so state() never changes; check the call instead.
    calls = []
    app.root.iconify = lambda: calls.append("iconify")
    app.settings.minimize_after_capture = True
    capture(app)
    assert calls == ["iconify"]


def test_pasted_text(app):
    app.input.insert("1.0", "こんにちは")
    app._translate_input()
    pump(app, 0.5)
    assert app.last_translation == "translated: こんにちは"


def test_settings_dialog_saves_and_validates(app, monkeypatch):
    app.open_settings()
    d = app.settings_dialog
    d.hotkey.set("Ctrl+Alt+K")
    d.seconds.set(5)
    d.save_hist.set(False)
    d.save()
    pump(app, 0.2)
    assert app.settings.hotkey == "<ctrl>+<alt>+k" and app.settings.popup_seconds == 5
    assert app.settings.save_history is False
    assert "Ctrl+Alt+K" in app.btn_capture.cget("text")
    app.library.clear_history()
    capture(app)
    assert app.library.history == []                 # history disabled


def test_settings_update_check_flow(app, monkeypatch):
    from kanalens import updater

    monkeypatch.setattr(updater, "check_latest", lambda repo: updater.ReleaseInfo(
        "9.9.9", "n", "https://github.com/a/b/releases/tag/v9.9.9", None, None))
    app.open_settings()
    d = app.settings_dialog
    assert "Offline" in d.net.cget("text")            # offline by default
    import threading
    gate = threading.Event()
    real = updater.check_latest
    monkeypatch.setattr(updater, "check_latest", lambda repo: (gate.wait(2), real(repo))[1])
    monkeypatch.setattr(updater, "_get_json", lambda url: [{
        "tag_name": "v9.9.9", "html_url": "https://github.com/a/b/releases/tag/v9.9.9", "assets": []}])
    d.check()
    pump(app, 0.2)
    assert "Online" in d.net.cget("text")             # shown only while connecting
    gate.set()
    pump(app, 0.6)
    assert "Offline" in d.net.cget("text")            # and back to offline when done
    assert "9.9.9" in d.update_msg.cget("text")
    assert d.btn_install.cget("text") == "Open release page"   # source run, no auto-install


def test_selector_drag_whole_desktop(tmp_path):
    import tkinter as tk
    from kanalens.selector import select_region

    root = tk.Tk()
    w, h = root.winfo_screenwidth(), root.winfo_screenheight()
    shot = Shot(Image.new("RGB", (w, h), "gray"), 0, 0, exact=True)

    def drive():
        top = [x for x in root.winfo_children() if isinstance(x, tk.Toplevel)][0]
        assert (top.winfo_width(), top.winfo_height()) == (w, h)    # overlay == image, no zoom
        canvas = top.winfo_children()[0]
        canvas.event_generate("<ButtonPress-1>", x=100, y=100)
        canvas.event_generate("<B1-Motion>", x=300, y=200)
        canvas.event_generate("<ButtonRelease-1>", x=300, y=200)

    root.after(300, drive)
    box = select_region(root, shot)
    root.destroy()
    assert box == (100, 100, 300, 200)


def test_buttons_not_clipped_at_minimum_size(app):
    """The Translate button used to be pushed out of view in a small window."""
    app.root.geometry("540x440")
    pump(app, 0.4)
    app.tabs.select(0)
    pump(app, 0.2)
    width = app.root.winfo_width()
    # find the Translate button and the header buttons
    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)
    buttons = {w.cget("text"): w for w in walk(app.root) if w.winfo_class() == "TButton"}
    for label in ("Translate", "Settings", "Translate clipboard", "Copy translation", "Pin these"):
        b = buttons[label]
        assert b.winfo_ismapped(), label
        right_edge = b.winfo_rootx() - app.root.winfo_rootx() + b.winfo_width()
        assert right_edge <= width, f"{label} sticks out ({right_edge} > {width})"


def test_update_source_is_fixed_repo(app):
    from kanalens import updater

    assert updater.default_repo() == "Makai-Maetani/kana-lens"
    app.open_settings()
    assert not hasattr(app.settings_dialog, "repo")   # nothing to edit: it always uses that repo
