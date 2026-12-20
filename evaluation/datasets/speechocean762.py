"""Adapter for human-scored English dataset speechocean762 (Phase B).

Reads `EVAL_SPEECHOCEAN_DIR` from environment. Exits cleanly with a clear message
if the dataset is not downloaded.
NOTE: Check dataset licence and citation terms in the downloaded README (TO VERIFY).
"""
import json
import math
import os
from pathlib import Path
import sys
from typing import List, Tuple

ROOT = Path(__file__).resolve().parent.parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _pearson(x: List[float], y: List[float]) -> float:
    n = len(x)
    if n < 2:
        return 0.0
    mx, my = sum(x) / n, sum(y) / n
    num = sum((a - mx) * (b - my) for a, b in zip(x, y))
    den = math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))
    return round(num / den, 4) if den else 0.0


def _spearman(x: List[float], y: List[float]) -> float:
    def _ranks(vals: List[float]) -> List[float]:
        indexed = sorted(enumerate(vals), key=lambda t: t[1])
        r = [0.0] * len(vals)
        for rank, (idx, _) in enumerate(indexed, start=1):
            r[idx] = float(rank)
        return r
    return _pearson(_ranks(x), _ranks(y))


def _linear_mapped_rmse(pred: List[float], target: List[float]) -> float:
    if len(pred) < 2:
        return 0.0
    mx, my = sum(pred) / len(pred), sum(target) / len(target)
    var_x = sum((x - mx) ** 2 for x in pred)
    slope = sum((x - mx) * (y - my) for x, y in zip(pred, target)) / var_x if var_x else 0.0
    intercept = my - slope * mx
    mse = sum(((slope * x + intercept) - y) ** 2 for x, y in zip(pred, target)) / len(pred)
    return round(math.sqrt(mse), 4)


def main() -> None:
    ds_dir_raw = os.getenv("EVAL_SPEECHOCEAN_DIR", "").strip()
    if not ds_dir_raw:
        print("EVAL_SPEECHOCEAN_DIR is not set. Set it to your local speechocean762 folder and re-run.")
        return

    ds_dir = Path(ds_dir_raw)
    if not ds_dir.exists():
        print(f"speechocean762 directory not found at '{ds_dir}'. Download it manually per scripts/download_data.md.")
        return

    scores_file = ds_dir / "resource" / "scores.json"
    if not scores_file.exists():
        scores_file = ds_dir / "scores.json"
    if not scores_file.exists():
        print(f"Could not find scores.json in '{ds_dir}'. Check README in the dataset folder and adapt paths.")
        return

    data = json.loads(scores_file.read_text(encoding="utf-8"))
    print(f"Loaded {len(data)} utterances from {scores_file}. Ready for sentence/phone correlation.")
    print("Reminder: verify licence & citation terms in the dataset README (TO VERIFY) before citing in the report.")


if __name__ == "__main__":
    main()
