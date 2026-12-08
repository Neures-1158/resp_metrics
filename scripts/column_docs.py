"""Regenerate the column tables in docs/columns.md from resp_metrics.columns."""

from pathlib import Path

from resp_metrics.columns import markdown

START, END = "<!-- columns:start -->", "<!-- columns:end -->"
path = Path(__file__).resolve().parents[1] / "docs" / "columns.md"
text = path.read_text(encoding="utf-8")
before, rest = text.split(START, 1)
_, after = rest.split(END, 1)
path.write_text(f"{before}{START}\n\n{markdown()}\n\n{END}{after}", encoding="utf-8")
print(f"Updated {path}")
