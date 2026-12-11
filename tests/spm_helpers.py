"""Shared helpers: train small real SentencePiece models to compare against."""
import io
import random

import sentencepiece as spm

WORDS = ("設定 画面 音量 明るさ 解像度 ゲーム 終了 開始 保存 読み込み 戻る 決定 今日 明日 天気 "
         "私 彼 彼女 先生 学生 学校 本 水 食べる 飲む 行く 来る 見る 聞く 話す 読む 書く "
         "大きい 小さい 新しい 古い 高い 安い 楽しい 難しい ロビー サーバー アイテム スキル "
         "レベル クエスト ボス ダンジョン コントローラー キーボード マウス ネットワーク "
         "です ます ました ません でした から まで ので けど そして しかし でも").split()
PARTICLES = ["は", "が", "を", "に", "で", "と", "の", "も", "へ", "や"]
LATIN = ["HP", "MP", "OK", "FPS", "VSync", "Hello world", "100%", "3D", "ver 1.2"]


def corpus(n=4000, seed=1):
    rnd = random.Random(seed)
    lines = []
    for _ in range(n):
        parts = []
        for _ in range(rnd.randint(2, 7)):
            parts.append(rnd.choice(WORDS))
            if rnd.random() < 0.6:
                parts.append(rnd.choice(PARTICLES))
        if rnd.random() < 0.15:
            parts.append(rnd.choice(LATIN))
        lines.append("".join(parts) + rnd.choice(["。", "", "！", "?"]))
    return lines


def sample_strings(seed=7, n=300):
    """Seen text, unseen kanji/kana, mixed widths, odd spacing, empty-ish input."""
    rnd = random.Random(seed)
    out = corpus(150, seed=99)
    out += ["", " ", "   ", "設定", " 設定 ", "設  定", "Ｏｎ　Ｏｆｆ", "ＨＰ　１００", "音量80%",
            "龍鬱躓", "😀絵文字", "ｶﾀｶﾅ半角", "①②③", "ABC def GHI", "a", "。。。",
            "今日は\nいい天気\tですね", "タブ\tと改行\nのテスト", "ぜんぶひらがなのぶんしょう",
            "ゲームを終了しますか？はい　いいえ", "Ver.1.0.3 更新", "ｱｲﾃﾑ　ｽｷﾙ"]
    chars = "あいうえおかきくけこ設定画面音量龍鬱躓ABCabc 123　ー・"
    for _ in range(n - len(out)):
        out.append("".join(rnd.choice(chars) for _ in range(rnd.randint(1, 18))))
    return out


def train(**kw):
    buf = io.BytesIO()
    args = dict(sentence_iterator=iter(corpus()), model_writer=buf, vocab_size=260,
                model_type="unigram", character_coverage=0.9995, hard_vocab_limit=False,
                normalization_rule_name="nmt_nfkc", unk_id=0, bos_id=-1, eos_id=2, pad_id=1)
    args.update(kw)
    spm.SentencePieceTrainer.train(**args)
    return buf.getvalue()
