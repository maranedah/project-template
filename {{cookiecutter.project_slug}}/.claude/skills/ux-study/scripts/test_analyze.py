"""Pure tests for analyze.py rubric/checks/target and ux.py rubric validation.

Run: python -m pytest .claude/skills/ux-study/scripts/test_analyze.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

import analyze  # noqa: E402

SUS = {f"q{i}": 4 if i % 2 else 2 for i in range(1, 11)}  # exactly 75
STUDY = {
    "rubric": {
        "scale": [1, 7],
        "items": {"a": "A", "b": "B"},
        "target": {"mean": 5.5, "min_item": 4.5},
    },
    "checks": {"fid": "x"},
}


def form(rubric: dict | None = None, checks: dict | None = None) -> dict:
    f = {
        "sus": SUS,
        "seq": {"T1": 5},
        "dimensions": {d: 5 for d in analyze.DIMS},
        "nps": {"recommend": 8},
    }
    if rubric:
        f["rubric"] = rubric
    if checks:
        f["checks"] = checks
    return f


def write_round(base: Path, n: int, agents: dict[str, dict]) -> None:
    for agent, f in agents.items():
        d = base / f"round-{n}" / agent
        d.mkdir(parents=True)
        (d / "form.json").write_text(json.dumps(f))
        result = {"tasks": {"T1": {"verdict": "pass", "actions": 3}}, "objective": {}, "problems": []}
        (d / "result.json").write_text(json.dumps(result))


def test_rubric_checks_target(tmp_path: Path) -> None:
    write_round(
        tmp_path,
        1,
        {
            "p01": form({"a": 6, "b": 5}, {"fid": {"ok": 4, "checked": 5}}),
            "p02": form({"a": 7, "b": 6}, {"fid": {"ok": 5, "checked": 5}}),
        },
    )
    out = analyze.personas(analyze.load(tmp_path / "round-1"), STUDY)
    r = out["rubric"]
    assert r["items"] == {"a": 6.5, "b": 5.5}
    assert r["mean"] == 6.0
    assert r["min_item"] == 5.5
    assert r["by_agent"] == {"p01": 5.5, "p02": 6.5}
    assert r["target_met"] is True
    assert out["checks"]["by_check"]["fid"] == {"ok": 9, "checked": 10, "ratio": 0.9}
    assert out["checks"]["ratio"] == 0.9


def test_target_not_met_when_one_item_low(tmp_path: Path) -> None:
    write_round(tmp_path, 1, {"p01": form({"a": 7, "b": 4})})
    r = analyze.personas(analyze.load(tmp_path / "round-1"), STUDY)["rubric"]
    assert r["mean"] == 5.5
    assert r["target_met"] is False  # item b = 4 < 4.5


def test_round_without_rubric_is_unchanged(tmp_path: Path) -> None:
    write_round(tmp_path, 1, {"p01": form()})
    out = analyze.personas(analyze.load(tmp_path / "round-1"), STUDY)
    assert "rubric" not in out and "checks" not in out
    assert out["sus_mean"] == 75.0


def test_paired_and_trend_via_main(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "study.json").write_text(json.dumps(STUDY))
    for n, v in ((1, 4), (2, 5), (3, 5), (4, 5)):
        write_round(tmp_path, n, {"p01": form({"a": v, "b": v}), "p02": form({"a": v, "b": v})})
    monkeypatch.setattr(sys, "argv", ["analyze.py", str(tmp_path)])
    assert analyze.main() == 0
    s = json.loads((tmp_path / "summary.json").read_text())
    assert s["paired"]["rubric"]["mean_change"] == 1.0
    assert s["rubric_trend"]["gains"] == [1.0, 0.0, 0.0]
    assert s["rubric_trend"]["flat_stop"] is True


def test_validate_rubric_and_checks(monkeypatch) -> None:
    import ux

    monkeypatch.setattr(ux, "STUDY", STUDY)
    assert ux.validate_rubric(form({"a": 1, "b": 7}, {"fid": {"ok": 1, "checked": 1}})) == []
    assert ux.validate_rubric(form()) == ["rubric: section required"]
    assert ux.validate_rubric(form({"a": 8, "b": 3}))[0].startswith("rubric.a")
    assert ux.validate_rubric(form({"a": 1}))[0].startswith("rubric.b")
    bad = ux.validate_rubric(form({"a": 1, "b": 1}, {"fid": {"ok": 6, "checked": 5}}))
    assert bad and bad[0].startswith("checks.fid")
    monkeypatch.setattr(ux, "STUDY", {})
    assert ux.validate_rubric(form()) == []  # studies without a rubric stay valid


def test_brief_has_rubric_fragments(monkeypatch) -> None:
    import ux

    monkeypatch.setattr(ux, "STUDY", {**STUDY, "login_by_agent": {"p01": {}}})
    v = ux.rubric_brief_values()
    assert '"rubric": {"a":1,"b":1}' in v["RUBRIC_FORM"] and '"checks"' in v["RUBRIC_FORM"]
    assert "`a`: A" in v["RUBRIC_TEXT"] and v["LOGIN_NOTE"]
    monkeypatch.setattr(ux, "STUDY", {})
    assert set(ux.rubric_brief_values().values()) == {""}
