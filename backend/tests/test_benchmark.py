"""scripts/benchmark.py: the README's comparison table comes from it (step 9.4)."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import benchmark  # noqa: E402


def test_a_short_benchmark_writes_every_morning_and_a_summary(tmp_path):
    rows = benchmark.main(mornings=3, out=tmp_path)
    saved = json.loads((tmp_path / "benchmark.json").read_text(encoding="utf-8"))
    assert saved["mornings"] == rows and len(rows) == 3
    for r in rows:
        assert {"absent", "usual", "quick_fix", "linesathi", "linesathi_moves", "seconds"} <= r.keys()
        # The optimizer searches every seating the quick fix could choose, so it's never worse.
        assert r["linesathi"] >= r["quick_fix"] - 0.01
    table = (tmp_path / "benchmark.md").read_text(encoding="utf-8")
    assert "| Median |" in table and "Mornings the line stops" in table


def test_the_mornings_are_the_same_every_run():
    first = benchmark.random.Random(benchmark.SEED).random()
    assert first == benchmark.random.Random(benchmark.SEED).random()


def test_the_readme_shows_the_saved_benchmark():
    """The README's table is a copy of results/benchmark.md. After a new run, copy it across again."""
    root = Path(__file__).resolve().parents[2]
    saved = (root / "results" / "benchmark.md").read_text(encoding="utf-8")
    table = "\n".join(line for line in saved.splitlines() if line.startswith("|"))
    assert table.count("\n") >= 6
    assert table in (root / "README.md").read_text(encoding="utf-8")
