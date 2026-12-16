#!/usr/bin/env python3
"""Running score table while a round is in flight.

Usage: progress.py <results-dir> <round> [earlier-round ...]
Each row compares a persona's score with its earlier rounds. Means cover only the
personas finished so far, and the earlier means use those same personas.
"""
from __future__ import annotations

import json
import statistics as st
import sys
from pathlib import Path

from analyze import sus


def row(root: Path, round_name: str, persona: str) -> dict | None:
    form = root / f"round-{round_name}" / persona / "form.json"
    return json.loads(form.read_text()) if form.exists() else None


def main() -> int:
    root, current, earlier = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    rounds = [*earlier, current]
    done = [f"p{i:02d}" for i in range(1, 11) if row(root, current, f"p{i:02d}")]

    print("persona | " + " | ".join(f"SUS r{r}" for r in rounds) + f" | rec r{current} | look | placement | rubric")
    print("---|" + "---|" * len(rounds) + "---|---|---|---")
    for p in done:
        scores = [row(root, r, p) for r in rounds]
        latest = scores[-1]
        design = latest.get("design", {})
        rub = latest.get("rubric")
        rubric = f"{st.mean(rub.values()):.2f}" if rub else "-"
        cells = [f"{sus(s['sus']):.1f}" if s else "-" for s in scores]
        print(
            f"{p} | " + " | ".join(cells)
            + f" | {latest['nps']['recommend']} | {design.get('look_and_feel', '-')} | {design.get('control_placement', '-')} | {rubric}"
        )

    if done:
        means = []
        for r in rounds:
            values = [sus(s["sus"]) for s in (row(root, r, p) for p in done) if s]
            means.append(f"{st.mean(values):.1f}" if values else "-")
        rubrics = [st.mean(f["rubric"].values()) for f in (row(root, current, p) for p in done) if f and f.get("rubric")]
        tail = f" | | | | {st.mean(rubrics):.2f}" if rubrics else ""
        print(f"mean ({len(done)}/10) | " + " | ".join(means) + tail)
    return 0


if __name__ == "__main__":
    sys.exit(main())
