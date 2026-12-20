"""Fixed stratified 60/40 calibration/test split for benchmark clips (Phase A).

Saves `evaluation/split.json` using relative `<language>/<filename>` keys (no personal paths).
"""
import argparse
import json
import random
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
BENCH_DIR = ROOT / "data" / "raw" / "bench"
SPLIT_PATH = ROOT / "evaluation" / "split.json"


def _parse_label(stem: str) -> Tuple[str, str]:
    parts = stem.split("_")
    word = parts[0] if parts else stem
    label = "bad" if (len(parts) >= 2 and parts[1].startswith("bad")) else "ok"
    return word, label


def build_split(seed: int = 42, calib_ratio: float = 0.6) -> Dict[str, Dict[str, List[str]]]:
    rng = random.Random(seed)
    split: Dict[str, Dict[str, List[str]]] = {}
    if not BENCH_DIR.exists():
        return split

    for lang_dir in sorted(BENCH_DIR.iterdir()):
        if not lang_dir.is_dir():
            continue
        lang = lang_dir.name.lower()
        buckets: Dict[Tuple[str, str], List[str]] = {}
        for wav in sorted(lang_dir.glob("*.wav")):
            key = f"{lang}/{wav.name}"
            buckets.setdefault(_parse_label(wav.stem), []).append(key)

        calib, test = [], []
        for _, items in sorted(buckets.items()):
            shuffled = list(items)
            rng.shuffle(shuffled)
            n_cal = max(1, int(round(len(shuffled) * calib_ratio))) if len(shuffled) > 1 else len(shuffled)
            calib.extend(shuffled[:n_cal])
            test.extend(shuffled[n_cal:])
        split[lang] = {"calibration": sorted(calib), "test": sorted(test)}
    return split


def assert_no_test_leakage(calib_clips: List[str], test_clips: List[str]) -> None:
    overlap = set(calib_clips) & set(test_clips)
    if overlap:
        raise AssertionError(f"Data leakage detected: test clips in calibration: {sorted(overlap)}")


def save_split(split: Dict[str, Dict[str, List[str]]], path: Path = SPLIT_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(split, indent=2), encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate stratified 60/40 calibration/test split.")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    split = build_split(seed=args.seed)
    for lang, d in split.items():
        assert_no_test_leakage(d["calibration"], d["test"])
        print(f"{lang}: calibration={len(d['calibration'])}, test={len(d['test'])}")
    save_split(split)
    print(f"Saved {SPLIT_PATH}")


if __name__ == "__main__":
    main()
