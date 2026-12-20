"""Generate blinded, shuffled rating sheet CSV + local HTML rater UI (Phase C)."""
import csv
import json
from pathlib import Path
import random

ROOT = Path(__file__).resolve().parent.parent.parent
BENCH_DIR = ROOT / "data" / "raw" / "bench"
OUT_DIR = ROOT / "evaluation" / "rating"


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    clips = []
    if BENCH_DIR.exists():
        for wav in sorted(BENCH_DIR.rglob("*.wav")):
            word = wav.stem.split("_")[0]
            clips.append({"id": wav.name, "word": word, "rel_path": f"../../data/raw/bench/{wav.parent.name}/{wav.name}"})

    rng = random.Random(42)
    rng.shuffle(clips)

    csv_path = OUT_DIR / "rating_sheet.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["clip_id", "target_word", "rating", "note"])
        w.writeheader()
        for c in clips:
            w.writerow({"clip_id": c["id"], "target_word": c["word"], "rating": "", "note": ""})

    html_path = OUT_DIR / "rater.html"
    html = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Blinded Rater Sheet</title>
<style>body{{font-family:system-ui,sans-serif;max-width:860px;margin:24px auto;padding:0 16px}}
.row{{border:1px solid #ddd;border-radius:8px;padding:12px;margin:10px 0;display:flex;gap:12px;align-items:center;flex-wrap:wrap}}
</style></head><body>
<h1>Blinded Pronunciation Rating Sheet</h1>
<p>Listen locally (never uploaded). Mark <b>correct</b>, <b>mispronounced</b>, or <b>unclear</b>, then export CSV.</p>
<button onclick="exportCsv()">Export Ratings CSV</button>
<div id="list"></div>
<script>
const clips = {json.dumps(clips)};
const list = document.getElementById('list');
clips.forEach((c, i) => {{
  const d = document.createElement('div'); d.className = 'row';
  d.innerHTML = `<strong>#${{i+1}} ${{c.word}}</strong>
    <audio controls src="${{c.rel_path}}"></audio>
    <select data-i="${{i}}"><option value="">--choose--</option><option>correct</option><option>mispronounced</option><option>unclear</option></select>
    <input data-note="${{i}}" placeholder="Optional note">`;
  list.appendChild(d);
}});
function exportCsv() {{
  const rows = [['clip_id','target_word','rating','note']];
  clips.forEach((c, i) => {{
    const r = document.querySelector(`select[data-i="${{i}}"]`).value;
    const n = document.querySelector(`input[data-note="${{i}}"]`).value.replace(/"/g,'""');
    rows.push([c.id, c.word, r, `"${{n}}"`]);
  }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([rows.map(r=>r.join(',')).join('\\n')], {{type:'text/csv'}}));
  a.download = 'rater_completed.csv'; a.click();
}}
</script></body></html>"""
    html_path.write_text(html, encoding="utf-8")
    print(f"Wrote {csv_path} and {html_path} ({len(clips)} clips)")


if __name__ == "__main__":
    main()
