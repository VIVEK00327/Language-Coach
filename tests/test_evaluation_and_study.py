"""Tests for evaluation split, metrics, Cohen's kappa, SUS scoring, and study mode."""
import pytest

from app import create_app
from evaluation.metrics import classification_metrics, percentile, roc_auc, std_dev
from evaluation.rating.agreement import cohen_kappa
from evaluation.split import assert_no_test_leakage
from evaluation.study_analysis import compute_sus_score


def test_split_leakage_guard_raises_on_overlap():
    assert_no_test_leakage(["english/a_ok_1.wav"], ["english/b_ok_2.wav"])
    with pytest.raises(AssertionError):
        assert_no_test_leakage(["english/a_ok_1.wav"], ["english/a_ok_1.wav"])


def test_classification_metrics_and_roc_auc():
    y_true = [1, 1, 0, 0]
    y_pred = [1, 0, 0, 0]
    m = classification_metrics(y_true, y_pred)
    assert m["accuracy"] == 0.75
    assert m["precision"] == 1.0
    assert m["recall"] == 0.5
    assert m["false_reject_rate"] == 0.0
    assert roc_auc([1, 1, 0, 0], [90.0, 80.0, 20.0, 10.0]) == 1.0
    assert percentile([10, 20, 30, 40], 50) == 25.0
    assert std_dev([50.0, 50.0]) == 0.0


def test_cohen_kappa_perfect_and_chance():
    assert cohen_kappa(["correct", "mispronounced"], ["correct", "mispronounced"]) == 1.0


def test_sus_scoring_known_answers():
    # All 5s: odd -> 4*5=20, even -> 0*5=0 -> 20*2.5 = 50.0
    assert compute_sus_score([5] * 10) == 50.0
    # Ideal: odd=5 (4), even=1 (4) -> 40*2.5 = 100.0
    assert compute_sus_score([5, 1, 5, 1, 5, 1, 5, 1, 5, 1]) == 100.0


def test_study_config_endpoint(monkeypatch):
    app = create_app()
    app.config["TESTING"] = True
    client = app.test_client()

    monkeypatch.setenv("STUDY_MODE", "1")
    res = client.get("/api/study/config")
    assert res.status_code == 200
    j = res.get_json()
    assert j["enabled"] is True
    assert len(j["pre_post_words"]) == 8
