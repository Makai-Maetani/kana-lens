import io
import zipfile

import pytest

from kanalens import models
from kanalens.config import Settings
from kanalens.ipc import CommandServer, send_command


def test_safe_extract_blocks_zip_slip(tmp_path):
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("../escape.txt", "x")
    dest = tmp_path / "out"
    dest.mkdir()
    with pytest.raises(models.ModelError):
        models._safe_extract(archive, dest)
    assert not (tmp_path / "escape.txt").exists()


def test_model_url_requires_configuration(monkeypatch):
    monkeypatch.delenv("KANALENS_MODEL_URL", raising=False)
    monkeypatch.setattr(models._build_info, "GITHUB_REPO", "")
    with pytest.raises(models.ModelError):
        models.model_url(Settings())


def test_model_url_from_build_info(monkeypatch):
    monkeypatch.delenv("KANALENS_MODEL_URL", raising=False)
    monkeypatch.setattr(models._build_info, "GITHUB_REPO", "me/kana-lens")
    url = models.model_url(Settings())
    assert url == "https://github.com/me/kana-lens/releases/download/models-v1/opus-mt-ja-en-int8.zip"


def test_settings_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    s = Settings(dialogue_mode=True, hotkey="<ctrl>+<alt>+k")
    s.save()
    loaded = Settings.load()
    assert loaded.dialogue_mode is True and loaded.hotkey == "<ctrl>+<alt>+k"


def test_settings_ignore_bad_types(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    (tmp_path / "kana-lens").mkdir()
    (tmp_path / "kana-lens" / "settings.json").write_text('{"popup_seconds": "lots"}')
    assert Settings.load().popup_seconds == 12


def test_ipc_roundtrip():
    got = []
    server = CommandServer(0, got.append)  # port 0 -> OS picks a free port
    port = server.sock.getsockname()[1]
    server.start()
    try:
        assert send_command(port, "capture")
        assert not send_command(port, "rm -rf")
    finally:
        server.close()
    assert got == ["capture"]
