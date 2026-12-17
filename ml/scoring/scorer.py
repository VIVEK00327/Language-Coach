"""Align expected vs spoken phonemes, run CTC forced-alignment GOP, and generate decisive feedback.
OWNER: Role 3.

Features (R3-03, R3-04, R3-05, Phase 3/4):
1. Centralized thresholds config (`ml/scoring/thresholds.json`) loaded via `load_thresholds()`.
2. Primary method: CTC Viterbi Forced-Alignment Goodness-of-Pronunciation (GOP) using
   wav2vec2 log-probabilities (mean log-posterior + margin vs best competing phoneme).
3. Fallback method: weighted SequenceMatcher alignment (`scoring_method="sequence_matcher"`).
4. Target accent modes: `standard` (strict default), `lenient`, and `indian_english`.
5. Alternative references (`en-us`, `en-gb`), selecting best match.
6. Decisive correct/wrong results (no "unsure" in UI or feedback; confidence retained internally),
   with concise 1-line-per-problem-word feedback combining Faster-Whisper heard_text when available.
"""
from difflib import SequenceMatcher
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from ml.contracts import PhonemeResult, WordResult
from ml.reference.phoneme_map import normalize_phonemes

THRESHOLDS_PATH = Path(__file__).resolve().parent / "thresholds.json"

DEFAULT_THRESHOLDS: Dict[str, Any] = {
    "version": 1,
    "calibration_status": "default",
    "word_pass_min": 72.0,
    "accents": {
        "standard": {
            "gop_mean_logp_min": -2.2,
            "gop_margin_min": -1.2,
            "accept_accent_variants": False,
        },
        "lenient": {
            "gop_mean_logp_min": -3.1,
            "gop_margin_min": -2.0,
            "accept_accent_variants": True,
        },
        "indian_english": {
            "gop_mean_logp_min": -2.6,
            "gop_margin_min": -1.5,
            "accept_accent_variants": True,
        },
    },
}

_SIMILAR_PAIRS_RAW = [
    ("p", "b"), ("t", "d"), ("k", "g"),
    ("s", "z"), ("f", "v"), ("θ", "ð"),
    ("ʃ", "ʒ"), ("tʃ", "dʒ"), ("ʧ", "ʤ"),
    ("s", "ʃ"), ("z", "ʒ"), ("s", "θ"), ("z", "ð"),
    ("tʃ", "ʃ"), ("dʒ", "ʒ"), ("t", "θ"), ("d", "ð"),
    ("ɾ", "t"), ("ɾ", "d"), ("r", "ɾ"),
    ("i", "ɪ"), ("iː", "ɪ"), ("u", "ʊ"), ("uː", "ʊ"),
    ("e", "ɛ"), ("eɪ", "e"), ("eɪ", "ɛ"),
    ("ə", "ʌ"), ("æ", "a"), ("æ", "ɛ"),
    ("o", "ɔ"), ("oʊ", "o"), ("oʊ", "ɔ"), ("ɑ", "ɔ"), ("ɑː", "ɔ"),
    ("w", "v"), ("l", "r"), ("m", "n"),
]
SIMILAR_PAIRS = {frozenset((a, b)) for a, b in _SIMILAR_PAIRS_RAW}

# Accepted intelligible phonetic variants when accent mode permits
_ACCENT_EQUIVALENTS: Dict[str, Dict[str, List[str]]] = {
    "indian_english": {
        "θ": ["θ", "t", "t̪"],
        "ð": ["ð", "d", "d̪"],
        "v": ["v", "w", "ʋ"],
        "w": ["w", "v", "ʋ"],
        "t": ["t", "ʈ", "ɾ", "t̪"],
        "d": ["d", "ɖ", "ɾ", "d̪"],
        "r": ["r", "ɹ", "ɾ"],
        "ɹ": ["ɹ", "r", "ɾ"],
        "ɾ": ["ɾ", "t", "d", "r"],
        "ɔː": ["ɔː", "ɔ", "ɒ", "ɑː"],
        "oʊ": ["oʊ", "oː", "o"],
        "eɪ": ["eɪ", "eː", "e"],
    },
    "lenient": {
        "θ": ["θ", "t", "s"],
        "ð": ["ð", "d", "z"],
        "v": ["v", "w"],
        "w": ["w", "v"],
        "ɾ": ["ɾ", "t", "d", "r"],
        "iː": ["iː", "i", "ɪ"],
        "ɪ": ["ɪ", "i", "iː"],
        "uː": ["uː", "u", "ʊ"],
        "ʊ": ["ʊ", "u", "uː"],
    },
}


