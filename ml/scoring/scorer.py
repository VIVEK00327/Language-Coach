"""Align expected vs spoken phonemes, score with weighted penalties, and generate feedback.
OWNER: Role 3.

Features (R3-03, R3-04, R3-05):
1. Weighted substitution costs: phonetically similar sounds (s/ʃ, p/b, t/d, ɪ/i, and flap ɾ)
   receive partial credit (0.5), costing less than completely dissimilar sounds.
2. Per-word scores: attributes aligned phonemes to individual words and scores each word 0-100.
3. Model confidence: attaches acoustic confidence to PhonemeResults; marks low-confidence
   phonemes (< 0.50) as unsure (unsure=True).
4. Improved feedback: unsure sounds are omitted from negative error coaching.
   If > 70% of a word's confident sounds are wrong, generates:
   "'{word}' was not detected."
   Otherwise, produces readable sound-by-sound tips:
   "You said /s/ in 'ship'; the expected sound is /ʃ/."
"""
from difflib import SequenceMatcher
from typing import List, Optional, Tuple
from ml.contracts import PhonemeResult, WordResult
from ml.reference.phoneme_map import normalize_phonemes

# Phonetically similar sound pairs (symmetric).
_SIMILAR_PAIRS_RAW = [
    # Voicing pairs
    ("p", "b"), ("t", "d"), ("k", "g"),
    ("s", "z"), ("f", "v"), ("θ", "ð"),
    ("ʃ", "ʒ"), ("tʃ", "dʒ"), ("ʧ", "ʤ"),
    # Sibilant / fricative confusions
    ("s", "ʃ"), ("z", "ʒ"), ("s", "θ"), ("z", "ð"),
    ("tʃ", "ʃ"), ("dʒ", "ʒ"), ("t", "θ"), ("d", "ð"),
    # American flap /ɾ/ vs alveolar plosives /t/, /d/ (water, ladder)
    ("ɾ", "t"), ("ɾ", "d"), ("r", "ɾ"),
    # Vowel confusions (tense vs lax, centralisation)
    ("i", "ɪ"), ("iː", "ɪ"), ("u", "ʊ"), ("uː", "ʊ"),
    ("e", "ɛ"), ("eɪ", "e"), ("eɪ", "ɛ"),
    ("ə", "ʌ"), ("æ", "a"), ("æ", "ɛ"),
    ("o", "ɔ"), ("oʊ", "o"), ("oʊ", "ɔ"), ("ɑ", "ɔ"), ("ɑː", "ɔ"),
    # Liquid / glide / nasal confusions
    ("w", "v"), ("l", "r"), ("m", "n"),
]

SIMILAR_PAIRS = {frozenset((a, b)) for a, b in _SIMILAR_PAIRS_RAW}

UNSURE_CONFIDENCE_THRESHOLD = 0.50


def get_similarity_weight(expected: Optional[str], spoken: Optional[str]) -> float:
    """Return similarity weight in [0.0, 1.0].

    1.0 = exact match
    0.8 = length/stress difference only (e.g. i vs iː)
    0.5 = phonetically similar (partial credit)
    0.0 = completely different, insertion, or deletion
    """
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


