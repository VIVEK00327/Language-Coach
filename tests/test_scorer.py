import numpy as np
from ml.contracts import WordResult, PhonemeResult
from ml.scoring.scorer import (
    score_pronunciation,
    score_words,
    generate_feedback,
    forced_align_gop,
    load_thresholds,
    score_with_alternatives,
)


def test_perfect():
    score, res = score_pronunciation(list("water"), list("water"))
    assert score == 100.0 and all(r.correct for r in res)


def test_substitution_and_missing():
    score, res = score_pronunciation(list("water"), list("wotr"))
    assert score < 100
    assert any(not r.correct for r in res)


def test_empty():
    score, res = score_pronunciation([], [])
    assert score == 0.0 and res == []


def test_weighted_similar_sound_scores_higher():
    expected = ["ʃ", "ɪ", "p"]
    similar_spoken = ["s", "ɪ", "p"]
    unrelated_spoken = ["k", "ɪ", "p"]

    score_similar, _ = score_pronunciation(expected, similar_spoken)
    score_unrelated, _ = score_pronunciation(expected, unrelated_spoken)

    assert score_similar > score_unrelated
    assert score_similar == 83.3
    assert score_unrelated == 66.7


def test_multi_word_scoring():
    words = ["good", "ship"]
    expected_per_word = [["g", "ʊ", "d"], ["ʃ", "ɪ", "p"]]
    spoken = ["g", "ʊ", "d", "s", "ɪ", "p"]

    overall, word_results = score_words(words, expected_per_word, spoken)

    assert len(word_results) == 2
    assert word_results[0].word == "good"
    assert word_results[0].score == 100.0
    assert word_results[1].word == "ship"
    assert word_results[1].score == 83.3
    assert overall == 91.7


def test_readable_feedback_format():
    word = WordResult(
        word="ship",
        score=83.3,
        phonemes=[
            PhonemeResult(expected="ʃ", spoken="s", correct=False),
            PhonemeResult(expected="ɪ", spoken="ɪ", correct=True),
            PhonemeResult(expected="p", spoken="p", correct=True),
        ],
    )
    feedback = generate_feedback([word], language="english")
    assert feedback == ["You said /s/ in 'ship'; the expected sound is /ʃ/ (as in 'ship')."]


def test_decisive_scoring_never_marks_unsure_and_keeps_internal_confidence():
    expected = ["ʃ", "ɪ", "p"]
    spoken = ["s", "ɪ", "p"]
    confidences = [0.35, 0.95, 0.98]

    score, results = score_pronunciation(expected, spoken, confidences=confidences)
    assert all(r.unsure is False for r in results)
    assert results[0].confidence == 0.35
    assert results[0].correct is False

    # Heard-word mismatch produces clear word-level feedback (1 line)
    word = WordResult(word="ship", score=score, phonemes=results)
    feedback = generate_feedback([word], heard_text="sip", heard_match=False, target_text="ship")
    assert len(feedback) == 1
    assert "We heard 'sip' instead of 'ship'" in feedback[0]


def test_one_line_per_problem_word_in_feedback():
    word = WordResult(
        word="think",
        score=50.0,
        phonemes=[
            PhonemeResult(expected="θ", spoken="s", correct=False, confidence=0.3),
            PhonemeResult(expected="ɪ", spoken="ɪ", correct=True, confidence=0.9),
            PhonemeResult(expected="ŋ", spoken="n", correct=False, confidence=0.6),
            PhonemeResult(expected="k", spoken="k", correct=True, confidence=0.9),
        ],
    )
    feedback = generate_feedback([word])
    assert len(feedback) == 1


def test_load_thresholds_and_forced_alignment_gop():
    cfg = load_thresholds()
    assert "accents" in cfg
    assert "standard" in cfg["accents"]
    assert "indian_english" in cfg["accents"]

    vocab = {"<pad>": 0, "ʃ": 1, "ɪ": 2, "p": 3, "s": 4, "θ": 5, "t": 6}
    # Construct crisp synthetic log-probs aligned to ['ʃ', 'ɪ', 'p'] across 9 frames
    T = 9
    log_probs = np.full((T, len(vocab)), -8.0, dtype=np.float32)
    for t in [0, 1, 2]:
        log_probs[t, vocab["ʃ"]] = -0.05
    for t in [3, 4, 5]:
        log_probs[t, vocab["ɪ"]] = -0.05
    for t in [6, 7, 8]:
        log_probs[t, vocab["p"]] = -0.05

    res_ok = forced_align_gop(log_probs, vocab, ["ʃ", "ɪ", "p"], accent_mode="standard")
    assert res_ok is not None
    score_ok, ph_ok = res_ok
    assert score_ok == 100.0
    assert all(p.correct for p in ph_ok)
    assert all(not p.unsure for p in ph_ok)

    # Test Indian English acceptance for dental /t/ when expected /θ/
    lp_th = np.full((6, len(vocab)), -8.0, dtype=np.float32)
    lp_th[0:3, vocab["t"]] = -0.05
    lp_th[3:6, vocab["ɪ"]] = -0.05
    res_std = forced_align_gop(lp_th, vocab, ["θ", "ɪ"], accent_mode="standard")
    res_ind = forced_align_gop(lp_th, vocab, ["θ", "ɪ"], accent_mode="indian_english")
    assert res_std[0] < res_ind[0]
    assert res_ind[0] == 100.0


def test_alternative_pronunciations_en_us_vs_en_gb():
    vocab = {"<pad>": 0, "w": 1, "ɔː": 2, "t": 3, "ə": 4, "ɾ": 5}
    lp = np.full((8, len(vocab)), -8.0, dtype=np.float32)
    lp[0:2, vocab["w"]] = -0.05
    lp[2:4, vocab["ɔː"]] = -0.05
    lp[4:6, vocab["t"]] = -0.05
    lp[6:8, vocab["ə"]] = -0.05

    alts = [
        ("en-us", [["w", "ɔː", "ɾ", "ə"]]),
        ("en-gb", [["w", "ɔː", "t", "ə"]]),
    ]
    sc, w_res, method, variety = score_with_alternatives(
        words=["water"],
        alternatives=alts,
        spoken=["w", "ɔː", "t", "ə"],
        log_probs=lp,
        vocab=vocab,
        accent_mode="standard",
    )
    assert method == "forced_alignment"
    assert variety == "en-gb"
    assert sc == 100.0
