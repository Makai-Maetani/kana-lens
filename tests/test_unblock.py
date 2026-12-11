import os
import sys

from kanalens import unblock


def test_noop_off_windows(tmp_path):
    if sys.platform == "win32":
        return
    (tmp_path / "a.dll").write_text("x")
    assert unblock.clear_download_marks(tmp_path) == 0


def test_removes_the_mark_stream_of_every_file(tmp_path, monkeypatch):
    (tmp_path / "sub").mkdir()
    for rel in ("KanaLens.exe", "sub/x.dll", "sub/y.pyd"):
        (tmp_path / rel).write_text("x")
    removed = []
    marked = {str(tmp_path / "KanaLens.exe") + ":Zone.Identifier",
              str(tmp_path / "sub" / "x.dll") + ":Zone.Identifier"}

    def fake_remove(path):
        if path in marked:
            removed.append(path)
            return
        raise FileNotFoundError(path)           # files without a mark

    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(os, "remove", fake_remove)
    assert unblock.clear_download_marks(tmp_path) == 2
    assert sorted(removed) == sorted(marked)