def load_thresholds(path: Optional[Path] = None) -> Dict[str, Any]:
    """Load scoring decision thresholds from centralized JSON config."""
    cfg_path = Path(path) if path else THRESHOLDS_PATH
    if not cfg_path.exists():
        return json.loads(json.dumps(DEFAULT_THRESHOLDS))
    try:
        loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
        if isinstance(loaded, dict) and "accents" in loaded:
            return loaded
    except Exception:
        pass
    return json.loads(json.dumps(DEFAULT_THRESHOLDS))


def save_thresholds(config: Dict[str, Any], path: Optional[Path] = None) -> Path:
    """Persist calibrated thresholds JSON cleanly."""
    cfg_path = Path(path) if path else THRESHOLDS_PATH
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return cfg_path


def get_similarity_weight(expected: Optional[str], spoken: Optional[str]) -> float:
    """Return phonetic similarity weight in [0.0, 1.0]."""
    if expected is None or spoken is None:
        return 0.0
    if expected == spoken:
        return 1.0

    e_clean = expected.replace("ː", "").replace(":", "")
    s_clean = spoken.replace("ː", "").replace(":", "")
    if e_clean == s_clean and e_clean:
        return 0.8

    if (
        frozenset((expected, spoken)) in SIMILAR_PAIRS
        or frozenset((e_clean, s_clean)) in SIMILAR_PAIRS
    ):
        return 0.5

    return 0.0


def _resolve_vocab_ids(symbol: str, vocab: Dict[str, int], accent_mode: str, accept_variants: bool) -> List[int]:
    """Resolve an IPA symbol (plus accent variants if allowed) into candidate CTC token IDs."""
    candidates: List[str] = [symbol]
    base = symbol.replace("ː", "").replace(":", "")
    if base and base != symbol:
        candidates.append(base)

    if accept_variants:
        for alt in _ACCENT_EQUIVALENTS.get(accent_mode, {}).get(symbol, []):
            if alt not in candidates:
                candidates.append(alt)

    ids: List[int] = []
    for sym in candidates:
        if sym in vocab and vocab[sym] not in ids:
            ids.append(vocab[sym])

    # Handle atomic diphthongs / affricates if vocab stores components individually
    if not ids and len(symbol) > 1:
        for ch in symbol:
            if ch not in ("ː", ":") and ch in vocab and vocab[ch] not in ids:
                ids.append(vocab[ch])
    return ids


