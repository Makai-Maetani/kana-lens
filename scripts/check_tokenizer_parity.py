#!/usr/bin/env python3
"""Compare the pure-Python tokenizer with the real SentencePiece on the REAL model.

    python scripts/check_tokenizer_parity.py [model_dir]

model_dir defaults to the installed translation model. Needs the normal
``sentencepiece`` package (Linux/dev machines). Exits 1 if too many sentences differ.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import sentencepiece as spm  # noqa: E402

from kanalens.glossary import Glossary  # noqa: E402
from kanalens.models import translation_model_dir  # noqa: E402
from kanalens.spm_lite import PureSentencePiece  # noqa: E402

SENTENCES = """設定
画面の明るさ
音量
ゲームを終了
今日はいい天気ですね
私は昨日、友達と一緒に映画を見に行きました。
ロビーで待っていてください。
この武器を装備しますか？
ダウンロードが完了しました。ゲームを再起動してください。
アンビエントオクルージョン
体力が回復しました！
ボスを倒すと報酬がもらえます。
ネットワークに接続できませんでした。
セーブデータを削除してもよろしいですか？
ＨＰ　１００／１００
魔王はついに勇者の前に姿を現した。
「待て！」と彼は叫んだ。
レベルが上がった。攻撃力が５上がった。
Ver.1.0.3 アップデート情報
龍鬱躓
😀
""".strip().splitlines()


def main() -> int:
    model_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else translation_model_dir()
    texts = SENTENCES + list(Glossary.load()._map)          # every glossary entry too
    bad = 0
    for kind in ("source", "target"):
        real = spm.SentencePieceProcessor(model_file=str(model_dir / f"{kind}.spm"))
        mine = PureSentencePiece(model_dir / f"{kind}.spm")
        print(f"{kind}.spm: type={'unigram' if mine.model_type == 1 else 'bpe'}, "
              f"byte_fallback={mine.byte_fallback}, pieces={len(mine.pieces)}")
        for t in texts:
            a, b = real.encode(t, out_type=str), mine.encode(t)
            if a != b:
                bad += 1
                print(f"  MISMATCH {t!r}\n    real: {a}\n    mine: {b}")
            elif kind == "target" and real.decode_pieces(a) != mine.decode_pieces(a):
                bad += 1
                print(f"  DECODE MISMATCH {t!r}")
    total = 2 * len(texts)
    print(f"{total - bad}/{total} identical ({100 * (total - bad) / total:.1f}%)")
    return 0 if bad / total <= 0.01 else 1


if __name__ == "__main__":
    raise SystemExit(main())
