# Sanskrit Rule-Based G2P Rules (`ml/reference/sanskrit_g2p.py`)

**Owner:** Role 3 (Reference Phonemes & Scoring)  
**Purpose:** Convert Sanskrit Devanagari text into the shared IPA symbol set used by `wav2vec2-*-espeak-cv-ft` (`392`-token vocabulary), because `espeak-ng` has no Sanskrit (`sa`) voice.

---

## 1. Preprocessing
- **Unicode Normalization:** `NFKC` normalization and stripping of zero-width characters (`U+200B`–`U+200F`, `U+FEFF`).
- **Danda (`।`) & Double Danda (`॥`):** Treated as phrase/sentence pause boundaries (replaced with spaces for word splitting).
- **Avagraha (`ऽ`):** Silent elision marker; skipped in phoneme output.

---

## 2. Vowels & Inherent Schwa (`अ`)
- **Inherent Vowel:** Unlike Hindi, Sanskrit does **not** delete word-final or medial inherent `a` (`ə`). Every consonant without a virama (`्`) or matra receives `ə`.
- **Virama (`्`):** Suppresses the inherent `ə`, forming consonant clusters (conjuncts) or word-final consonants.
- **Vowel Length:**
  - Short/Long pairs: `अ` (`ə`) / `आ` (`aː`), `इ` (`i`) / `ई` (`iː`), `उ` (`u`) / `ऊ` (`uː`).
  - Long monophthongs: `ए` (`eː`), `ओ` (`oː`).
  - True diphthongs: `ऐ` (`aɪ`), `औ` (`aʊ`).
- **Vocalic `ऋ` (`ṛ`) & `ॠ` (`ṝ`):** Approximated as `r i` and `r iː` because syllabic `r̩` / `r̩ː` are not in the wav2vec2 eSpeak vocabulary. **TO VERIFY with a Sanskrit teacher.**

---

## 3. Consonants (5 Places + Semivowels + Sibilants)
- **Velar:** `क` (`k`), `ख` (`kʰ`), `ग` (`ɡ`), `घ` (`ɡʰ`), `ङ` (`ŋ`)
- **Palatal (Affricates):** `च` (`tʃ`), `छ` (`tʃʰ`), `ज` (`dʒ`), `झ` (`dʒʰ`), `ञ` (`ɲ`)
- **Retroflex:** `ट` (`ʈ`), `ठ` (`ʈʰ`), `ड` (`ɖ`), `ढ` (`ɖʰ`), `ण` (`ɳ`)
- **Dental:** `त` (`t̪`), `थ` (`tʰ`), `द` (`d`), `ध` (`dʰ`), `न` (`n`)
- **Labial:** `प` (`p`), `फ` (`pʰ`), `ब` (`b`), `भ` (`bʰ`), `म` (`m`)
- **Semivowels:** `य` (`j`), `र` (`r`), `ल` (`l`), `व` (`v`)
- **Sibilants & Glottal:** `श` (`ʃ`), `ष` (`ʂ`), `स` (`s`), `ह` (`h`)

---

## 4. Anusvara, Chandrabindu & Visarga
- **Anusvara (`ं`):** Before a stop consonant, mapped to the homorganic nasal (`ŋ`, `ɲ`, `ɳ`, `n`, `m`). Otherwise, nasalizes the preceding vowel (`\u0303`). **TO VERIFY with a Sanskrit teacher** (classical vs. modern word-final `m` realization).
- **Chandrabindu (`ँ`):** Nasalizes the preceding vowel (`\u0303`).
- **Visarga (`ः`):** Approximated as breathy `h` (echo-vowel realizations like `aha`/`ihi` are **TO VERIFY with a Sanskrit teacher**).

---

## 5. Syllable Weight Hook
`get_syllable_weights(word)` classifies each syllable as `"heavy"` (*guru*: long vowel, diphthong, nasalized vowel, or short vowel before a conjunct) or `"light"` (*laghu*) for future meter/prosody scoring.
