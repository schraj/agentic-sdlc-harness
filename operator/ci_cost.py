#!/usr/bin/env python3
"""Runs and runner minutes per merged pull request of a run's application repository.

usage: ci_cost.py OWNER/REPO OUT.txt

Reads every workflow run of the repository and every job of each run (all attempts) with the
operator's `gh` login, and writes to OUT.txt, and prints: the runs, the runner minutes, the pull
requests merged on GitHub, runs and minutes per merged pull request, and a table by workflow and by
job. A job bills its duration rounded up to the minute (at least one, if it ran); a skipped job bills
nothing. The minutes are runner minutes as GitHub counts them for billing, whatever the repository's
plan charges for them. Standard library only. Called by `build.sh close`.
"""
import json
import math
import os
import subprocess
import sys
from datetime import datetime


def _time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def job_minutes(job):
    """Billed minutes of one job: its duration rounded up to the minute, 0 when it did not run."""
    if job.get("conclusion") == "skipped":
        return 0
    start, end = _time(job.get("started_at")), _time(job.get("completed_at"))
    if not start or not end:
        return 0
    return max(1, math.ceil((end - start).total_seconds() / 60))


def summarize(runs, jobs_by_run, merged):
    """runs: [{id, name}]; jobs_by_run: {run id: [job]}; merged: merged pull requests."""
    by_workflow, by_job, total = {}, {}, 0
    for run in runs:
        w = run.get("name") or "?"
        row = by_workflow.setdefault(w, {"runs": 0, "minutes": 0})
        row["runs"] += 1
        for job in jobs_by_run.get(run["id"], []):
            m = job_minutes(job)
            row["minutes"] += m
            total += m
            if job.get("conclusion") == "skipped":
                continue
            j = by_job.setdefault((w, job.get("name") or "?"), {"ran": 0, "minutes": 0})
            j["ran"] += 1
            j["minutes"] += m
    return {"runs": len(runs), "minutes": total, "merged": merged,
            "runs_per_pr": round(len(runs) / merged, 1) if merged else None,
            "minutes_per_pr": round(total / merged, 1) if merged else None,
            "by_workflow": by_workflow, "by_job": by_job}


def render(s, repo):
    lines = [f"CI cost of {repo}: {s['runs']} workflow runs, {s['minutes']} runner minutes, "
             f"{s['merged']} merged pull requests"]
    if s["merged"]:
        lines.append(f"{s['runs_per_pr']} runs and {s['minutes_per_pr']} runner minutes per merged pull request")
    else:
        lines.append("no merged pull request: no ratio")
    lines += ["", "By workflow:", f"  {'workflow':40} {'runs':>6} {'minutes':>8}"]
    for w, r in sorted(s["by_workflow"].items(), key=lambda kv: -kv[1]["minutes"]):
        lines.append(f"  {w[:40]:40} {r['runs']:>6} {r['minutes']:>8}")
    lines += ["", "By job (jobs that ran):", f"  {'workflow / job':60} {'ran':>6} {'minutes':>8}"]
    for (w, j), r in sorted(s["by_job"].items(), key=lambda kv: -kv[1]["minutes"]):
        lines.append(f"  {(w + ' / ' + j)[:60]:60} {r['ran']:>6} {r['minutes']:>8}")
    return "\n".join(lines) + "\n"


def gh_lines(path, jq):
    """One JSON value per line from every page of a GitHub API list, with the operator's own login."""
    env = {k: v for k, v in os.environ.items() if k != "GH_TOKEN"}
    out = subprocess.run(["gh", "api", "--paginate", path, "--jq", jq], capture_output=True, text=True,
                         env=env, check=True).stdout
    return [json.loads(l) for l in out.splitlines() if l.strip()]


def main(argv):
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    repo, out = argv
    runs = gh_lines(f"repos/{repo}/actions/runs?per_page=100", ".workflow_runs[] | {id, name}")
    jobs = {r["id"]: gh_lines(f"repos/{repo}/actions/runs/{r['id']}/jobs?per_page=100&filter=all",
                              ".jobs[] | {name, conclusion, started_at, completed_at}") for r in runs}
    merged = len(gh_lines(f"repos/{repo}/pulls?state=closed&per_page=100", ".[] | select(.merged_at != null) | .number"))
    text = render(summarize(runs, jobs, merged), repo)
    with open(out, "w") as f:
        f.write(text)
    print(text, end="")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
