"""Align expected vs spoken phonemes, run CTC forced-alignment GOP, and generate multilingual feedback.
OWNER: Role 3.

Supports English, Hindi, French, and Sanskrit via `ml/languages.py` and per-language threshold JSONs:
- `forced_align_gop`: primary CTC Viterbi forced-alignment + GOP margin scoring.
- `score_pronunciation`: weighted SequenceMatcher alignment fallback.
- Accent modes per language (`standard`, `lenient` tolerating /ʁ/ variants in French, `indian_english`).
- Simple English coaching feedback citing IPA symbols AND real example words across all 3 languages.
"""
from difflib import SequenceMatcher
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import numpy as np

from ml.contracts import PhonemeResult, WordResult
from ml.languages import get_language_spec
from ml.reference.phoneme_map import normalize_phonemes, resolve_vocab_symbol

THRESHOLDS_PATH = Path(__file__).resolve().parent / "thresholds.json"

DEFAULT_THRESHOLDS: Dict[str, Any] = {
    "version": 1,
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
    # Voicing pairs
    ("p", "b"), ("t", "d"), ("k", "ɡ"), ("k", "g"),
    ("s", "z"), ("f", "v"), ("θ", "ð"),
    ("ʃ", "ʒ"), ("tʃ", "dʒ"),
    # Sibilant / fricative confusions
    ("s", "ʃ"), ("z", "ʒ"), ("s", "θ"), ("z", "ð"),
    ("tʃ", "ʃ"), ("dʒ", "ʒ"), ("t", "θ"), ("d", "ð"),
    # Flap & rhotic pairs
    ("ɾ", "t"), ("ɾ", "d"), ("r", "ɾ"),
    ("ʁ", "r"), ("ʁ", "ɾ"), ("ʁ", "ʀ"),
    # Vowel tense/lax & French rounded/nasal near-pairs
    ("i", "ɪ"), ("iː", "ɪ"), ("u", "ʊ"), ("uː", "ʊ"),
    ("e", "ɛ"), ("eɪ", "e"), ("eɪ", "ɛ"),
    ("ə", "ʌ"), ("æ", "a"), ("æ", "ɛ"),
    ("o", "ɔ"), ("oʊ", "o"), ("oʊ", "ɔ"), ("ɑ", "ɔ"), ("ɑː", "ɔ"),
    ("y", "u"), ("y", "i"), ("ø", "o"), ("œ", "ɛ"),
    ("ɑ̃", "ã"), ("ɑ̃", "ɔ̃"), ("ɛ̃", "ẽ"), ("œ̃", "ɛ̃"),
    # Liquid / glide / Hindi retroflex & aspiration pairs
    ("w", "v"), ("ʋ", "v"), ("ʋ", "w"), ("l", "r"), ("m", "n"),
    ("ʈ", "t"), ("ɖ", "d"), ("ɳ", "n"),
    ("r.", "ɾ"), ("r.", "ɽ"), ("r.", "d"), ("ɽ", "r"),
    ("pʰ", "p"), ("bʰ", "b"), ("tʰ", "t"), ("dʰ", "d"),
    ("kʰ", "k"), ("ɡʰ", "ɡ"), ("ʈʰ", "ʈ"), ("ɖʰ", "ɖ"),
    ("cʰ", "tʃ"), ("cʰ", "c"), ("ɟʰ", "dʒ"), ("ɟʰ", "ɟ"),
    ("ã", "a"), ("ĩ", "i"), ("ũ", "u"), ("õ", "o"),
]
SIMILAR_PAIRS = {frozenset((a, b)) for a, b in _SIMILAR_PAIRS_RAW}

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
        # English + French lenient variants (French /ʁ/ rhotic variants, rounded/nasal tolerances)
        "ʁ": ["ʁ", "r", "ɾ", "ɹ", "ʀ", "χ"],
        "y": ["y", "u", "i", "yː"],
        "ø": ["ø", "œ", "o", "ə"],
        "œ̃": ["œ̃", "ɛ̃"],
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

