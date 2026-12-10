import os
import subprocess
import sys

import pytest

from kanalens import ostools


def test_clean_env_restores_pyinstaller_library_path(monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/app/_internal")
    monkeypatch.setenv("LD_LIBRARY_PATH_ORIG", "/usr/lib/real")
    assert ostools.clean_env()["LD_LIBRARY_PATH"] == "/usr/lib/real"


def test_clean_env_drops_app_library_path_when_there_was_no_original(monkeypatch):
    monkeypatch.setenv("LD_LIBRARY_PATH", "/app/_internal")
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    assert "LD_LIBRARY_PATH" not in ostools.clean_env()


@pytest.mark.skipif(sys.platform == "win32", reason="linux/mac opener logic")
def test_open_target_tries_next_opener_when_first_fails(monkeypatch, tmp_path):
    calls = []

    class P:
        def __init__(self, cmd, **kw):
            calls.append((cmd[0], kw["env"].get("LD_LIBRARY_PATH")))
            self.rc = 1 if cmd[0] == "xdg-open" else 0

        def wait(self, timeout=None):
            return self.rc

    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(ostools.shutil, "which", lambda n: "/usr/bin/" + n)
    monkeypatch.setattr(ostools.subprocess, "Popen", P)
    monkeypatch.setenv("LD_LIBRARY_PATH", "/app/_internal")
    monkeypatch.delenv("LD_LIBRARY_PATH_ORIG", raising=False)
    ok, who = ostools.open_target(str(tmp_path))
    assert ok and who == "gio"                       # xdg-open failed, gio worked
    assert all(lib is None for _, lib in calls)      # app libraries never leaked to children


@pytest.mark.skipif(sys.platform == "win32", reason="linux/mac opener logic")
def test_open_target_reports_when_nothing_works(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(ostools.shutil, "which", lambda n: None)
    ok, detail = ostools.open_target(str(tmp_path))
    assert not ok and "no file manager" in detail


def test_open_folder_creates_missing_folder(monkeypatch, tmp_path):
    monkeypatch.setattr(ostools, "open_target", lambda t: (True, "stub"))
    target = tmp_path / "new" / "folder"
    assert ostools.open_folder(target) == (True, "stub") and target.is_dir()


# ---- Windows dependency checker (pure logic) ----
def _checker():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "check_windows_deps", os.path.join(os.path.dirname(__file__), "..", "scripts",
                                           "check_windows_deps.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_checker_requires_vc_runtime_to_be_shipped_even_if_system_has_it():
    c = _checker()
    system = {"kernel32.dll", "msvcp140.dll", "vcruntime140.dll"}
    missing = c.classify(["KERNEL32.dll", "MSVCP140.dll", "VCRUNTIME140.dll",
                          "api-ms-win-crt-runtime-l1-1-0.dll"], set(), lambda n: n in system)
    assert missing == {"msvcp140.dll", "vcruntime140.dll"}


def test_checker_accepts_bundled_and_system_dlls():
    c = _checker()
    assert c.classify(["msvcp140.dll", "foo.dll", "kernel32.dll"],
                      {"msvcp140.dll", "foo.dll"}, lambda n: n == "kernel32.dll") == set()


def test_checker_flags_unknown_dll():
    c = _checker()
    assert c.classify(["mystery.dll"], set(), lambda n: False) == {"mystery.dll"}
