# Sanskrit Pronunciation Support — Method, Limitations & Benchmark

**Status:** Experimental (Rule-based G2P reference + approximate multilingual acoustic recognition)

## 1. Why Rule-Based G2P (`ml/reference/sanskrit_g2p.py`)
- `espeak-ng` has **no** Sanskrit (`sa`) voice (`espeak-ng --voices` returns empty for `sa`, and `phonemizer` raises `language "sa" is not supported`).
- `faster-whisper` includes `sa` in its language table, but Whisper's Sanskrit transcription is unreliable and not used for scoring.
- Therefore, Sanskrit uses a dedicated rule-based Devanagari-to-IPA converter (`ml/reference/sanskrit_g2p.py`) documented in `ml/reference/SANSKRIT_RULES.md`. Unlike Hindi, inherent short `a` (`ə`) is **not** deleted word-finally or medially.

## 2. Limitations & Approximations
- Vocalic `ऋ` (`ṛ`) and `ॠ` (`ṝ`) are approximated as `r i` and `r iː` because syllabic `r̩` is absent from the `wav2vec2-*-espeak-cv-ft` 392-token vocabulary (**TO VERIFY with a Sanskrit teacher**).
- Visarga (`ः`) is approximated as `h`; anusvara (`ं`) uses homorganic nasals before stops and vowel nasalization otherwise (**TO VERIFY with a Sanskrit teacher**).
- Acoustic scoring uses the multilingual eSpeak phoneme model (`wav2vec2-lv-60-espeak-cv-ft` or `wav2vec2-xlsr-53-espeak-cv-ft`), which was not trained on classical Sanskrit.

## 3. Benchmark Status
- **Clips available in `data/raw/bench/sanskrit/`:** `0` (awaiting teacher recordings `<word>_ok_<n>.wav` and `<word>_bad-<what>_<n>.wav`).
- **Run command:** `.\.venv\Scripts\python.exe evaluation/audio_bench.py --lang sanskrit --ab-models`
