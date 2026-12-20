"""Analyze exported study attempts CSV and SUS questionnaire CSV (Phase D)."""
import argparse
import csv
import math
from typing import Dict, List


def compute_sus_score(responses: List[int]) -> float:
    """Compute standard 0-100 SUS score from 10 1-5 responses."""
    if len(responses) != 10:
        raise ValueError("SUS requires exactly 10 responses.")
    total = 0
    for idx, val in enumerate(responses, start=1):
        total += (val - 1) if (idx % 2 == 1) else (5 - val)
    return round(total * 2.5, 2)


def main() -> None:
    parser = argparse.ArgumentParser(description="Analyze user study SUS and pre/post scores.")
    parser.add_argument("--sus-csv", required=True)
    parser.add_argument("--attempts-csv", required=True)
    args = parser.parse_args()

    sus_scores: List[float] = []
    themes: List[str] = []
    with open(args.sus_csv, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            vals = [int(row[f"q{i}"]) for i in range(1, 11)]
            sus_scores.append(compute_sus_score(vals))
            note = (row.get("improve_note") or "").strip()
            if note:
                themes.append(note)

    mean_sus = sum(sus_scores) / len(sus_scores) if sus_scores else 0.0
    sd_sus = math.sqrt(sum((s - mean_sus) ** 2 for s in sus_scores) / max(1, len(sus_scores) - 1)) if len(sus_scores) > 1 else 0.0
    print(f"SUS N={len(sus_scores)} | Mean={mean_sus:.2f} | SD={sd_sus:.2f} (Published SUS bands: TO VERIFY)")

    pre_scores: List[float] = []
    post_scores: List[float] = []
    with open(args.attempts_csv, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row.get("mode") == "pre":
                pre_scores.append(float(row["score"]))
            elif row.get("mode") == "post":
                post_scores.append(float(row["score"]))

    pre_m = sum(pre_scores) / len(pre_scores) if pre_scores else 0.0
    post_m = sum(post_scores) / len(post_scores) if post_scores else 0.0
    print(f"Pre mean={pre_m:.2f} (n={len(pre_scores)}) | Post mean={post_m:.2f} (n={len(post_scores)})")
    print("Note: A small-sample short session cannot prove long-term effectiveness.")
    if themes:
        print("Free-text themes:")
        for t in themes:
            print(f"  - {t}")


if __name__ == "__main__":
    main()
