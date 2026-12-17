"""Tests for evaluation/audio_bench.py metrics and filename parsing."""
from evaluation.audio_bench import parse_bench_filename, percentile, compute_separation, balanced_accuracy_metrics


def test_parse_bench_filename():
    ok = parse_bench_filename("ship_ok_1.wav")
    assert ok is not None
    assert ok.target_word == "ship"
    assert ok.label == "ok"
    assert ok.intended_spoken == ""
    assert ok.rep_index == 1

    bad = parse_bench_filename("ship_bad-sip_2.wav")
    assert bad is not None
    assert bad.target_word == "ship"
    assert bad.label == "bad"
    assert bad.intended_spoken == "sip"
    assert bad.rep_index == 2

    invalid = parse_bench_filename("random_clip.wav")
    assert invalid is None


def test_percentile_and_separation():
    assert percentile([1.0, 2.0, 3.0, 4.0], 50) == 2.5
    assert round(percentile([1.0, 2.0, 3.0, 4.0], 90), 2) == 3.7

    sep = compute_separation(
        ok_scores=[90.0, 80.0],
        bad_scores=[50.0, 60.0],
        per_word={"ship": {"ok": [90.0, 80.0], "bad": [50.0, 60.0]}},
    )
    assert sep["separation_gap"] == 30.0
    assert sep["pair_wins"] == 4
    assert sep["pair_total"] == 4
    assert sep["pair_win_rate"] == 1.0

    ba = balanced_accuracy_metrics([True, True, False, False], [True, False, False, False])
    assert ba["tp"] == 1
    assert ba["fn"] == 1
    assert ba["tn"] == 2
    assert ba["fp"] == 0
    assert ba["balanced_accuracy"] == 0.75
