"""Audio pronunciation pipeline benchmark & threshold calibration harness (Multilingual).

Scans `data/raw/bench/<language>/*.wav` (and falls back to `data/raw/bench/*.wav` for English)
for clips named:
  - <word>_ok_<n>.wav
  - <word>_bad-<spoken>_<n>.wav

Usage:
  python evaluation/audio_bench.py --lang english
  python evaluation/audio_bench.py --lang all
  python evaluation/audio_bench.py --ab-models --lang all
  python evaluation/audio_bench.py --calibrate --lang all
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import math
import os
from pathlib import Path
import re
import statistics
import sys
from typing import Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

from ml.languages import (
    DEFAULT_PHONEME_MODEL,
    MULTILINGUAL_PHONEME_MODEL,
    SUPPORTED_LANGUAGES,
    get_language_spec,
)
from ml.pipeline import assess
from ml.reference.reference_phonemes import get_reference_phonemes_per_word
from ml.scoring.scorer import forced_align_gop, load_thresholds, save_thresholds
from ml.speech.audio_utils import load_audio, preprocess_audio
from ml.speech.recognizer import recognize_phonemes, reset_model_cache

BENCH_DIR = PROJECT_ROOT / "data" / "raw" / "bench"
REPORT_DIR = PROJECT_ROOT / "docs" / "report"

_CLIP_PATTERN = re.compile(
    r"^(?P<word>.+?)_(?P<label>ok|bad)(?:-(?P<spoken>[^_]+))?_(?P<idx>\d+)$",
    re.IGNORECASE,
)


@dataclass
class BenchClip:
    path: Path
    filename: str
    target_word: str
    label: str
    intended_spoken: str
    rep_index: int


def parse_bench_filename(filename: str) -> Optional[BenchClip]:
    p = Path(filename)
    m = _CLIP_PATTERN.match(p.stem)
    if not m:
        return None
    word = m.group("word").replace("_", " ").strip().lower()
    label = m.group("label").lower()
    spoken = (m.group("spoken") or "").strip().lower()
    idx = int(m.group("idx"))
    return BenchClip(
        path=p,
        filename=p.name,
        target_word=word,
        label=label,
        intended_spoken=spoken,
        rep_index=idx,
    )


def discover_bench_clips(bench_dir: Path = BENCH_DIR, language: str = "english") -> List[BenchClip]:
    """Discover clips under `data/raw/bench/<language>/*.wav` (with root fallback for English)."""
    lang_dir = bench_dir / language.lower()
    candidates: List[Path] = []
    if lang_dir.exists():
        candidates.extend(sorted(lang_dir.glob("*.wav")))
    if language.lower() == "english" and bench_dir.exists():
        candidates.extend(sorted(bench_dir.glob("*.wav")))

    clips: List[BenchClip] = []
    seen = set()
    for wav in candidates:
        if wav in seen:
            continue
        seen.add(wav)
        parsed = parse_bench_filename(wav.name)
        if parsed is not None:
            parsed.path = wav
            clips.append(parsed)
    return clips


def percentile(values: List[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * (pct / 100.0)
    f = math.floor(k)
    c = math.ceil(k)
    if f == c:
        return ordered[int(k)]
    return ordered[f] * (c - k) + ordered[c] * (k - f)


def compute_separation(
    ok_scores: List[float], bad_scores: List[float], per_word: Dict[str, Dict[str, List[float]]]
) -> Dict[str, float]:
    mean_ok = statistics.mean(ok_scores) if ok_scores else 0.0
    mean_bad = statistics.mean(bad_scores) if bad_scores else 0.0
    gap = round(mean_ok - mean_bad, 2) if (ok_scores and bad_scores) else 0.0

    pair_wins = 0
    pair_total = 0
    for word, buckets in per_word.items():
        for o in buckets.get("ok", []):
            for b in buckets.get("bad", []):
                pair_total += 1
                if o > b:
                    pair_wins += 1

    win_rate = round(pair_wins / pair_total, 4) if pair_total > 0 else 0.0
    return {
        "mean_ok": round(mean_ok, 2),
        "mean_bad": round(mean_bad, 2),
        "separation_gap": gap,
        "pair_wins": pair_wins,
        "pair_total": pair_total,
        "pair_win_rate": win_rate,
    }


def balanced_accuracy_metrics(y_true: List[bool], y_pred: List[bool]) -> Dict[str, float]:
    tp = sum(1 for t, p in zip(y_true, y_pred) if t and p)
    fn = sum(1 for t, p in zip(y_true, y_pred) if t and not p)
    tn = sum(1 for t, p in zip(y_true, y_pred) if not t and not p)
    fp = sum(1 for t, p in zip(y_true, y_pred) if not t and p)

    tpr = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    tnr = tn / (tn + fp) if (tn + fp) > 0 else 0.0
    bal_acc = 0.5 * (tpr + tnr) if ((tp + fn) > 0 and (tn + fp) > 0) else (tpr or tnr)
    return {
        "tp": tp,
        "fn": fn,
        "tn": tn,
        "fp": fp,
        "balanced_accuracy": round(bal_acc, 4),
    }


def _extract_spoken_phonemes(result_dict: dict) -> str:
    tokens: List[str] = []
    for w in result_dict.get("words", []):
        for p in w.get("phonemes", []):
            sp = p.get("spoken")
            if sp:
                tokens.append(str(sp))
    return " ".join(tokens) if tokens else "(none)"


def run_benchmark(
    bench_dir: Path = BENCH_DIR,
    report_dir: Path = REPORT_DIR,
    total_runs: int = 3,
    warmup_runs: int = 1,
    phase_label: str = "Benchmark",
    language: str = "english",
    accent_mode: str = "standard",
) -> Tuple[Path, dict]:
    (bench_dir / language).mkdir(parents=True, exist_ok=True)
    clips = discover_bench_clips(bench_dir, language=language)
    today = datetime.now().strftime("%Y-%m-%d")
    report_dir.mkdir(parents=True, exist_ok=True)
    report_path = report_dir / f"bench_{today}.md"

    mode_str = "mock (USE_MOCK_ML=1)" if os.getenv("USE_MOCK_ML", "0") in ("1", "true", "True") else "real (USE_MOCK_ML=0)"
    model_used = get_language_spec(language).get_model_name()

    if not clips:
        summary = {
            "language": language,
            "model": model_used,
            "clip_count": 0,
            "mode": mode_str,
            "p50_sec": 0.0,
            "p90_sec": 0.0,
            "separation": {"mean_ok": 0.0, "mean_bad": 0.0, "separation_gap": 0.0, "pair_wins": 0, "pair_total": 0, "pair_win_rate": 0.0},
            "mean_repeat_std": 0.0,
        }
        empty_md = [
            f"## {phase_label} — `{language}` ({today})",
            "",
            f"- **Mode:** `{mode_str}` | **Model:** `{model_used}`",
            f"- **Directory Scanned:** `data/raw/bench/{language}/`",
            "- **Status:** **NO CLIPS FOUND** — add `<word>_ok_<n>.wav` and `<word>_bad-<spoken>_<n>.wav` clips to measure real latency and separation.",
        ]
        section_md = "\n".join(empty_md) + "\n"
        if report_path.exists():
            report_path.write_text(report_path.read_text(encoding="utf-8").rstrip() + "\n\n---\n\n" + section_md, encoding="utf-8")
        else:
            report_path.write_text(section_md, encoding="utf-8")
        return report_path, summary

    file_rows = []
    all_totals: List[float] = []
    all_repeat_stds: List[float] = []
    ok_scores: List[float] = []
    bad_scores: List[float] = []
    per_word: Dict[str, Dict[str, List[float]]] = {}

    for clip in clips:
        counted_scores: List[float] = []
        counted_prep: List[float] = []
        counted_rec: List[float] = []
        counted_ref: List[float] = []
        counted_scoring: List[float] = []
        counted_total: List[float] = []
        last_spoken_str = "(none)"
        last_heard_text = "—"
        last_method = "—"

        for run_idx in range(total_runs):
            res = assess(str(clip.path), clip.target_word, language, accent_mode=accent_mode).to_dict()
            timing = res.get("timing", {})
            if run_idx < warmup_runs:
                continue

            t_prep = float(timing.get("audio_prep_sec", 0.0))
            t_ref = float(timing.get("reference_sec", 0.0))
            t_rec = float(timing.get("recognizer_sec", 0.0))
            t_sc = float(timing.get("scoring_sec", 0.0))
            t_tot = float(timing.get("total_sec", t_prep + t_ref + t_rec + t_sc))

            counted_scores.append(float(res.get("overall_score", 0.0)))
            counted_prep.append(t_prep)
            counted_ref.append(t_ref)
            counted_rec.append(t_rec)
            counted_scoring.append(t_sc)
            counted_total.append(t_tot)
            all_totals.append(t_tot)

            last_spoken_str = _extract_spoken_phonemes(res)
            if res.get("heard_text"):
                last_heard_text = str(res["heard_text"])
            last_method = str(res.get("scoring_method", "—"))

        mean_score = statistics.mean(counted_scores) if counted_scores else 0.0
        std_score = statistics.stdev(counted_scores) if len(counted_scores) > 1 else 0.0
        all_repeat_stds.append(std_score)

        per_word.setdefault(clip.target_word, {"ok": [], "bad": []})
        per_word[clip.target_word][clip.label].append(mean_score)
        (ok_scores if clip.label == "ok" else bad_scores).append(mean_score)

        file_rows.append({
            "file": clip.filename,
            "word": clip.target_word,
            "label": clip.label if not clip.intended_spoken else f"bad ({clip.intended_spoken})",
            "spoken_ipa": last_spoken_str,
            "heard_text": last_heard_text,
            "method": last_method,
            "mean_score": round(mean_score, 1),
            "std_score": round(std_score, 2),
            "prep_s": round(statistics.mean(counted_prep), 4),
            "rec_s": round(statistics.mean(counted_rec), 4),
            "ref_s": round(statistics.mean(counted_ref), 4),
            "score_s": round(statistics.mean(counted_scoring), 4),
            "total_s": round(statistics.mean(counted_total), 4),
        })

    sep = compute_separation(ok_scores, bad_scores, per_word)
    p50_tot = round(percentile(all_totals, 50), 4)
    p90_tot = round(percentile(all_totals, 90), 4)
    mean_repeat_std = round(statistics.mean(all_repeat_stds), 2) if all_repeat_stds else 0.0

    lines = [
        f"## {phase_label} — `{language}` ({today})",
        "",
        f"- **Timestamp:** {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} | **Model:** `{model_used}` | **Accent:** `{accent_mode}`",
        f"- **Clips Evaluated:** {len(clips)} ({total_runs} runs/clip: {warmup_runs} warm-up + {total_runs - warmup_runs} counted)",
        "",
        "| File | Target | Type | Spoken IPA | Heard Text | Method | Score (Mean ± Std) | Prep (s) | Rec (s) | Ref (s) | Score (s) | Total (s) |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for row in file_rows:
        lines.append(
            f"| `{row['file']}` | {row['word']} | {row['label']} | `{row['spoken_ipa']}` | {row['heard_text']} | "
            f"{row['method']} | {row['mean_score']:.1f} ± {row['std_score']:.2f} | {row['prep_s']:.4f} | "
            f"{row['rec_s']:.4f} | {row['ref_s']:.4f} | {row['score_s']:.4f} | {row['total_s']:.4f} |"
        )

    lines.extend([
        "",
        f"- **p50 Total Latency:** `{p50_tot:.4f} s` | **p90:** `{p90_tot:.4f} s` | **Repeat Std:** `{mean_repeat_std:.2f}` pts",
        f"- **Separation (OK - Bad):** `{sep['separation_gap']:+.2f}` pts (`{sep['mean_ok']:.2f}` vs `{sep['mean_bad']:.2f}`), Win rate: `{sep['pair_wins']}/{sep['pair_total']}` ({sep['pair_win_rate'] * 100:.1f}%)",
    ])

    section_md = "\n".join(lines) + "\n"
    if report_path.exists():
        report_path.write_text(report_path.read_text(encoding="utf-8").rstrip() + "\n\n---\n\n" + section_md, encoding="utf-8")
    else:
        report_path.write_text(section_md, encoding="utf-8")

    return report_path, {
        "language": language,
        "model": model_used,
        "clip_count": len(clips),
        "mode": mode_str,
        "p50_sec": p50_tot,
        "p90_sec": p90_tot,
        "mean_repeat_std": mean_repeat_std,
        "separation": sep,
    }


def calibrate_thresholds_from_clips(bench_dir: Path = BENCH_DIR, language: str = "english") -> Optional[dict]:
    clips = discover_bench_clips(bench_dir, language=language)
    if not clips:
        print(f"[{language}] Calibration skipped: 0 clips in data/raw/bench/{language}/.")
        return None

    cached_inputs = []
    for c in clips:
        raw = load_audio(c.path, sr=16_000)
        normed, q = preprocess_audio(raw, sr=16_000)
        if not q["ok"]:
            continue
        _, _, log_probs, vocab = recognize_phonemes(
            str(c.path), language, audio_array=normed, return_details=True
        )
        if log_probs is None or not vocab:
            continue
        ref_words = get_reference_phonemes_per_word(c.target_word, language)
        flat_ref = [ph for w in ref_words for ph in w]
        cached_inputs.append((c, log_probs, vocab, flat_ref))

    if not cached_inputs:
        print(f"[{language}] Calibration skipped: no usable real acoustic tensors (ensure USE_MOCK_ML=0).")
        return None

    cfg = load_thresholds(language=language)
    best_bal = -1.0
    best_params = (-2.2, -1.2, 72.0)
    best_metrics = None

    for lp_th in [-3.2, -2.8, -2.5, -2.2, -1.9, -1.6]:
        for mg_th in [-2.0, -1.6, -1.2, -0.8, -0.4]:
            for pass_th in [65.0, 70.0, 75.0, 80.0]:
                trial_cfg = {
                    "version": cfg.get("version", 1),
                    "word_pass_min": pass_th,
                    "accents": {
                        "standard": {
                            "gop_mean_logp_min": lp_th,
                            "gop_margin_min": mg_th,
                            "accept_accent_variants": False,
                        }
                    },
                }
                y_true, y_pred = [], []
                for clip, lp, vocab, flat_ref in cached_inputs:
                    aligned = forced_align_gop(
                        lp, vocab, flat_ref, accent_mode="standard", thresholds=trial_cfg, language=language
                    )
                    score = aligned[0] if aligned else 0.0
                    y_true.append(clip.label == "ok")
                    y_pred.append(score >= pass_th)

                m = balanced_accuracy_metrics(y_true, y_pred)
                if m["balanced_accuracy"] > best_bal:
                    best_bal = m["balanced_accuracy"]
                    best_params = (lp_th, mg_th, pass_th)
                    best_metrics = m

    cfg["language"] = language
    cfg["calibration_status"] = f"calibrated_{datetime.now().strftime('%Y-%m-%d')}"
    cfg["word_pass_min"] = best_params[2]
    cfg.setdefault("accents", {}).setdefault("standard", {})
    cfg["accents"]["standard"]["gop_mean_logp_min"] = best_params[0]
    cfg["accents"]["standard"]["gop_margin_min"] = best_params[1]
    out_path = save_thresholds(cfg, language=language)

    print(f"[{language}] Calibrated thresholds saved to {out_path}:")
    print(f"  gop_mean_logp_min={best_params[0]}, gop_margin_min={best_params[1]}, word_pass_min={best_params[2]}")
    print(f"  Confusion Matrix (OK=Positive): TP={best_metrics['tp']} FN={best_metrics['fn']} | FP={best_metrics['fp']} TN={best_metrics['tn']}")
    print(f"  Balanced Accuracy: {best_metrics['balanced_accuracy']*100:.1f}%")
    return best_metrics


def main() -> int:
    parser = argparse.ArgumentParser(description="Multilingual benchmark & calibration harness.")
    parser.add_argument("--lang", default="english", choices=SUPPORTED_LANGUAGES + ["all"])
    parser.add_argument("--phase", default="Multilingual Benchmark")
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--accent", default="standard", choices=["standard", "lenient", "indian_english"])
    parser.add_argument("--ab-models", action="store_true", help="Compare lv-60 vs xlsr-53 per language")
    parser.add_argument("--ab-denoise", action="store_true", help="Compare USE_DENOISE=0 vs USE_DENOISE=1")
    parser.add_argument("--ab-quant", action="store_true", help="Compare float32 vs int8 quantization")
    parser.add_argument("--calibrate", action="store_true", help="Calibrate per-language thresholds JSON")
    args = parser.parse_args()

    target_langs = ["english", "hindi", "french"] if args.lang == "all" else [args.lang]

    for lang in target_langs:
        if args.calibrate:
            calibrate_thresholds_from_clips(language=lang)
            continue

        if args.ab_models:
            for m_label, repo in [("lv-60", DEFAULT_PHONEME_MODEL), ("xlsr-53", MULTILINGUAL_PHONEME_MODEL)]:
                os.environ[f"PHONEME_MODEL_{lang.upper()}"] = repo
                reset_model_cache()
                _, summary = run_benchmark(
                    phase_label=f"A/B Model {m_label} ({repo})",
                    total_runs=args.runs,
                    language=lang,
                    accent_mode=args.accent,
                )
                print(f"[{lang} | {m_label}]:", summary)
            continue

        if args.ab_denoise:
            for val in ["0", "1"]:
                os.environ["USE_DENOISE"] = val
                _, summary = run_benchmark(
                    phase_label=f"A/B Denoise={val}", total_runs=args.runs, language=lang, accent_mode=args.accent
                )
                print(f"[{lang} | denoise={val}]:", summary)
            continue

        if args.ab_quant:
            for val in ["0", "1"]:
                os.environ["USE_INT8_QUANTIZATION"] = val
                reset_model_cache()
                _, summary = run_benchmark(
                    phase_label=f"A/B Int8={val}", total_runs=args.runs, language=lang, accent_mode=args.accent
                )
                print(f"[{lang} | int8={val}]:", summary)
            continue

        rp, summary = run_benchmark(
            total_runs=max(2, args.runs),
            warmup_runs=1,
            phase_label=args.phase,
            language=lang,
            accent_mode=args.accent,
        )
        print(f"[{lang}] Report: {rp} | Summary: {summary}")

    return 0


if __name__ == "__main__":
    sys.exit(main())