def score_pronunciation(
    expected: list,
    spoken: list,
    confidences: Optional[List[float]] = None,
) -> Tuple[float, List[PhonemeResult]]:
    """Align expected vs spoken phonemes and calculate weighted score (0-100).

    Returns (overall_score, list[PhonemeResult]).
    Exact matches get 1.0 credit.
    Phonetically similar sounds get 0.5 credit (costing less penalty).
    Low-confidence sounds (< 0.50) are flagged as unsure=True.
    """
    norm_expected = normalize_phonemes(expected)
    norm_spoken = normalize_phonemes(spoken)

    results: List[PhonemeResult] = []
    sm = SequenceMatcher(a=norm_expected, b=norm_spoken, autojunk=False)

    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for idx_e, idx_s in zip(range(i1, i2), range(j1, j2)):
                e = norm_expected[idx_e]
                s = norm_spoken[idx_s]
                conf = confidences[idx_s] if confidences and idx_s < len(confidences) else None
                unsure = (conf is not None and conf < UNSURE_CONFIDENCE_THRESHOLD)
                results.append(PhonemeResult(expected=e, spoken=s, correct=True, confidence=conf, unsure=unsure))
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
                is_correct = (e == s and e is not None)
                unsure = (conf is not None and conf < UNSURE_CONFIDENCE_THRESHOLD and not is_correct)
                results.append(PhonemeResult(expected=e, spoken=s, correct=is_correct, confidence=conf, unsure=unsure))
        elif tag == "delete":
            for idx_e in range(i1, i2):
                e = norm_expected[idx_e]
                results.append(PhonemeResult(expected=e, spoken=None, correct=False, confidence=None, unsure=False))
        elif tag == "insert":
            for idx_s in range(j1, j2):
                s = norm_spoken[idx_s]
                conf = confidences[idx_s] if confidences and idx_s < len(confidences) else None
                unsure = (conf is not None and conf < UNSURE_CONFIDENCE_THRESHOLD)
                results.append(PhonemeResult(expected=None, spoken=s, correct=False, confidence=conf, unsure=unsure))

    if not results:
        return 0.0, results

    total_credits = 0.0
    for r in results:
        if r.correct:
            total_credits += 1.0
        elif r.unsure:
            # Grant partial neutral credit for low-confidence recognizer uncertainty
            total_credits += 0.5
        else:
            total_credits += get_similarity_weight(r.expected, r.spoken)

    overall_score = round(100.0 * total_credits / len(results), 1)
    return overall_score, results


def score_words(
    words: List[str],
    expected_per_word: List[List[str]],
    spoken: List[str],
    confidences: Optional[List[float]] = None,
) -> Tuple[float, List[WordResult]]:
    """Attribute spoken phonemes to individual words and compute per-word scores."""
    if not words or not expected_per_word:
        return 0.0, []

    normalized_expected_per_word = [normalize_phonemes(w_ph) for w_ph in expected_per_word]
    all_expected = [ph for w_ph in normalized_expected_per_word for ph in w_ph]
    norm_spoken = normalize_phonemes(spoken)

    overall_score, all_results = score_pronunciation(all_expected, norm_spoken, confidences=confidences)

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
                if r.expected is not None:
                    break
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
            word_credits = 0.0
            for p in current_word_phonemes:
                if p.correct:
                    word_credits += 1.0
                elif p.unsure:
                    word_credits += 0.5
                else:
                    word_credits += get_similarity_weight(p.expected, p.spoken)
            word_score = round(100.0 * word_credits / len(current_word_phonemes), 1)
        else:
            word_score = 0.0

        word_results.append(WordResult(word=word, score=word_score, phonemes=current_word_phonemes))

    return overall_score, word_results


def generate_feedback(words: List[WordResult]) -> List[str]:
    """Generate readable, actionable feedback strings for a list of WordResults.

    Rules:
    - Unsure (low-confidence) sounds are NOT counted as mistakes in feedback.
    - If > 70% of a word's confident sounds are wrong: "'{word}' was not detected."
    - Otherwise produces specific phonetic advice for confident mistakes.
    """
    tips: List[str] = []
    for w in words:
        if not w.phonemes:
            continue

        # Filter out unsure sounds when judging word detection
        confident_sounds = [r for r in w.phonemes if not r.unsure]
        total_confident = len(confident_sounds)
        wrong_confident = sum(1 for r in confident_sounds if not r.correct)

        if total_confident > 0 and (wrong_confident / total_confident) > 0.7:
            tips.append(f"'{w.word}' was not detected.")
            continue

        for r in w.phonemes:
            # Skip correct or low-confidence unsure sounds
            if r.correct or r.unsure:
                continue
            if r.expected and r.spoken:
                tips.append(f"You said /{r.spoken}/ in '{w.word}'; the expected sound is /{r.expected}/.")
            elif r.expected:
                tips.append(f"The sound /{r.expected}/ was missing in '{w.word}'.")
            elif r.spoken:
                tips.append(f"Extra sound /{r.spoken}/ was added in '{w.word}'.")

    return tips or ["Great pronunciation!"]
