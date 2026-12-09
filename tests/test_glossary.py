from kanalens.glossary import Glossary, normalize


def make():
    return Glossary({"設定": "Settings", "音量": "Volume", "ゲームを終了": "Quit Game"})


def test_exact_and_fullwidth():
    g = make()
    assert g.lookup("設定") == "Settings"
    assert g.lookup(" 設 定 ") == "Settings"
    assert g.lookup("「設定」") == "Settings"


def test_label_with_number():
    g = make()
    assert g.lookup("音量 80") == "Volume 80"
    assert g.lookup("音量８０") == "Volume 80"
    assert g.lookup("音量 50%") == "Volume 50%"


def test_unknown_returns_none():
    assert make().lookup("今日はいい天気ですね") is None
    assert make().lookup("") is None


def test_bundled_glossary_loads():
    g = Glossary.load()
    assert len(g) > 150
    assert g.lookup("アンビエントオクルージョン") == "Ambient Occlusion"
    assert g.lookup("フレーム生成") == "Frame Generation"


def test_normalize_idempotent():
    assert normalize(normalize("ＯＮ　")) == "on"
