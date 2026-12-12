"""operator/ci_cost.py: runs and runner minutes per merged pull request, from a fixture (no GitHub)."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ci_cost", ROOT / "operator" / "ci_cost.py")
cc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cc)


def job(name, seconds, conclusion="success"):
    start = "2026-01-01T10:00:00Z"
    end = f"2026-01-01T10:{seconds // 60:02d}:{seconds % 60:02d}Z"
    return {"name": name, "conclusion": conclusion, "started_at": start,
            "completed_at": start if conclusion == "skipped" else end}


RUNS = [
    {"id": 1, "name": "CI", "event": "pull_request"},
    {"id": 2, "name": "CI", "event": "push"},
    {"id": 3, "name": "merge-gate", "event": "workflow_run"},
    {"id": 4, "name": "merge-gate", "event": "issues"},
]
JOBS = {
    1: [job("backend", 61), job("frontend", 60), job("e2e-full (1)", 0, "skipped")],
    2: [job("backend", 125, "failure"), job("frontend", 1)],
    3: [job("gate", 17)],
    4: [job("gate", 0, "skipped")],
}


def test_a_job_bills_its_duration_rounded_up_and_a_skipped_job_nothing():
    assert cc.job_minutes(job("x", 61)) == 2
    assert cc.job_minutes(job("x", 60)) == 1
    assert cc.job_minutes(job("x", 1)) == 1
    assert cc.job_minutes(job("x", 0, "skipped")) == 0
    assert cc.job_minutes({"name": "x", "conclusion": None, "started_at": None, "completed_at": None}) == 0


def test_totals_ratios_and_tables():
    s = cc.summarize(RUNS, JOBS, merged=2)
    assert s["runs"] == 4
    assert s["minutes"] == 2 + 1 + 3 + 1 + 1          # 61 s, 60 s, 125 s, 1 s, 17 s; skipped jobs 0
    assert s["runs_per_pr"] == 2.0
    assert s["minutes_per_pr"] == 4.0
    assert s["by_workflow"]["CI"] == {"runs": 2, "minutes": 7}
    assert s["by_workflow"]["merge-gate"] == {"runs": 2, "minutes": 1}
    assert s["by_job"][("CI", "backend")] == {"ran": 2, "minutes": 5}
    assert s["by_job"][("merge-gate", "gate")] == {"ran": 1, "minutes": 1}
    text = cc.render(s, "o/r")
    assert "2 merged pull requests" in text and "4.0 runner minutes per merged pull request" in text
    assert "merge-gate" in text and "backend" in text


def test_no_merged_pull_request_gives_no_ratio():
    s = cc.summarize(RUNS, JOBS, merged=0)
    assert s["runs_per_pr"] is None
    assert "no merged pull request" in cc.render(s, "o/r")
