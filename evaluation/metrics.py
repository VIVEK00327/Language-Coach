"""Pure-NumPy evaluation metrics: classification, ROC AUC, percentiles, consistency."""
import math
from typing import Dict, List


def classification_metrics(y_true: List[int], y_pred: List[int]) -> Dict[str, object]:
    """Compute binary metrics where 1 = mispronounced (positive) and 0 = correct (negative)."""
    tp = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 1)
    fp = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 1)
    tn = sum(1 for t, p in zip(y_true, y_pred) if t == 0 and p == 0)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t == 1 and p == 0)
    total = len(y_true)
    acc = (tp + tn) / total if total else 0.0
    prec = tp / (tp + fp) if (tp + fp) else 0.0
    rec = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = (2 * prec * rec / (prec + rec)) if (prec + rec) else 0.0
    frr = fp / (fp + tn) if (fp + tn) else 0.0  # False-reject rate on correct speech
    return {
        "accuracy": round(acc, 4),
        "precision": round(prec, 4),
        "recall": round(rec, 4),
        "f1": round(f1, 4),
        "false_reject_rate": round(frr, 4),
        "confusion_matrix": {"tp": tp, "fp": fp, "tn": tn, "fn": fn},
    }


def roc_auc(y_true: List[int], y_scores: List[float]) -> float:
    """Compute exact ROC AUC using rank-sum (Mann-Whitney U) without external deps.

    Higher `y_scores` should correspond to `y_true == 1` (e.g. error_score = 100 - overall_score).
    """
    pos = [s for t, s in zip(y_true, y_scores) if t == 1]
    neg = [s for t, s in zip(y_true, y_scores) if t == 0]
    if not pos or not neg:
        return 0.0
    wins = 0.0
    for p in pos:
        for n in neg:
            if p > n:
                wins += 1.0
            elif p == n:
                wins += 0.5
    return round(wins / (len(pos) * len(neg)), 4)


def percentile(values: List[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    k = (len(s) - 1) * (p / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return float(s[int(k)])
    return float(s[f] * (c - k) + s[c] * (k - f))


def std_dev(values: List[float]) -> float:
    if len(values) < 2:
        return 0.0
    mean = sum(values) / len(values)
    var = sum((v - mean) ** 2 for v in values) / (len(values) - 1)
    return round(math.sqrt(var), 3)
