import io
import zipfile
from pathlib import Path

import pytest

from kanalens import hotkeys, updater
from kanalens.glossary import Glossary
from kanalens.library import Library


# ---------- library ----------
def test_history_newest_first_dedupe_and_limit(tmp_path):
    lib = Library(tmp_path / "lib.json", limit=3)
    lib.add_history([("a", "A"), ("b", "B")])
    lib.add_history([("b", "B")])                 # same as newest -> skipped
    lib.add_history([("c", "C"), ("d", "D")])
    assert [e.jp for e in lib.history] == ["d", "c", "b"]   # limit 3, newest first


def test_pin_edit_persist_and_unpin(tmp_path):
    path = tmp_path / "lib.json"
    lib = Library(path)
    lib.add_history([("ロビー", "Lobiu")])
    pinned = lib.pin(lib.history[0])
    assert lib.pin(lib.history[0]) is None        # no duplicates
    lib.edit(pinned.id, "Lobby")
    again = Library(path)                          # reload from disk
    assert again.pinned[0].en == "Lobby" and again.pinned[0].edited
    assert again.history[0].en == "Lobiu"          # history copy is untouched
    again.unpin(again.pinned[0].id)
    assert Library(path).pinned == []


def test_library_survives_corrupt_file(tmp_path):
    path = tmp_path / "lib.json"
    path.write_text("{not json")
    assert Library(path).history == []


# ---------- corrections ----------
def test_correction_beats_glossary_and_persists(tmp_path):
    fixes = tmp_path / "corrections.json"
    g = Glossary({"設定": "Settings"}, corrections_path=fixes)
    g.add_correction("設定", "Config")
    g.add_correction("ロビー", "Lobby")
    assert g.lookup("設定") == "Config" and g.lookup("ロビー") == "Lobby"
    g2 = Glossary(corrections_path=fixes)
    g2._fixes = {}  # simulate a fresh start, then reload via the same loader logic
    import json
    from kanalens.glossary import normalize
    g2._fixes = {normalize(k): v for k, v in json.loads(fixes.read_text("utf-8")).items()}
    assert g2.lookup("ロビー") == "Lobby"
    assert g.lookup("ロビー 3") == "Lobby 3"      # label + number also uses corrections


# ---------- hotkeys ----------
@pytest.mark.parametrize("text,expected", [
    ("Ctrl+Alt+J", "<ctrl>+<alt>+j"), ("f8", "<f8>"), ("Ctrl+Shift+F9", "<ctrl>+<shift>+<f9>"),
    ("j", None), ("Ctrl+", None), ("Ctrl+Alt+Space", None), ("", None)])
def test_parse_display(text, expected):
    assert hotkeys.parse_display(text) == expected


def test_to_display_roundtrip():
    assert hotkeys.to_display("<ctrl>+<alt>+j") == "Ctrl+Alt+J"
    assert hotkeys.to_display("<f8>") == "F8"


# ---------- updater ----------
def test_version_compare():
    assert updater.is_newer("0.3.0", "0.2.0") and updater.is_newer("v1.0", "0.9.9")
    assert not updater.is_newer("0.2.0", "0.2.0") and not updater.is_newer("0.1.9", "0.2.0")


def make_zip(path: Path, files: dict[str, bytes]):
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)


def test_apply_zip_replaces_exe_and_data(tmp_path):
    app = tmp_path / "app"
    (app / "_internal" / "kanalens" / "data").mkdir(parents=True)
    (app / "KanaLens").write_bytes(b"old")
    z = tmp_path / "u.zip"
    make_zip(z, {"KanaLens": b"new", "_internal/kanalens/data/glossary.json": b"{}"})
    done = updater.apply_zip(z, app, "KanaLens")
    assert (app / "KanaLens").read_bytes() == b"new"
    assert (app / "KanaLens").stat().st_mode & 0o100          # executable bit set
    assert "_internal/kanalens/data/glossary.json" in done
    assert not list(app.glob("*.new"))


@pytest.mark.parametrize("evil", ["../evil", "/etc/passwd", "_internal/numpy/x.so", "other.txt"])
def test_apply_zip_rejects_unexpected_paths(tmp_path, evil):
    z = tmp_path / "u.zip"
    make_zip(z, {"KanaLens": b"x", evil: b"x"})
    with pytest.raises(updater.UpdateError):
        updater.apply_zip(z, tmp_path / "app", "KanaLens")


def test_apply_zip_requires_exe(tmp_path):
    z = tmp_path / "u.zip"
    make_zip(z, {"_internal/kanalens/data/glossary.json": b"{}"})
    with pytest.raises(updater.UpdateError):
        updater.apply_zip(z, tmp_path / "app", "KanaLens")


def test_download_refuses_non_github(tmp_path):
    with pytest.raises(updater.UpdateError):
        updater._download("https://evil.example/x.zip", tmp_path / "x", None)


def _rel(tag, **kw):
    return {"tag_name": tag, "body": "notes", "draft": False, "prerelease": False,
            "html_url": f"https://github.com/a/b/releases/tag/{tag}",
            "assets": [{"name": f"KanaLens-{updater.platform_tag()}-update.zip",
                        "browser_download_url": f"https://github.com/a/b/{tag}.zip"}], **kw}


def test_check_latest_picks_highest_app_release(monkeypatch):
    monkeypatch.setattr(updater, "_get_json", lambda url: [
        _rel("models-v1", prerelease=True), _rel("v1.0.0"), _rel("v1.2.0"),
        _rel("v9.9.9", draft=True), _rel("v1.1.0")])
    info = updater.check_latest("a/b")
    assert info.version == "1.2.0" and info.asset_url.endswith("v1.2.0.zip") and info.sha_url is None


def test_models_release_is_never_an_update(monkeypatch):
    # even if someone forgets to mark it pre-release, a non-version tag is ignored
    monkeypatch.setattr(updater, "_get_json", lambda url: [_rel("models-v1"), _rel("v1.0.0")])
    assert updater.check_latest("a/b").version == "1.0.0"


def test_no_app_release(monkeypatch):
    monkeypatch.setattr(updater, "_get_json", lambda url: [_rel("models-v1")])
    with pytest.raises(updater.UpdateError):
        updater.check_latest("a/b")


def test_check_latest_validates_repo():
    with pytest.raises(updater.UpdateError):
        updater.check_latest("not a repo")
