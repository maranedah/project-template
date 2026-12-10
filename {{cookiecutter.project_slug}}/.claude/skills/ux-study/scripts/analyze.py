#!/usr/bin/env python3
"""Aggregate study rounds into metrics. Usage: analyze.py <results-dir> [round ...]

<results-dir>/round-N/<agent>/ holds form.json, result.json and actions.jsonl.
Writes <results-dir>/summary.json and prints tables for the findings docs.
"""
from __future__ import annotations

import json
import random
import statistics as st
import sys
from pathlib import Path

DIMS = ["first_impression", "discoverability", "visual_clarity", "feedback", "error_recovery", "workflow_fit", "trust"]
QUALITY = ["functional_correctness", "robustness", "data_safety", "error_handling", "performance", "accessibility"]
DESIGN = ["look_and_feel", "control_placement"]
SEVERITIES = ["S1-blocker", "S2-major", "S3-moderate", "S4-minor"]


def sus(answers: dict) -> float:
    """Standard SUS: odd items score x-1, even items 5-x, total scaled by 2.5."""
    total = 0
    for i in range(1, 11):
        total += answers[f"q{i}"] - 1 if i % 2 else 5 - answers[f"q{i}"]
    return total * 2.5


def nps(values: list[int]) -> float:
    return 100 * (sum(v >= 9 for v in values) - sum(v <= 6 for v in values)) / len(values)


def load(round_dir: Path) -> dict[str, dict]:
    out = {}
    for agent in sorted(p for p in round_dir.iterdir() if p.is_dir()):
        form, result = agent / "form.json", agent / "result.json"
        if form.exists() and result.exists():
            out[agent.name] = {"form": json.loads(form.read_text()), "result": json.loads(result.read_text())}
    return out


def personas(data: dict[str, dict]) -> dict:
    rows = {a: d for a, d in data.items() if a[0] == "p"}
    if not rows:
        return {}
    forms = {a: d["form"] for a, d in rows.items()}
    results = {a: d["result"] for a, d in rows.items()}
    mean = lambda section, key: round(st.mean(f[section][key] for f in forms.values()), 2)  # noqa: E731
    tasks = {}
    for t in sorted(next(iter(forms.values()))["seq"], key=lambda k: int(k[1:])):
        verdicts = [r["tasks"].get(t, {}).get("verdict", "missing") for r in results.values()]
        actions = [r["tasks"][t]["actions"] for r in results.values() if t in r["tasks"]]
        tasks[t] = {
            "seq": mean("seq", t),
            "self_pass": sum(v == "pass" for v in verdicts),
            "partial": sum(v == "partial" for v in verdicts),
            "objective_pass": (
                sum(bool(r["objective"].get(t)) for r in results.values())
                if any(t in r["objective"] for r in results.values())
                else None
            ),
            "median_actions": st.median(actions) if actions else None,
        }
    return {
        "n": len(rows),
        "sus": {a: sus(f["sus"]) for a, f in forms.items()},
        "sus_mean": round(st.mean(sus(f["sus"]) for f in forms.values()), 1),
        "nps": round(nps([f["nps"]["recommend"] for f in forms.values()]), 1),
        "recommend_mean": round(st.mean(f["nps"]["recommend"] for f in forms.values()), 2),
        "recommend": {a: f["nps"]["recommend"] for a, f in forms.items()},
        "dimensions": {d: mean("dimensions", d) for d in DIMS},
        # Added in round 3, so earlier rounds have no values for these.
        "design": {
            d: round(st.mean(f["design"][d] for f in forms.values()), 2)
            for d in DESIGN
            if all("design" in f for f in forms.values())
        },
        "tasks": tasks,
        "console_problems": sum(len(r["problems"]) for r in results.values()),
    }


def testers(data: dict[str, dict]) -> dict:
    rows = {a: d for a, d in data.items() if a[0] == "t"}
    if not rows:
        return {}
    forms = {a: d["form"] for a, d in rows.items()}
    issues = [dict(i, tester=a) for a, f in forms.items() for i in f.get("issues", [])]
    return {
        "n": len(rows),
        "quality": {q: round(st.mean(f["quality"][q] for f in forms.values()), 2) for q in QUALITY},
        "readiness": round(st.mean(f["readiness"]["release"] for f in forms.values()), 2),
        "readiness_by_agent": {a: f["readiness"]["release"] for a, f in forms.items()},
        "issues_total": len(issues),
        "by_severity": {s: sum(i["severity"] == s for i in issues) for s in SEVERITIES},
    }


def paired(before: dict[str, float], after: dict[str, float], seed: int = 7) -> dict:
    """Mean paired change with a bootstrap 95% interval. n is small: read it loosely."""
    keys = sorted(set(before) & set(after))
    diffs = [after[k] - before[k] for k in keys]
    if not diffs:
        return {}
    rng = random.Random(seed)
    boots = sorted(st.mean(rng.choices(diffs, k=len(diffs))) for _ in range(5000))
    return {
        "mean_change": round(st.mean(diffs), 2),
        "ci95": [round(boots[125], 2), round(boots[4874], 2)],
        "improved": sum(d > 0 for d in diffs),
        "worse": sum(d < 0 for d in diffs),
        "n": len(diffs),
    }


def main() -> int:
    base = Path(sys.argv[1])
    rounds = sys.argv[2:] or sorted(p.name.split("-")[1] for p in base.glob("round-*"))
    summary = {r: {"personas": personas(load(base / f"round-{r}")), "testers": testers(load(base / f"round-{r}"))} for r in rounds}
    if len(rounds) >= 2:
        a, b = summary[rounds[0]]["personas"], summary[rounds[-1]]["personas"]
        if a and b:
            summary["paired"] = {"sus": paired(a["sus"], b["sus"]), "recommend": paired(a["recommend"], b["recommend"])}
    (base / "summary.json").write_text(json.dumps(summary, indent=1))
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
