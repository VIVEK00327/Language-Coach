"""Run reproducible evaluation over ONLY the test split (Phase A)."""
import argparse
import csv
from datetime import date
import json
import os
from pathlib import Path
import platform
import sys
import time
from typing import List

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from evaluation.metrics import classification_metrics, percentile, roc_auc, std_dev
from evaluation.split import BENCH_DIR, SPLIT_PATH, _parse_label

METHODS = ("baseline_alignment", "gop", "gop+denoise", "gop+whisper", "default")
EVAL_OUT_DIR = ROOT / "docs" / "report" / "evaluation"


def _machine_info() -> str:
    try:
        import torch
        torch_v = torch.__version__
    except Exception:
        torch_v = "unknown"
    return f"CPU={platform.processor() or platform.machine()}, Python={platform.python_version()}, torch={torch_v}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate pronunciation pipeline on test split.")
    parser.add_argument("--language", required=True)
    parser.add_argument("--method", choices=METHODS, default="default")
    parser.add_argument("--threshold", type=float, default=70.0)
    args = parser.parse_args()

    if not SPLIT_PATH.exists():
        print("No evaluation/split.json found. Run `python evaluation/split.py` first.")
        return

    split = json.loads(SPLIT_PATH.read_text(encoding="utf-8"))
    test_keys: List[str] = (split.get(args.language.lower()) or {}).get("test", [])
    if not test_keys:
        print(f"No test clips found for '{args.language}' in {SPLIT_PATH}.")
        return

    if args.method == "gop+denoise":
        os.environ["USE_DENOISE"] = "1"
    elif args.method == "gop":
        os.environ["USE_DENOISE"] = "0"

    from ml.pipeline import assess

    rows = []
    y_true, y_pred, err_scores, latencies = [], [], [], []
    per_word_scores = {}

    for key in test_keys:
        wav_path = BENCH_DIR / key
        if not wav_path.exists():
            continue
        word, label = _parse_label(wav_path.stem)
        t0 = time.perf_counter()
        res = assess(str(wav_path), word, args.language).to_dict()
        dt = time.perf_counter() - t0
        score = float(res["overall_score"])
        latencies.append(dt)
        y_true.append(1 if label == "bad" else 0)
        y_pred.append(1 if score < args.threshold else 0)
        err_scores.append(100.0 - score)
        per_word_scores.setdefault(word, []).append(score)
        rows.append({
            "clip": key, "word": word, "label": label,
            "score": round(score, 2), "latency_sec": round(dt, 3),
        })

    if not rows:
        print("No readable test WAV files found on disk.")
        return

    metrics = classification_metrics(y_true, y_pred)
    auc = roc_auc(y_true, err_scores)
    ok_scores = [r["score"] for r in rows if r["label"] == "ok"]
    bad_scores = [r["score"] for r in rows if r["label"] == "bad"]
    sep = (sum(ok_scores) / len(ok_scores) - sum(bad_scores) / len(bad_scores)) if (ok_scores and bad_scores) else 0.0

    EVAL_OUT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = date.today().isoformat()
    csv_path = EVAL_OUT_DIR / f"{args.language}_{args.method}_{stamp}.csv"
    md_path = EVAL_OUT_DIR / f"{args.language}_{args.method}_{stamp}.md"

    with csv_path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["clip", "word", "label", "score", "latency_sec"])
        writer.writeheader()
        writer.writerows(rows)

    md_lines = [
        f"# Evaluation: {args.language} ({args.method}) — {stamp}",
        f"- **Machine:** {_machine_info()}",
        f"- **Test clips:** {len(rows)} | **Threshold:** {args.threshold}",
        f"- **Accuracy:** {metrics['accuracy']} | **Precision:** {metrics['precision']} | **Recall:** {metrics['recall']} | **F1:** {metrics['f1']}",
        f"- **False-Reject Rate (correct speech):** {metrics['false_reject_rate']}",
        f"- **Separation (ok - bad):** {sep:.2f} | **ROC AUC:** {auc}",
        f"- **Latency:** p50={percentile(latencies, 50):.3f}s, p90={percentile(latencies, 90):.3f}s",
        "",
        "| Word | N | Mean Score | Std Dev |",
        "|---|---|---|---|",
    ]
    for w, scs in sorted(per_word_scores.items()):
        md_lines.append(f"| {w} | {len(scs)} | {sum(scs)/len(scs):.1f} | {std_dev(scs)} |")

    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")
    print(f"Wrote {md_path} and {csv_path}")


if __name__ == "__main__":
    main()
