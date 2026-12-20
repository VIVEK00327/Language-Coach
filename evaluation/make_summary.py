"""Aggregate evaluation runs into docs/report/evaluation/SUMMARY.md (Phase A)."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
EVAL_DIR = ROOT / "docs" / "report" / "evaluation"


def main() -> None:
    EVAL_DIR.mkdir(parents=True, exist_ok=True)
    md_files = sorted(p for p in EVAL_DIR.glob("*.md") if p.name != "SUMMARY.md")
    lines = [
        "# Evaluation Summary",
        "",
        "## Runs",
        "",
    ]
    if not md_files:
        lines.append("No evaluation runs recorded yet. Run `python evaluation/run_eval.py --language english --method default`.")
    else:
        for p in md_files:
            lines.append(f"- [{p.name}]({p.name})")

    lines.extend([
        "",
        "## Limitations",
        "- Sample sizes, speaker counts, and microphone hardware are bounded by the recorded benchmark set in `data/raw/bench/`.",
        "- Results do not generalise beyond the tested speakers, recording environment, and vocabulary.",
    ])
    out = EVAL_DIR / "SUMMARY.md"
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