# Helpful beginner example words paired with IPA phonemes across English, Hindi & French
_PHONEME_EXAMPLES: Dict[str, Dict[str, str]] = {
    "english": {
        "ʃ": "'ship'",
        "s": "'sip'",
        "θ": "'think'",
        "ð": "'this'",
        "v": "'vine'",
        "w": "'wine'",
        "ɪ": "'ship'",
        "iː": "'sheep'",
        "tʃ": "'cheap'",
    },
    "hindi": {
        "kʰ": "'खाना' (khaana)",
        "ɡʰ": "'घर' (ghar)",
        "pʰ": "'फल' (phal)",
        "bʰ": "'भारत' (bhaarat)",
        "dʰ": "'धूप' (dhoop)",
        "tʰ": "'थाली' (thaali)",
        "ʈ": "'टमाटर' (tamaatar)",
        "ʈʰ": "'ठंडा' (thanda)",
        "ɖ": "'डमरू' (damroo)",
        "r.": "'सड़क' (sadak)",
        "ã": "'चाँद' (chaand)",
        "ɟʰ": "'झंडा' (jhanda)",
    },
    "french": {
        "ʁ": "'rouge'",
        "ɑ̃": "'blanc'",
        "ɔ̃": "'bonjour'",
        "ɛ̃": "'vin'",
        "œ̃": "'un'",
        "y": "'tu'",
        "ø": "'deux'",
        "œ": "'sœur'",
        "ʒ": "'rouge'",
    },
}


def load_thresholds(path: Optional[Path] = None, language: Optional[str] = None) -> Dict[str, Any]:
    """Load per-language thresholds JSON (falling back to global thresholds.json / defaults)."""
    candidates: List[Path] = []
    if path:
        candidates.append(Path(path))
    if language:
        try:
            candidates.append(get_language_spec(language).thresholds_path)
        except Exception:
            pass
    candidates.append(THRESHOLDS_PATH)

    for cfg_path in candidates:
        if cfg_path.exists():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and "accents" in loaded:
                    return loaded
            except Exception:
                continue
    return json.loads(json.dumps(DEFAULT_THRESHOLDS))


def save_thresholds(
    config: Dict[str, Any], path: Optional[Path] = None, language: Optional[str] = None
) -> Path:
    cfg_path = Path(path) if path else (
        get_language_spec(language).thresholds_path if language else THRESHOLDS_PATH
    )
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    return cfg_path


def get_similarity_weight(expected: Optional[str], spoken: Optional[str]) -> float:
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


def _resolve_vocab_ids(
    symbol: str, vocab: Dict[str, int], accent_mode: str, accept_variants: bool
) -> List[int]:
    """Resolve an IPA symbol (+ unrepresented fallbacks + accent variants) into vocab IDs."""
    candidates: List[str] = [symbol]
    mapped = resolve_vocab_symbol(symbol, vocab)
    if mapped and mapped not in candidates:
        candidates.append(mapped)

    if accept_variants:
        for alt in _ACCENT_EQUIVALENTS.get(accent_mode, {}).get(symbol, []):
            if alt not in candidates:
                candidates.append(alt)
            alt_mapped = resolve_vocab_symbol(alt, vocab)
            if alt_mapped and alt_mapped not in candidates:
                candidates.append(alt_mapped)

    ids: List[int] = []
    for sym in candidates:
        if sym in vocab and vocab[sym] not in ids:
            ids.append(vocab[sym])

    # Fallback: decompose multi-char token into component characters if not atomic in vocab
    if not ids and len(symbol) > 1:
        for ch in symbol:
            if ch not in ("ː", ":", ".") and ch in vocab and vocab[ch] not in ids:
                ids.append(vocab[ch])
    return ids


