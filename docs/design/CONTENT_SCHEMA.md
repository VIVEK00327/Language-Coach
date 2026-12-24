# Content Schema Specification (`schema_version: 2`)

Every file in `data/content/<language>.json` uses:
- `schema_version`: `2`
- `language`: `"english" | "hindi" | "french" | "sanskrit"`
- `note`: Verification status note
- `items`: List of item objects with:
  - `id`: Stable unique ID (`<lang2>-<type1>-<0001>`, e.g. `en-w-0001`)
  - `type`: `"sound" | "pair" | "word" | "phrase" | "sentence" | "twister"`
  - `level`: `1..5` (1=Foundations, 2=Core Words, 3=Phrases, 4=Complex/Clusters, 5=Sentences & Twisters)
  - `text`: Target text in native script
  - `translit`: Transliteration (for Devanagari) or `""`
  - `tags`: List of target IPA sounds (e.g. `["ʃ"]`)
  - `difficulty`: Computed `1..5` from `ml/content/difficulty.py` (never hand-assigned)
  - `source`: `"original" | "traditional" | "TO VERIFY"`
  - `reviewed`: `true | false`
  - `reviewer`: Reviewer name or `""`
  - `reviewed_on`: ISO date (`YYYY-MM-DD`) or `""`
  - `notes`: Optional notes

Minimum counts per level are configured in `ml/content/targets.json`.