def forced_align_gop(
    log_probs: np.ndarray,
    vocab: Dict[str, int],
    expected_phonemes: List[str],
    accent_mode: str = "standard",
    thresholds: Optional[Dict[str, Any]] = None,
) -> Optional[Tuple[float, List[PhonemeResult]]]:
    """Run CTC Viterbi forced alignment + GOP margin scoring against expected IPA symbols.

    Returns (overall_score, list[PhonemeResult]) or None if audio/vocab cannot align reliably.
    """
    norm_expected = normalize_phonemes(expected_phonemes)
    if not norm_expected or log_probs is None or not vocab:
        return None

    T, V = log_probs.shape
    N = len(norm_expected)
    if T < N:
        return None

    cfg = thresholds or load_thresholds()
    acc_cfg = cfg.get("accents", {}).get(accent_mode, DEFAULT_THRESHOLDS["accents"]["standard"])
    th_logp = float(acc_cfg.get("gop_mean_logp_min", -2.2))
    th_margin = float(acc_cfg.get("gop_margin_min", -1.2))
    accept_variants = bool(acc_cfg.get("accept_accent_variants", False))

    pad_id = vocab.get("<pad>", vocab.get("[PAD]", 0))
    special_ids = {vocab[s] for s in ("<pad>", "[PAD]", "<s>", "</s>", "<unk>", "|") if s in vocab}

    target_id_sets: List[List[int]] = []
    for sym in norm_expected:
        cids = _resolve_vocab_ids(sym, vocab, accent_mode, accept_variants)
        if not cids:
            return None
        target_id_sets.append(cids)

    # Precompute frame log-prob for each phoneme index [T, N] taking best allowed variant ID
    phoneme_lp = np.full((T, N), -30.0, dtype=np.float32)
    for idx, cids in enumerate(target_id_sets):
        phoneme_lp[:, idx] = np.max(log_probs[:, cids], axis=1)

    blank_lp = log_probs[:, pad_id]

    # Expanded CTC lattice S = 2*N + 1 (even=blank, odd=phoneme k//2)
    S = 2 * N + 1
    NEG_INF = -1e9
    dp = np.full((T, S), NEG_INF, dtype=np.float64)
    bp = np.zeros((T, S), dtype=np.int32)

    dp[0, 0] = float(blank_lp[0])
    dp[0, 1] = float(phoneme_lp[0, 0])

    for t in range(1, T):
        bl = float(blank_lp[t])
        for s in range(S):
            best_prev = dp[t - 1, s]
            best_idx = s
            if s > 0 and dp[t - 1, s - 1] > best_prev:
                best_prev = dp[t - 1, s - 1]
                best_idx = s - 1
            # CTC skip transition: phoneme s -> next phoneme s+2 when distinct
            if (s % 2 == 1) and s >= 3:
                cur_p = s // 2
                prev_p = (s - 2) // 2
                if norm_expected[cur_p] != norm_expected[prev_p] and dp[t - 1, s - 2] > best_prev:
                    best_prev = dp[t - 1, s - 2]
                    best_idx = s - 2

            emit = bl if (s % 2 == 0) else float(phoneme_lp[t, s // 2])
            dp[t, s] = best_prev + emit
            bp[t, s] = best_idx

    # Best final state is either last phoneme (S-2) or trailing blank (S-1)
    last_s = S - 1 if dp[T - 1, S - 1] >= dp[T - 1, S - 2] else S - 2
    if dp[T - 1, last_s] <= NEG_INF / 2:
        return None

    path = [0] * T
    cur = last_s
    for t in range(T - 1, -1, -1):
        path[t] = cur
        cur = int(bp[t, cur])

    # Collect aligned frame indices per phoneme index
    aligned_frames: List[List[int]] = [[] for _ in range(N)]
    for t, st in enumerate(path):
        if st % 2 == 1:
            aligned_frames[st // 2].append(t)

    id_to_sym = {vid: sym for sym, vid in vocab.items() if vid not in special_ids}

    results: List[PhonemeResult] = []
    total_credit = 0.0

    for i, expected_sym in enumerate(norm_expected):
        frames = aligned_frames[i]
        if not frames:
            approx_t = min(T - 1, int(round((i + 0.5) * T / N)))
            frames = [approx_t]

        cids = target_id_sets[i]
        cids_set = set(cids)
        mean_target_lp = float(np.mean(phoneme_lp[frames, i]))

        # Mean log-prob vector across vocab on these aligned frames
        mean_vocab_lp = np.mean(log_probs[frames, :], axis=0)
        # Mask out special/blank tokens and the target phoneme's own IDs
        comp_lp = mean_vocab_lp.copy()
        for sid in special_ids | cids_set:
            if 0 <= sid < V:
                comp_lp[sid] = -1e9

        best_other_id = int(np.argmax(comp_lp))
        best_other_lp = float(comp_lp[best_other_id])
        margin = mean_target_lp - best_other_lp

        # Internal numeric acoustic confidence in [0.01, 0.99]
        conf = round(min(0.99, max(0.01, 1.0 / (1.0 + math.exp(-(margin + 1.5) * 0.7)))), 3)

        raw_other = id_to_sym.get(best_other_id, "")
        norm_other_list = normalize_phonemes([raw_other]) if raw_other else []
        competing_sym = norm_other_list[0] if norm_other_list else None

        is_correct = (mean_target_lp >= th_logp) and (margin >= th_margin)

        if is_correct:
            results.append(
                PhonemeResult(
                    expected=expected_sym,
                    spoken=expected_sym,
                    correct=True,
                    confidence=conf,
                    unsure=False,
                )
            )
            total_credit += 1.0
        else:
            spoken_sym = competing_sym
            results.append(
                PhonemeResult(
                    expected=expected_sym,
                    spoken=spoken_sym,
                    correct=False,
                    confidence=conf,
                    unsure=False,
                )
            )
            total_credit += get_similarity_weight(expected_sym, spoken_sym)

    overall = round(100.0 * total_credit / N, 1)
    return overall, results


def score_pronunciation(
    expected: list,
    spoken: list,
    confidences: Optional[List[float]] = None,
    accent_mode: str = "standard",
) -> Tuple[float, List[PhonemeResult]]:
    """SequenceMatcher alignment fallback scoring (0-100). Decisive correct/wrong only."""
    norm_expected = normalize_phonemes(expected)
    norm_spoken = normalize_phonemes(spoken)

    cfg = load_thresholds()
    accept_variants = bool(
        cfg.get("accents", {}).get(accent_mode, {}).get("accept_accent_variants", False)
    )
    eq_map = _ACCENT_EQUIVALENTS.get(accent_mode, {})

    def _is_match(e_sym: Optional[str], s_sym: Optional[str]) -> bool:
        if not e_sym or not s_sym:
            return False
        if e_sym == s_sym:
            return True
        if accept_variants and s_sym in eq_map.get(e_sym, []):
            return True
        return False

    results: List[PhonemeResult] = []
    sm = SequenceMatcher(a=norm_expected, b=norm_spoken, autojunk=False)

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for idx_e, idx_s in zip(range(i1, i2), range(j1, j2)):
                e = norm_expected[idx_e]
                s = norm_spoken[idx_s]
                conf = confidences[idx_s] if confidences and idx_s < len(confidences) else None
                results.append(PhonemeResult(expected=e, spoken=s, correct=True, confidence=conf, unsure=False))
        elif tag == "replace":
            len_e = i2 - i1
            len_s = j2 - j1
            max_len = max(len_e, len_s)
            for k in range(max_len):
                idx_e = i1 + k if k < len_e else None
                idx_s = j1 + k if k < len_s else None
                e = norm_expected[idx_e] if idx_e is not None else None
                s = norm_spoken[idx_s] if idx_s is not None else None
                conf = confidences[idx_s] if (confidences and idx_s is not None and idx_s < len(confidences)) else None
                is_correct = _is_match(e, s)
                results.append(PhonemeResult(expected=e, spoken=s, correct=is_correct, confidence=conf, unsure=False))
        elif tag == "delete":
            for idx_e in range(i1, i2):
                e = norm_expected[idx_e]
                results.append(PhonemeResult(expected=e, spoken=None, correct=False, confidence=None, unsure=False))
        elif tag == "insert":
            for idx_s in range(j1, j2):
                s = norm_spoken[idx_s]
                conf = confidences[idx_s] if confidences and idx_s < len(confidences) else None
                results.append(PhonemeResult(expected=None, spoken=s, correct=False, confidence=conf, unsure=False))

    if not results:
        return 0.0, results

    total_credits = 0.0
    for r in results:
        if r.correct:
            total_credits += 1.0
        else:
            total_credits += get_similarity_weight(r.expected, r.spoken)

    overall_score = round(100.0 * total_credits / len(results), 1)
    return overall_score, results


def _split_results_by_word(
    words: List[str],
    normalized_expected_per_word: List[List[str]],
    all_results: List[PhonemeResult],
) -> List[WordResult]:
    word_results: List[WordResult] = []
    res_idx = 0
    total_res = len(all_results)

    for word_idx, (word, w_expected) in enumerate(zip(words, normalized_expected_per_word)):
        current_word_phonemes: List[PhonemeResult] = []
        expected_consumed = 0
        target_expected_count = len(w_expected)
        is_last_word = (word_idx == len(words) - 1)

        while res_idx < total_res:
            r = all_results[res_idx]
            if not is_last_word and expected_consumed >= target_expected_count:
                break
            current_word_phonemes.append(r)
            if r.expected is not None:
                expected_consumed += 1
            res_idx += 1
            if not is_last_word and expected_consumed >= target_expected_count:
                break

        if is_last_word:
            while res_idx < total_res:
                current_word_phonemes.append(all_results[res_idx])
                res_idx += 1

        if current_word_phonemes:
            word_credits = sum(
                1.0 if p.correct else get_similarity_weight(p.expected, p.spoken)
                for p in current_word_phonemes
            )
            word_score = round(100.0 * word_credits / len(current_word_phonemes), 1)
        else:
            word_score = 0.0

        word_results.append(WordResult(word=word, score=word_score, phonemes=current_word_phonemes))
    return word_results


def score_words(
    words: List[str],
    expected_per_word: List[List[str]],
    spoken: List[str],
    confidences: Optional[List[float]] = None,
    accent_mode: str = "standard",
) -> Tuple[float, List[WordResult]]:
    """Attribute spoken phonemes to individual words via SequenceMatcher fallback."""
    if not words or not expected_per_word:
        return 0.0, []

    normalized_expected_per_word = [normalize_phonemes(w_ph) for w_ph in expected_per_word]
    all_expected = [ph for w_ph in normalized_expected_per_word for ph in w_ph]
    norm_spoken = normalize_phonemes(spoken)

    overall_score, all_results = score_pronunciation(
        all_expected, norm_spoken, confidences=confidences, accent_mode=accent_mode
    )
    word_results = _split_results_by_word(words, normalized_expected_per_word, all_results)
    return overall_score, word_results


def score_with_alternatives(
    words: List[str],
    alternatives: List[Tuple[str, List[List[str]]]],
    spoken: List[str],
    confidences: Optional[List[float]] = None,
    log_probs: Optional[np.ndarray] = None,
    vocab: Optional[Dict[str, int]] = None,
    accent_mode: str = "standard",
    thresholds: Optional[Dict[str, Any]] = None,
) -> Tuple[float, List[WordResult], str, str]:
    """Score against each reference variety (e.g. en-us, en-gb) and pick highest match.

    Uses forced_align_gop when log_probs + vocab are available; otherwise falls back to SequenceMatcher.
    Returns (overall_score, word_results, scoring_method, matched_variety).
    """
    best_score = -1.0
    best_words: List[WordResult] = []
    best_method = "sequence_matcher"
    best_variety = alternatives[0][0] if alternatives else ""

    for variety, expected_per_word in alternatives:
        norm_per_word = [normalize_phonemes(w_ph) for w_ph in expected_per_word]
        flat_expected = [ph for w_ph in norm_per_word for ph in w_ph]

        aligned = None
        if log_probs is not None and vocab:
            aligned = forced_align_gop(
                log_probs,
                vocab,
                flat_expected,
                accent_mode=accent_mode,
                thresholds=thresholds,
            )

        if aligned is not None:
            sc, flat_res = aligned
            method = "forced_alignment"
            w_res = _split_results_by_word(words, norm_per_word, flat_res)
        else:
            sc, w_res = score_words(
                words, norm_per_word, spoken, confidences=confidences, accent_mode=accent_mode
            )
            method = "sequence_matcher"

        if sc > best_score:
            best_score = sc
            best_words = w_res
            best_method = method
            best_variety = variety

    return max(0.0, best_score), best_words, best_method, best_variety


def generate_feedback(
    words: List[WordResult],
    heard_text: str = "",
    heard_match: Optional[bool] = None,
    target_text: str = "",
) -> List[str]:
    """Generate decisive, one-line-per-problem-word feedback combining Whisper + phonemes."""
    tips: List[str] = []

    # 1. If Whisper heard a clearly different word, highlight it + primary sound difference
    if heard_text and heard_match is False:
        # Locate primary differing phoneme across words
        worst_word = ""
        worst_p: Optional[PhonemeResult] = None
        for w in words:
            for p in w.phonemes:
                if not p.correct:
                    worst_word = w.word
                    worst_p = p
                    break
            if worst_p:
                break

        if worst_p and worst_p.expected and worst_p.spoken:
            tips.append(
                f"We heard '{heard_text}' instead of '{target_text or worst_word}'; "
                f"you said /{worst_p.spoken}/ instead of /{worst_p.expected}/."
            )
        else:
            tips.append(f"We heard '{heard_text}' instead of '{target_text}'.")
        return tips

    # 2. Otherwise emit ONE concise coaching line per problem word
    for w in words:
        if not w.phonemes:
            continue

        wrong_list = [r for r in w.phonemes if not r.correct]
        if not wrong_list:
            continue

        if (len(wrong_list) / len(w.phonemes)) > 0.7:
            tips.append(f"'{w.word}' was not detected.")
            continue

        # Pick the lowest-confidence or first substitution to keep feedback focused
        primary = min(wrong_list, key=lambda r: r.confidence if r.confidence is not None else 0.5)
        if primary.expected and primary.spoken:
            tips.append(f"You said /{primary.spoken}/ in '{w.word}'; the expected sound is /{primary.expected}/.")
        elif primary.expected:
            tips.append(f"The sound /{primary.expected}/ was missing in '{w.word}'.")
        elif primary.spoken:
            tips.append(f"Extra sound /{primary.spoken}/ was added in '{w.word}'.")

    return tips or ["Great pronunciation!"]
