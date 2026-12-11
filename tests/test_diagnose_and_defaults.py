import sys

from kanalens import diagnose
from kanalens.config import Settings


def test_window_is_not_always_on_top_by_default():
    assert Settings().keep_on_top is False


def test_old_always_on_top_setting_is_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    d = tmp_path / "kana-lens"
    d.mkdir()
    (d / "settings.json").write_text('{"always_on_top": true}')
    assert Settings.load().keep_on_top is False      # saved by an older version


def test_diagnose_is_harmless_off_windows():
    if sys.platform == "win32":
        return
    assert "only apply to Windows" in diagnose.run()
