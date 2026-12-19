"""Multilingual phoneme normalization and token mapping. OWNER: Role 3 (R3-03).

Standardizes IPA representations across English, Hindi, French, and Sanskrit between
eSpeak NG reference G2P and wav2vec2-espeak-cv-ft 392-token acoustic model vocabularies:
- Attaches vowel/geminate length marks ('ː', ':') to the preceding phone ('iː', 'cː').
- Attaches nasalization tilde ('\\u0303') to the preceding vowel ('ɑ̃', 'ɔ̃', 'ɛ̃', 'œ̃', 'ã', 'ĩ').
- Attaches aspiration modifier ('ʰ' / 'ʱ' -> 'ʰ') to the preceding consonant ('kʰ', 'ɡʰ', 'pʰ').
- Preserves atomic diphthongs (oʊ, aɪ, eɪ, ...) and affricates (tʃ, dʒ, ts).
- Preserves eSpeak retroflex/dental '.' suffix tokens ('r.', 's.', 'ts.') while stripping punctuation.
- Normalizes ASCII 'g' -> IPA 'ɡ' (U+0261) and precomposed nasal vowels ('ã' -> 'ã') so tokens
  match the wav2vec2 vocabulary.
"""
from typing import Dict, List, Optional, Union

DIPHTHONGS = {"oʊ", "aɪ", "eɪ", "aʊ", "ɔɪ", "ɪə", "eə", "ʊə"}
AFFRICATES = {"tʃ", "dʒ"}
MULTI_CHAR_UNITS = DIPHTHONGS | AFFRICATES

# Precomposed Unicode nasal vowels -> base + combining tilde (U+0303) to match wav2vec2 vocab
_PRECOMPOSED_NASAL = {
    "ã": "a\u0303",
    "ẽ": "e\u0303",
    "ĩ": "i\u0303",
    "õ": "o\u0303",
    "ũ": "u\u0303",
}

STRESS_AND_IGNORED = set("ˈˌ'` \t\n\r,|")
LENGTH_MARKS = {"ː", ":"}
COMBINING_MODIFIERS = {"\u0303", "\u032a", "ʰ", "ʱ"}
DOT_BASES = {"r", "s", "a", "i", "u", "ts"}


def normalize_phonemes(phonemes: Union[str, List[str]]) -> List[str]:
    """Normalize an IPA string or token list into aligned phonetic units across EN/HI/FR."""
    raw_seq = [phonemes] if isinstance(phonemes, str) else list(phonemes)
    chars: List[str] = []

    for item in raw_seq:
        if not item:
            continue
        for c in str(item):
            if c in STRESS_AND_IGNORED:
                continue
            if c == "g":
                c = "ɡ"  # IPA U+0261 matches wav2vec2 vocab
            elif c == "ʱ":
                c = "ʰ"  # Model vocab uses U+02B0 'ʰ' for both voiceless and voiced breathy stops
            elif c in _PRECOMPOSED_NASAL:
                chars.extend(_PRECOMPOSED_NASAL[c])
                continue
            chars.append(c)

    if not chars:
        return []

    tokens: List[str] = []
    i = 0
    n = len(chars)

    while i < n:
        c = chars[i]

        # 1. Attach length mark to previous phone (vowel or geminate consonant)
        if c in LENGTH_MARKS:
            if tokens:
                tokens[-1] = tokens[-1] + "ː"
            i += 1
            continue

        # 2. Attach combining nasal tilde (\u0303), dental bridge (\u032a), or aspiration (ʰ)
        if c in COMBINING_MODIFIERS:
            if tokens:
                tokens[-1] = tokens[-1] + c
            i += 1
            continue

        # 3. Attach eSpeak dot-suffix ONLY when following valid eSpeak dot base (e.g., r. -> retroflex ड़)
        if c == ".":
            if tokens and tokens[-1] in DOT_BASES:
                tokens[-1] = tokens[-1] + "."
            i += 1
            continue

        # 4. Atomic 2-char diphthongs / affricates (and optional trailing modifier)
        if i + 1 < n:
            pair = c + chars[i + 1]
            if pair in MULTI_CHAR_UNITS:
                tok = pair
                step = 2
                if i + step < n and chars[i + step] in LENGTH_MARKS | COMBINING_MODIFIERS:
                    tok += "ː" if chars[i + step] in LENGTH_MARKS else chars[i + step]
                    step += 1
                tokens.append(tok)
                i += step
                continue

        tokens.append(c)
        i += 1

    return tokens


# Deterministic fallback mapping for IPA symbols emitted by eSpeak that are absent from
# the 392-token wav2vec2-espeak-cv-ft vocabulary.
UNREPRESENTED_FALLBACKS: Dict[str, str] = {
    "ɥ": "y",       # French labial-palatal approximant -> /y/ (e.g., 'huit' / 'lui')
    "d̪": "d",       # Hindi dental voiced stop -> /d/
    "d̪ʰ": "dʰ",     # Hindi breathy dental -> /dʰ/
    "ɽʰ": "r.",      # Aspirated retroflex flap -> /r./ (alveolar-retroflex flap token)
    "ɑ̃ː": "ɑ̃",      # Drop extra length mark on nasal vowel
    "ɔ̃ː": "ɔ̃",
    "ɛ̃ː": "ɛ̃",
    "œ̃ː": "œ̃",
    "ãː": "ã",
    "õː": "õ",
    "ĩː": "ĩ",
    "ũː": "ũ",
    "nː": "n",       # Geminate nasals not in vocab -> single nasal
    "mː": "m",
    "sː": "s",
    "ɡː": "ɡ",
    "əː": "ə",
}


def resolve_vocab_symbol(symbol: str, vocab: Dict[str, int]) -> Optional[str]:
    """Map an IPA symbol to a token key guaranteed to exist in *vocab*, or None."""
    if not vocab:
        return symbol
    if symbol in vocab:
        return symbol
    mapped = UNREPRESENTED_FALLBACKS.get(symbol)
    if mapped and mapped in vocab:
        return mapped
    stripped = symbol.replace("ː", "").replace(":", "").replace("\u032a", "")
    if stripped in vocab:
        return stripped
    return None
