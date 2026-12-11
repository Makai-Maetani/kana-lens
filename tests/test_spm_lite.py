"""The pure-Python tokenizer must agree with the real SentencePiece library."""
import pytest

spm = pytest.importorskip("sentencepiece")

from kanalens.spm_lite import BPE, UNIGRAM, PureSentencePiece  # noqa: E402
from .spm_helpers import sample_strings, train  # noqa: E402

CONFIGS = {
    "unigram": {},
    "bpe": {"model_type": "bpe"},
    "unigram+byte_fallback": {"byte_fallback": True, "vocab_size": 520},
    "bpe+byte_fallback": {"model_type": "bpe", "byte_fallback": True, "vocab_size": 520},
    "no_dummy_prefix": {"add_dummy_prefix": False},
    "keep_extra_whitespace": {"remove_extra_whitespaces": False},
    "bigger_vocab": {"vocab_size": 420},
}


@pytest.fixture(scope="module", params=list(CONFIGS), ids=list(CONFIGS))
def models(request, tmp_path_factory):
    path = tmp_path_factory.mktemp("spm") / "m.model"
    path.write_bytes(train(**CONFIGS[request.param]))
    return spm.SentencePieceProcessor(model_file=str(path)), PureSentencePiece(path), request.param


def test_encode_matches_real_library(models):
    real, mine, name = models
    bad = [(s, real.encode(s, out_type=str), mine.encode(s)) for s in sample_strings()
           if real.encode(s, out_type=str) != mine.encode(s)]
    assert not bad, f"{name}: {len(bad)} mismatches, e.g. {bad[:2]}"


def test_decode_matches_real_library(models):
    real, mine, name = models
    for s in sample_strings():
        pieces = real.encode(s, out_type=str)
        assert mine.decode_pieces(pieces) == real.decode_pieces(pieces), (name, s)


def test_model_type_detected(models):
    _, mine, name = models
    assert mine.model_type == (BPE if name.startswith("bpe") else UNIGRAM)
    assert mine.byte_fallback == ("byte_fallback" in name)
