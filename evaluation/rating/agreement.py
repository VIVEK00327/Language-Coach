"""Compute Cohen's kappa and list rater disagreements (Phase C)."""
import argparse
import csv
from typing import Dict, List, Tuple


def cohen_kappa(labels_a: List[str], labels_b: List[str]) -> float:
    """Compute unweighted Cohen's kappa between two equal-length label lists."""
    n = len(labels_a)
    if n == 0 or n != len(labels_b):
        return 0.0
    cats = sorted(set(labels_a) | set(labels_b))
    po = sum(1 for a, b in zip(labels_a, labels_b) if a == b) / n
    pe = sum((labels_a.count(c) / n) * (labels_b.count(c) / n) for c in cats)
    if pe >= 1.0:
        return 1.0 if po == 1.0 else 0.0
    return round((po - pe) / (1.0 - pe), 4)


def _load_ratings(path: str) -> Dict[str, str]:
    with open(path, encoding="utf-8") as f:
        return {r["clip_id"]: r["rating"].strip().lower() for r in csv.DictReader(f) if r.get("rating")}


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute inter-rater Cohen's kappa.")
    parser.add_argument("--rater-a", required=True)
    parser.add_argument("--rater-b", required=True)
    args = parser.parse_args()
    ra = _load_ratings(args.rater_a)
    rb = _load_ratings(args.rater_b)
    common = sorted(set(ra) & set(rb))
    la = [ra[k] for k in common]
    lb = [rb[k] for k in common]
    print(f"Common clips: {len(common)} | Cohen's kappa: {cohen_kappa(la, lb)}")
    disagreements = [(k, ra[k], rb[k]) for k in common if ra[k] != rb[k]]
    for k, a, b in disagreements:
        print(f"  Disagreement: {k} -> A={a}, B={b}")


if __name__ == "__main__":
    main()
