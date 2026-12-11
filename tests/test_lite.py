import subprocess
import sys
import textwrap
import time
import types

import pytest

from kanalens import lite
from kanalens.glossary import Glossary
from kanalens.spm_lite import PureSentencePiece


def test_lite_imports_no_heavy_or_network_modules():
    """Lite must stay light and must contain no way to reach the network."""
    code = textwrap.dedent("""
        import sys
        import kanalens.lite
        forbidden = ["PIL", "cv2", "onnxruntime", "rapidocr", "mss", "pynput", "sentencepiece",
                     "urllib.request", "http.client", "socket", "ssl",
                     "kanalens.updater", "kanalens.models", "kanalens.ipc", "kanalens.pipeline",
                     "kanalens.ocr", "kanalens.capture", "kanalens.hotkeys", "kanalens.selector"]
        print(",".join(m for m in forbidden if m in sys.modules))
    """)
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                         env={"PYTHONPATH": "src", "PATH": ""}).stdout.strip()
    assert out == "", f"Lite imported modules it must not: {out}"


@pytest.fixture
def fake_ct(monkeypatch, tmp_path):
    """A stand-in for ctranslate2 that 'translates' by echoing the tokens it is given."""
    pytest.importorskip("sentencepiece")
    from tests.spm_helpers import train

    for name in ("source.spm", "target.spm"):
        (tmp_path / name).write_bytes(train())
    (tmp_path / "model.bin").write_bytes(b"x")

    class Result:
        def __init__(self, tokens):
            self.hypotheses = [tokens]

    class FakeTranslator:
        def __init__(self, path, **kw):
            pass

        def translate_batch(self, batches, **kw):
            return [Result(b) for b in batches]

    fake = types.ModuleType("ctranslate2")
    fake.Translator = FakeTranslator
    fake.__version__ = "fake"
    monkeypatch.setitem(sys.modules, "ctranslate2", fake)
    monkeypatch.setenv("KANALENS_PURE_SPM", "1")
    return tmp_path


def test_translator_uses_pure_tokenizer_end_to_end(fake_ct):
    from kanalens.translate import Translator

    t = Translator(fake_ct, Glossary({"設定": "Settings"}))
    out = t.translate(["設定", "今日は天気です", ""])
    assert t.tokenizer == "pure"
    assert out[0] == "Settings"                       # glossary still wins
    assert out[1] == "今日は天気です"                  # tokens survive encode -> decode intact
    assert out[2] == ""


def test_translator_falls_back_when_native_sentencepiece_will_not_load(fake_ct, monkeypatch):
    """The exact Windows failure: 'DLL load failed while importing _sentencepiece'."""
    from kanalens.translate import Translator

    monkeypatch.delenv("KANALENS_PURE_SPM")

    class Broken(types.ModuleType):
        def __getattr__(self, name):
            raise ImportError("DLL load failed while importing _sentencepiece")

    monkeypatch.setitem(sys.modules, "sentencepiece", None)   # import -> ImportError
    t = Translator(fake_ct, Glossary())
    assert t.translate(["今日は天気です"]) == ["今日は天気です"]
    assert t.tokenizer == "pure"


def test_lite_app_translates_and_shows_result(fake_ct, monkeypatch, tmp_path):
    import os
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        pytest.skip("needs a display")
    from kanalens.translate import Translator

    monkeypatch.setenv("KANALENS_MODEL_DIR", str(fake_ct))
    app = lite.LiteApp(Translator(fake_ct, Glossary({"設定": "Settings"})))
    end = time.time() + 3
    while not app.ready and time.time() < end:
        app.root.update()
        time.sleep(0.02)
    assert app.ready
    app.input.insert("1.0", "設定\n今日は天気です")
    app.translate()
    end = time.time() + 3
    while not app.last_translation and time.time() < end:
        app.root.update()
        time.sleep(0.02)
    assert app.last_translation.splitlines() == ["Settings", "今日は天気です"]
    app.clear()
    assert app.last_translation == ""
    app.root.destroy()


def test_lite_reports_missing_model_instead_of_crashing(tmp_path, monkeypatch):
    import os
    if sys.platform.startswith("linux") and not os.environ.get("DISPLAY"):
        pytest.skip("needs a display")
    from kanalens.translate import Translator

    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path))
    app = lite.LiteApp(Translator(tmp_path / "nope", Glossary()))
    end = time.time() + 3
    while "Setup failed" not in app.status.cget("text") and time.time() < end:
        app.root.update()
        time.sleep(0.02)
    assert "Setup failed" in app.status.cget("text")
    assert not app.ready
    app.root.destroy()