def forced_align_gop(
    log_probs: np.ndarray,
    vocab: Dict[str, int],
    expected_phonemes: List[str],
    accent_mode: str = "standard",
    thresholds: Optional[Dict[str, Any]] = None,
    language: str = "english",
) -> Optional[Tuple[float, List[PhonemeResult]]]:
    """Run CTC Viterbi forced alignment + GOP margin scoring against expected IPA symbols."""
    norm_expected = normalize_phonemes(expected_phonemes)
    if not norm_expected or log_probs is None or not vocab:
        return None

    T, V = log_probs.shape
    N = len(norm_expected)
    if T < N:
        return None

    cfg = thresholds or load_thresholds(language=language)
    acc_cfg = cfg.get("accents", {}).get(
        accent_mode, cfg.get("accents", {}).get("standard", DEFAULT_THRESHOLDS["accents"]["standard"])
    )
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

    phoneme_lp = np.full((T, N), -30.0, dtype=np.float32)
    for idx, cids in enumerate(target_id_sets):
        phoneme_lp[:, idx] = np.max(log_probs[:, cids], axis=1)

    blank_lp = log_probs[:, pad_id]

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
            if (s % 2 == 1) and s >= 3:
                cur_p = s // 2
                prev_p = (s - 2) // 2
                if norm_expected[cur_p] != norm_expected[prev_p] and dp[t - 1, s - 2] > best_prev:
                    best_prev = dp[t - 1, s - 2]
                    best_idx = s - 2

            emit = bl if (s % 2 == 0) else float(phoneme_lp[t, s // 2])
            dp[t, s] = best_prev + emit
            bp[t, s] = best_idx

    last_s = S - 1 if dp[T - 1, S - 1] >= dp[T - 1, S - 2] else S - 2
    if dp[T - 1, last_s] <= NEG_INF / 2:
        return None

    path = [0] * T
    cur = last_s
    for t in range(T - 1, -1, -1):
        path[t] = cur
        cur = int(bp[t, cur])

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

        cids_set = set(target_id_sets[i])
        mean_target_lp = float(np.mean(phoneme_lp[frames, i]))
        mean_vocab_lp = np.mean(log_probs[frames, :], axis=0)

        comp_lp = mean_vocab_lp.copy()
        for sid in special_ids | cids_set:
            if 0 <= sid < V:
                comp_lp[sid] = -1e9

        best_other_id = int(np.argmax(comp_lp))
        best_other_lp = float(comp_lp[best_other_id])
        margin = mean_target_lp - best_other_lp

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
    language: str = "english",
) -> Tuple[float, List[PhonemeResult]]:
    """SequenceMatcher alignment fallback scoring (0-100)."""
    norm_expected = normalize_phonemes(expected)
    norm_spoken = normalize_phonemes(spoken)

    cfg = load_thresholds(language=language)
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

    total_credits = sum(
        1.0 if r.correct else get_similarity_weight(r.expected, r.spoken)
        for r in results
    )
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
    language: str = "english",
) -> Tuple[float, List[WordResult]]:
    if not words or not expected_per_word:
        return 0.0, []

    normalized_expected_per_word = [normalize_phonemes(w_ph) for w_ph in expected_per_word]
    all_expected = [ph for w_ph in normalized_expected_per_word for ph in w_ph]
    norm_spoken = normalize_phonemes(spoken)

    overall_score, all_results = score_pronunciation(
        all_expected, norm_spoken, confidences=confidences, accent_mode=accent_mode, language=language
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
    language: str = "english",
) -> Tuple[float, List[WordResult], str, str]:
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
                language=language,
            )

        if aligned is not None:
            sc, flat_res = aligned
            method = "forced_alignment"
            w_res = _split_results_by_word(words, norm_per_word, flat_res)
        else:
            sc, w_res = score_words(
                words,
                norm_per_word,
                spoken,
                confidences=confidences,
                accent_mode=accent_mode,
                language=language,
            )
            method = "sequence_matcher"

        if sc > best_score:
            best_score = sc
            best_words = w_res
            best_method = method
            best_variety = variety

    return max(0.0, best_score), best_words, best_method, best_variety


def _example_hint(symbol: Optional[str], language: str) -> str:
    if not symbol:
        return ""
    ex = _PHONEME_EXAMPLES.get(language.lower(), {}).get(symbol)
    return f" (as in {ex})" if ex else ""


def generate_feedback(
    words: List[WordResult],
    heard_text: str = "",
    heard_match: Optional[bool] = None,
    target_text: str = "",
    language: str = "english",
) -> List[str]:
    """Generate decisive, simple-English coaching tips citing IPA symbols and example words."""
    tips: List[str] = []

    if heard_text and heard_match is False:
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
            ex = _example_hint(worst_p.expected, language)
            tips.append(
                f"We heard '{heard_text}' instead of '{target_text or worst_word}'; "
                f"you said /{worst_p.spoken}/ instead of /{worst_p.expected}/{ex}."
            )
        else:
            tips.append(f"We heard '{heard_text}' instead of '{target_text}'.")
        return tips

    for w in words:
        if not w.phonemes:
            continue

        wrong_list = [r for r in w.phonemes if not r.correct]
        if not wrong_list:
            continue

        if (len(wrong_list) / len(w.phonemes)) > 0.7:
            tips.append(f"'{w.word}' was not detected.")
            continue

        primary = min(wrong_list, key=lambda r: r.confidence if r.confidence is not None else 0.5)
        if primary.expected and primary.spoken:
            ex = _example_hint(primary.expected, language)
            tips.append(
                f"You said /{primary.spoken}/ in '{w.word}'; the expected sound is /{primary.expected}/{ex}."
            )
        elif primary.expected:
            ex = _example_hint(primary.expected, language)
            tips.append(f"The sound /{primary.expected}/{ex} was missing in '{w.word}'.")
        elif primary.spoken:
            tips.append(f"Extra sound /{primary.spoken}/ was added in '{w.word}'.")

    return tips or ["Great pronunciation!"]
