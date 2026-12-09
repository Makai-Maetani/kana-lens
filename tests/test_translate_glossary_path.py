from kanalens.glossary import Glossary
from kanalens.translate import Translator


def test_glossary_hits_never_load_the_model(tmp_path):
    # tmp_path has no model files: any attempt to load the neural model would raise.
    t = Translator(tmp_path, Glossary({"設定": "Settings", "音量": "Volume"}))
    assert t.translate(["設定", "音量 70", ""]) == ["Settings", "Volume 70", ""]
