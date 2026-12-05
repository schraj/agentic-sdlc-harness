"""The ci-pipeline skill's pipeline scripts (skills/ci-pipeline/templates/ci/), run with node.

Pure functions are called through `node --input-type=module`; the command lines run against scratch git repositories,
with a stand-in `gh` that answers from a JSON file and logs what it was asked.
"""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CI = ROOT / "skills" / "ci-pipeline" / "templates" / "ci"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")


def js(code: str, cwd=None):
    """Run an ES module snippet that prints one JSON value; return it."""
    r = subprocess.run(["node", "--input-type=module", "-e", code], capture_output=True, text=True, cwd=cwd)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def imp(module: str, *names: str) -> str:
    return f"import {{ {', '.join(names)} }} from {json.dumps((CI / module).as_uri())};\n"


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def scratch_repo(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    git(path, "config", "user.email", "t@example.com")
    git(path, "config", "user.name", "t")
    return path


def commit(repo: Path, files: dict, msg: str) -> str:
    for f, text in files.items():
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text(text)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", msg)
    return git(repo, "rev-parse", "HEAD")


# --- e2e-plan.mjs ---------------------------------------------------------------------------------------------------

PR = {"event": "pull_request", "ref": "refs/pull/7/merge"}
MAIN = {"event": "push", "ref": "refs/heads/main"}


def plan(**kw):
    return js(imp("e2e-plan.mjs", "e2ePlan") + f"console.log(JSON.stringify(e2ePlan({json.dumps(kw)})));")


def test_plan_off_by_default_runs_the_whole_suite_on_every_event_and_never_the_alarm():
    for tiers in (None, "", "off", "true", "1", "ON", "On", "onn"):
        for ctx in (PR, MAIN, {"event": "schedule", "ref": "refs/heads/main"}):
            p = plan(tiers=tiers, **ctx)
            assert (p["tiers"], p["smoke"], p["full"], p["mainRed"], p["checkMain"]) == (False, False, True, False, False), (tiers, ctx)
            assert p["shards"] == [1, 2]


def test_plan_on_a_pull_request_runs_the_smoke_tier_and_checks_main_and_a_label_swaps_in_the_whole_suite():
    p = plan(tiers="on", **PR)
    assert (p["smoke"], p["full"], p["mainRed"], p["checkMain"]) == (True, False, False, True)
    assert plan(tiers=" on\n", **PR)["tiers"] is True                     # a stray space or newline in the setting
    for label in ("e2e-full", "parity", "parity-full"):
        p = plan(tiers="on", labels=["docs", label], **PR)
        assert (p["smoke"], p["full"], p["checkMain"]) == (False, True, True), label   # one suite per event


def test_plan_on_main_runs_the_whole_suite_and_the_alarm_other_branches_do_not():
    p = plan(tiers="on", **MAIN)
    assert (p["smoke"], p["full"], p["mainRed"], p["checkMain"]) == (False, True, True, False)
    assert plan(tiers="on", event="schedule", ref="refs/heads/main")["mainRed"] is True
    assert plan(tiers="on", event="workflow_dispatch", ref="refs/heads/topic")["mainRed"] is False


def test_legacy_runs_on_schedule_label_or_suite_change_and_only_the_changed_specs_when_only_specs_changed():
    assert plan(**MAIN)["legacy"] == "none"                               # main waits for the schedule
    assert plan(event="schedule", ref="refs/heads/main")["legacy"] == "all"
    assert plan(labels=["parity-full"], **PR)["legacy"] == "all"
    assert plan(changed=["apps/api/x.ts"], **PR)["legacy"] == "none"
    p = plan(changed=["e2e/specs/b.spec.ts", "e2e/pending/a.spec.ts", "README.md"], **PR)
    assert (p["legacy"], p["legacySpecs"], p["legacyShards"]) == ("changed", ["e2e/pending/a.spec.ts", "e2e/specs/b.spec.ts"], [1])
    assert plan(changed=["e2e/specs/b.spec.ts", "e2e/drivers/new.ts"], **PR)["legacy"] == "all"
    assert plan(changed=["playwright.config.ts"], **PR)["legacy"] == "all"
    p = plan(changed=["web/e2e/specs/b.spec.ts"], e2eDir="web", legacyShards=3, **PR)
    assert (p["legacy"], p["legacySpecs"]) == ("changed", ["e2e/specs/b.spec.ts"])   # relative to E2E_DIR
    assert plan(event="schedule", ref="refs/heads/main", legacyShards=3, shards="4")["legacyShards"] == [1, 2, 3]
    assert plan(shards="4", **PR)["shards"] == [1, 2, 3, 4]


def run_plan(env, *args):
    return subprocess.run(["node", str(CI / "e2e-plan.mjs"), *args], capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], **env})


def test_plan_command_writes_outputs_and_summary_and_refuses_a_bad_shard_count(tmp_path):
    out, summary = tmp_path / "out", tmp_path / "summary.md"
    r = run_plan({"E2E_TIERS": "on", "EVENT": "pull_request", "REF": "refs/pull/7/merge", "LABELS": "null",
                  "CHANGED": "e2e/specs/a.spec.ts\n", "E2E_DIR": ".", "E2E_SHARDS": "3",
                  "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary)})
    assert r.returncode == 0, r.stderr
    assert out.read_text() == ("tiers=on\nsmoke=true\nfull=false\nmain-red=false\ncheck-main=true\nshards=[1,2,3]\n"
                               "legacy=changed\nlegacy-specs=e2e/specs/a.spec.ts\nlegacy-shards=[1]\n")
    assert "two tiers on" in summary.read_text()
    assert run_plan({"EVENT": "push", "REF": "refs/heads/main", "E2E_SHARDS": "0"}).returncode != 0


def test_gate_passes_only_when_every_planned_e2e_job_succeeded():
    base = {"PLAN_RESULT": "success"}
    assert run_plan({**base, "PLAN_SMOKE": "false", "PLAN_FULL": "true", "SMOKE_RESULT": "skipped", "FULL_RESULT": "success"}, "--gate").returncode == 0
    assert run_plan({**base, "PLAN_SMOKE": "true", "PLAN_FULL": "false", "SMOKE_RESULT": "success", "FULL_RESULT": "skipped"}, "--gate").returncode == 0
    r = run_plan({**base, "PLAN_SMOKE": "false", "PLAN_FULL": "true", "SMOKE_RESULT": "skipped", "FULL_RESULT": "failure"}, "--gate")
    assert r.returncode == 1 and "e2e-full: failure" in r.stderr
    r = run_plan({**base, "PLAN_SMOKE": "false", "PLAN_FULL": "true", "SMOKE_RESULT": "skipped", "FULL_RESULT": "skipped"}, "--gate")
    assert r.returncode == 1                                              # planned, but did not run
    assert run_plan({"PLAN_RESULT": "failure"}, "--gate").returncode == 1


# --- select-pr-specs.mjs --------------------------------------------------------------------------------------------

def select(**kw):
    tree = kw.pop("tree", {})
    code = imp("select-pr-specs.mjs", "selectSpecs") + (
        f"const tree = {json.dumps(tree)};\n"
        f"const s = selectSpecs({{ ...{json.dumps(kw)}, exists: (p) => tree[p] ?? false }});\n"
        "console.log(JSON.stringify(s));")
    return js(code)


def matches(pattern: str, title: str) -> bool:
    return js(f"console.log(JSON.stringify(new RegExp({json.dumps(pattern)}, 'i').test({json.dumps(title)})));")


def test_select_smoke_only_when_nothing_is_cited_and_no_spec_changed():
    s = select(changed=["apps/api/src/orders.ts", "README.md", "e2e/drivers/new.ts"], body="Fixes the orders page.")
    assert s["pattern"] == "@smoke" and s["errors"] == []


def test_select_changed_specs_by_file_and_never_a_similar_name():
    s = select(changed=["e2e/specs/orders/cancel.spec.ts", "e2e/specs/orders/helpers.ts"])
    assert s["files"] == ["orders/cancel.spec.ts"]
    assert matches(s["pattern"], "new orders/cancel.spec.ts [S-02.01.03] Cancel › hides it")
    assert not matches(s["pattern"], "new orders/cancel.spec.tsx x")
    assert not matches(s["pattern"], "new x-orders/cancel.spec.ts y")
    assert not matches(s["pattern"], "new orders/list.spec.ts z")


def test_select_what_the_contract_cites_ids_and_evidence_tests_in_the_suite():
    contract = "item: GH#42\nstories: [S-02.01.03]\ndesign:\n  - A11  # the cancel rule\n  - 'QR-3'\ntier: standard\n"
    evidence = ("contract: GH#42\ncriteria:\n  - id: AC1\n    evidence:\n"
                "      - test: e2e/specs/orders/cancel.spec.ts::customer cancels an open order\n"
                "      - test: tests/test_mail.py::test_cancel_sends_one\n")
    s = select(contract=contract, evidence=evidence)
    assert s["ids"] == ["S-02.01.03", "A11", "QR-3"]
    assert s["cited"] == [{"file": "orders/cancel.spec.ts", "name": "customer cancels an open order"}]
    assert s["outside"] == ["tests/test_mail.py::test_cancel_sends_one"]
    p = s["pattern"]
    assert matches(p, "new orders/cancel.spec.ts [S-02.01.03] Cancel › hides it")
    assert not matches(p, "new orders/cancel.spec.ts [S-02.01.04] Other")
    assert not matches(p, "new orders/cancel.spec.ts [S-02.01.031] Other")
    assert matches(p, "new a/b.spec.ts [S-09.01.01] keeps the rule (A11)")
    assert not matches(p, "new a/b.spec.ts [S-09.01.01] keeps the rule (A111)")
    assert matches(p, "new a/b.spec.ts [S-09.01.01] keeps QR-3 under load")
    assert matches(p, "new orders/cancel.spec.ts [S-07.01.01] Cancel › customer cancels an open order")
    assert not matches(p, "new orders/other.spec.ts [S-07.01.01] Cancel › customer cancels an open order")


def test_select_the_e2e_line_names_ids_files_and_folders_and_a_bad_token_is_named():
    tree = {"orders": "dir", "orders/cancel.spec.ts": "file", "orders/helpers.ts": False}
    s = select(body="Title\n\ne2e: orders/ S-02.01\n  E2E: e2e/specs/orders/cancel.spec.ts, A3\nnot e2e: S-09", tree=tree)
    assert s["errors"] == [] and s["paths"] == ["orders/", "orders/cancel.spec.ts"] and s["ids"] == ["S-02.01", "A3"]
    assert matches(s["pattern"], "new orders/list.spec.ts x")
    assert matches(s["pattern"], "new a.spec.ts [S-02.01.07] y")                # a feature id selects its stories
    assert not matches(s["pattern"], "new a.spec.ts [S-02.011.07] y")
    bad = select(body="e2e: nowhere orders/helpers.ts cancel", tree=tree)
    assert [e.split('"')[1] for e in bad["errors"]] == ["nowhere", "orders/helpers.ts", "cancel"]


def test_select_command_on_a_scratch_repository(tmp_path):
    repo = scratch_repo(tmp_path / "app")
    commit(repo, {"e2e/specs/orders/cancel.spec.ts": "a\n", "e2e/specs/orders/list.spec.ts": "a\n", "e2e/specs/gone.spec.ts": "a\n"}, "base")
    git(repo, "checkout", "-q", "-b", "pr")
    (repo / "e2e/specs/gone.spec.ts").unlink()
    commit(repo, {"e2e/specs/orders/cancel.spec.ts": "b\n", ".agent/contract.yaml": "stories: [S-02.01.03]\n"}, "pr")
    git(repo, "checkout", "-q", "main")
    commit(repo, {"e2e/specs/orders/list.spec.ts": "main moved on\n"}, "main")
    git(repo, "checkout", "-q", "pr")

    def run(body):
        return subprocess.run(["node", str(CI / "select-pr-specs.mjs"), "--base", "main"], cwd=repo, capture_output=True,
                              text=True, env={**os.environ, "PR_BODY": body})
    ok = run("e2e: A11")
    assert ok.returncode == 0, ok.stderr
    pattern = ok.stdout.strip()
    assert pattern.split("|")[0] == "@smoke"
    assert matches(pattern, "new orders/cancel.spec.ts t") and not matches(pattern, "new orders/list.spec.ts t")
    assert matches(pattern, "new x.spec.ts [S-02.01.03] t") and matches(pattern, "new x.spec.ts t (A11)")
    assert "gone.spec.ts" not in pattern                                       # deleted files are not selected
    bad = run("e2e: orders/nope.spec.ts")
    assert bad.returncode == 2 and '"orders/nope.spec.ts"' in bad.stderr


# --- run-history.mjs ------------------------------------------------------------------------------------------------

def job(name, conclusion, failed_step=None):
    steps = [{"name": "infra: start the app", "conclusion": "failure" if failed_step == "infra" else "success"},
             {"name": "Run npx playwright test", "conclusion": "failure" if failed_step == "tests" else "success"}]
    return {"name": name, "conclusion": conclusion, "steps": steps}


def test_suite_outcome_counts_shards_only_and_an_infrastructure_failure_says_nothing():
    f = imp("run-history.mjs", "suiteOutcome") + "const o = (jobs) => suiteOutcome(jobs);\n"
    cases = {
        "green": [job("e2e-full (1)", "success"), job("e2e-full (2)", "success"), job("parity-legacy (1)", "failure", "tests")],
        "red": [job("e2e-full (1)", "success"), job("e2e-full (2)", "failure", "tests")],
        "infra": [job("e2e-full (1)", "success"), job("e2e-full (2)", "failure", "infra")],
        "both": [job("e2e-full (1)", "failure", "infra"), job("e2e-full (2)", "failure", "tests")],
        "cancelled": [job("e2e-full (1)", "success"), job("e2e-full (2)", "cancelled")],
        "none": [job("backend", "success")],
    }
    got = js(f + f"const c = {json.dumps(cases)}; console.log(JSON.stringify(Object.fromEntries(Object.entries(c).map(([k, v]) => [k, o(v)]))));")
    assert got == {"green": "green", "red": "red", "infra": None, "both": "red", "cancelled": None, "none": None}


def test_last_green_red_spells_failed_tests_culprit_command_author_and_times():
    code = imp("run-history.mjs", "lastGreen", "redSpells", "failedTests", "culpritCommand", "newestAuthor", "runTimes") + r"""
const run = (id, outcome, day, hour = 0) => ({ id, sha: String(id).padStart(2, '0').repeat(20), createdAt: new Date(Date.UTC(2030, 0, day, hour)).toISOString(), outcome });
const runs = [run(1, 'green', 1), run(2, 'red', 2, 0), run(3, 'red', 2, 6), run(4, 'green', 2, 12), run(5, 'green', 3), run(6, 'red', 4)];
const spells = redSpells(runs, (a, b) => Number(b.slice(0, 2)) - Number(a.slice(0, 2)), new Date(Date.UTC(2030, 0, 5)).toISOString());
const xml = `<testsuites><testsuite name="orders/cancel.spec.ts">
<testcase name="[S-02.01.03] Cancel › it&apos;s gone from the list" classname="orders/cancel.spec.ts" time="1.2"><failure message="x">boom</failure></testcase>
<testcase name="[S-02.01.03] Cancel › ok" classname="orders/cancel.spec.ts" time="0.4"></testcase>
<testcase name="[S-02.01.03] Cancel › skipped" classname="orders/cancel.spec.ts" time="0"><skipped/></testcase>
</testsuite></testsuites>`;
const f = failedTests([xml]);
console.log(JSON.stringify({
  last: lastGreen(runs, runs[2].createdAt).id, none: lastGreen([run(3, 'red', 3)], '2031-01-01'),
  spells, f, cmd: culpritCommand('aaa', 'bbb', f), cmdNone: culpritCommand(null, 'bbb', []),
  author: newestAuthor([{ number: 1, author: 'early', mergedAt: '2030-01-01T00:00:00Z' }, { number: 2, author: 'late', mergedAt: '2030-01-02T00:00:00Z' }, { number: 3, author: 'open', mergedAt: null }]),
  noAuthor: newestAuthor([]),
  times: runTimes({ createdAt: '2030-01-01T00:00:00Z' }, [{ startedAt: '2030-01-01T00:03:00Z', completedAt: '2030-01-01T00:10:00Z' }, { startedAt: '2030-01-01T00:04:00Z', completedAt: '2030-01-01T00:12:00Z' }]),
}));
"""
    got = js(code)
    assert got["last"] == 1 and got["none"] is None
    s1, s2 = got["spells"]
    assert (s1["hours"], s1["commitsToSearch"], s1["greenAgainAt"]) == (12, 1, "04" * 20)
    assert (s2["hours"], s2["greenAgainAt"], s2["lastGreen"]) == (24, None, "05" * 20)
    assert got["f"] == [{"file": "orders/cancel.spec.ts", "title": "[S-02.01.03] Cancel › it's gone from the list"}]
    assert got["cmd"] == "ci/find-culprit.sh aaa bbb -- 'orders/cancel.spec.ts' --grep 'it'\\''s gone from the list'"
    assert got["cmdNone"] == "ci/find-culprit.sh <LAST_GREEN_SHA> bbb -- <failing spec files>"
    assert got["author"] == "late" and got["noAuthor"] is None
    assert got["times"] == {"queued": 3, "working": 9}


# --- red-main-issue.mjs, with a stand-in gh -------------------------------------------------------------------------

FAKE_GH = r'''#!/usr/bin/env python3
import json, os, sys
a = sys.argv[1:]
state = json.load(open(os.environ["FAKE_GH_STATE"]))
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    log.write(json.dumps(a) + "\n")
if a[:2] == ["issue", "list"]:
    print(json.dumps(state["issues"]))
elif a[:2] == ["run", "view"] and "jobs" in a:
    print(json.dumps({"jobs": state["jobs"].get(a[2], [])}))
elif a[:2] == ["run", "view"]:
    print(json.dumps({"createdAt": state["createdAt"]}))
elif a[:2] == ["run", "list"]:
    print(json.dumps(state["runs"]))
elif a[0] == "api" and "/pulls" in a[1]:
    print(json.dumps(state["prs"].get(a[1].split("/")[-2], [])))
elif a[:2] == ["issue", "create"]:
    if "--assignee" in a and state.get("cannotAssign"):
        sys.exit("could not assign")
    print("https://github.example/o/r/issues/9")
'''


@pytest.fixture
def gh(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(FAKE_GH.replace("/usr/bin/env python3", sys.executable))
    (bin_dir / "gh").chmod(0o755)
    state, log = tmp_path / "gh-state.json", tmp_path / "gh-log.jsonl"

    def run(repo, state_data, *args):
        state.write_text(json.dumps(state_data))
        log.write_text("")
        env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_GH_STATE": str(state),
               "FAKE_GH_LOG": str(log), "GITHUB_REPOSITORY": "o/r", "GITHUB_SERVER_URL": "https://github.example"}
        env.pop("GITHUB_STEP_SUMMARY", None)
        r = subprocess.run(["node", str(CI / "red-main-issue.mjs"), *args], cwd=repo, capture_output=True, text=True, env=env)
        return r, [json.loads(l) for l in log.read_text().splitlines()]
    return run


def item(number, sha):
    return {"number": number, "title": f"BROKEN: main is red at {sha[:10]}", "body": f"<!-- red-main-sha: {sha} -->\nred\n"}


def test_check_fails_while_an_item_is_open_unless_the_pull_request_is_the_fix(gh, tmp_path):
    other = {"number": 3, "title": "BROKEN: legacy VM", "body": ""}
    r, _ = gh(tmp_path, {"issues": [other]}, "check", "--labels", "[]")
    assert r.returncode == 0 and "main is not red" in r.stdout
    r, _ = gh(tmp_path, {"issues": [other, item(4, "a" * 40)]}, "check", "--labels", '["docs"]')
    assert r.returncode == 1 and "#4" in r.stderr and "fixes-main" in r.stderr
    r, _ = gh(tmp_path, {"issues": [item(4, "a" * 40)]}, "check", "--labels", '["fixes-main"]')
    assert r.returncode == 0


def history(tmp_path):
    repo = scratch_repo(tmp_path / "app")
    green = commit(repo, {"a.txt": "1"}, "green")
    c1 = commit(repo, {"a.txt": "2"}, "api: harmless")
    c2 = commit(repo, {"a.txt": "3"}, "web: the culprit")
    junit = tmp_path / "new-1.xml"
    junit.write_text('<testsuites><testsuite><testcase name="[S-02.01.03] Cancel › gone" classname="orders/cancel.spec.ts" time="1">'
                     '<failure message="x"/></testcase></testsuite></testsuites>')
    state = {
        "issues": [], "createdAt": "2030-01-03T00:00:00Z",
        "jobs": {"9": [job("e2e-full (1)", "failure", "tests"), job("e2e-full (2)", "success")],
                 "8": [job("e2e-full (1)", "failure", "tests")],
                 "7": [job("e2e-full (1)", "success"), job("e2e-full (2)", "success")]},
        "runs": [{"databaseId": 7, "headSha": green, "headBranch": "main", "createdAt": "2030-01-01T00:00:00Z", "event": "push",
                  "updatedAt": "2030-01-01T00:10:00Z", "conclusion": "success"}],
        "prs": {c1: [{"number": 11, "author": "builder-a", "mergedAt": "2030-01-02T00:00:00Z"}],
                c2: [{"number": 12, "author": "builder-b", "mergedAt": "2030-01-02T06:00:00Z"}]},
    }
    return repo, green, c1, c2, junit, state


def test_alarm_opens_one_item_assigned_to_the_newest_merged_pull_requests_author(gh, tmp_path):
    repo, green, c1, c2, junit, state = history(tmp_path)
    r, calls = gh(repo, state, "alarm", "--sha", c2, "--run-id", "9", "--suite", "failure", "--junit", str(junit))
    assert r.returncode == 0, r.stderr
    create = next(c for c in calls if c[:2] == ["issue", "create"])
    title, body = create[create.index("--title") + 1], create[create.index("--body") + 1]
    assert title == f"BROKEN: main is red at {c2[:10]}"
    assert create[create.index("--assignee") + 1] == "builder-b"
    assert f"<!-- red-main-sha: {c2} -->" in body and "`orders/cancel.spec.ts` › [S-02.01.03] Cancel › gone" in body
    assert f"{green} ([run](https://github.example/o/r/actions/runs/7)" in body
    assert "## Commits since (2)" in body and "web: the culprit (#12)" in body and "fixes-main" in body
    assert f"ci/find-culprit.sh {green} {c2} -- 'orders/cancel.spec.ts' --grep 'gone'" in body


def test_alarm_with_no_green_run_and_an_account_that_cannot_be_assigned(gh, tmp_path):
    repo, green, c1, c2, junit, state = history(tmp_path)
    r, calls = gh(repo, {**state, "runs": [], "cannotAssign": True}, "alarm", "--sha", c2, "--run-id", "9", "--suite", "failure")
    assert r.returncode == 0, r.stderr
    creates = [c for c in calls if c[:2] == ["issue", "create"]]
    assert len(creates) == 2 and "--assignee" not in creates[1]
    body = creates[1][creates[1].index("--body") + 1]
    assert "Not assigned: @builder-b could not be assigned." in body
    assert "No green whole-suite run of main" in body and "a shard failed outside its tests" in body
    assert f"ci/find-culprit.sh <LAST_GREEN_SHA> {c2} -- <failing spec files>" in body


def test_alarm_updates_the_open_item_and_moves_it_only_forward(gh, tmp_path):
    repo, green, c1, c2, junit, state = history(tmp_path)
    r, calls = gh(repo, {**state, "issues": [item(5, c1)]}, "alarm", "--sha", c2, "--run-id", "9", "--suite", "failure", "--junit", str(junit))
    assert r.returncode == 0, r.stderr
    assert any(c[:3] == ["issue", "edit", "5"] and "--title" in c for c in calls)
    assert any(c[:3] == ["issue", "comment", "5"] for c in calls) and not any(c[:2] == ["issue", "create"] for c in calls)
    # an older commit's run finishing late does not move the item back
    r, calls = gh(repo, {**state, "issues": [item(5, c2)]}, "alarm", "--sha", c1, "--run-id", "8", "--suite", "failure", "--junit", str(junit))
    assert not any(c[:3] == ["issue", "edit", "5"] and "--title" in c for c in calls)
    assert any(c[:3] == ["issue", "comment", "5"] for c in calls)


def test_a_pass_closes_the_item_naming_the_run_but_only_from_a_commit_that_contains_the_red_one(gh, tmp_path):
    repo, green, c1, c2, junit, state = history(tmp_path)
    r, calls = gh(repo, {**state, "issues": [item(5, c1)]}, "alarm", "--sha", c2, "--run-id", "10", "--suite", "success")
    assert r.returncode == 0, r.stderr
    close = next(c for c in calls if c[:3] == ["issue", "close", "5"])
    assert "https://github.example/o/r/actions/runs/10" in close[close.index("--comment") + 1]
    r, calls = gh(repo, {**state, "issues": [item(5, c2)]}, "alarm", "--sha", c1, "--run-id", "10", "--suite", "success")
    assert not any(c[:2] == ["issue", "close"] for c in calls) and "stays open" in r.stdout


def test_an_infrastructure_failure_opens_nothing(gh, tmp_path):
    repo, green, c1, c2, junit, state = history(tmp_path)
    state["jobs"]["9"] = [job("e2e-full (1)", "failure", "infra"), job("e2e-full (2)", "success")]
    r, calls = gh(repo, state, "alarm", "--sha", c2, "--run-id", "9", "--suite", "failure", "--junit", str(junit))
    assert r.returncode == 0 and "infrastructure" in r.stdout.lower()
    assert not any(c[0] == "issue" and c[1] in ("create", "edit", "comment") for c in calls)


# --- red-main-report.mjs, time-budget.mjs ---------------------------------------------------------------------------

def test_report_from_a_saved_history(tmp_path):
    def r(i, outcome, day, hour=0, event="push", branch="main", queued=1.0, working=5.0):
        return {"id": i, "sha": f"{i:02d}" * 20, "branch": branch, "event": event, "outcome": outcome,
                "createdAt": f"2030-01-{day:02d}T{hour:02d}:00:00Z", "times": {"queued": queued, "working": working}}
    runs = [r(1, "green", 1), r(2, "red", 2), r(3, "green", 2, 12), r(4, "red", 3), r(5, None, 3, 1, "pull_request", "topic", 4.0, 3.0),
            r(6, "red", 3, 2, "workflow_dispatch", "topic")]
    f = tmp_path / "runs.json"
    f.write_text(json.dumps(runs))
    out = subprocess.run(["node", str(CI / "red-main-report.mjs"), "--runs", str(f)], cwd=tmp_path, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    md = out.stdout
    assert "4 whole-suite run(s) of main read" in md and "main went red 2 time(s) and is red now" in md
    assert "median 12.0 h" in md and "**still red**" in md
    assert "| pull requests | 1 | 4.0 min |" in md and "| main | 4 | 1.0 min |" in md


def test_time_budget_reports_tests_and_files_over_budget_without_failing(tmp_path):
    junit = tmp_path / "j.xml"
    junit.write_text('<testsuites><testsuite>'
                     '<testcase name="slow one" classname="orders/cancel.spec.ts" time="20.5"/>'
                     '<testcase name="quick" classname="orders/cancel.spec.ts" time="1"/>'
                     '<testcase name="ok" classname="orders/list.spec.ts" time="3"/></testsuite></testsuites>')
    r = subprocess.run(["node", str(CI / "time-budget.mjs"), "--test-budget", "10", "--file-budget", "15", str(junit)],
                       capture_output=True, text=True, env={"PATH": os.environ["PATH"]})
    assert r.returncode == 0, r.stderr
    assert "3 test(s), 24.5 s of test time; 1 test(s) and 1 file(s) over budget." in r.stdout
    assert "file `orders/cancel.spec.ts`: 21.5 s" in r.stdout and "test `orders/cancel.spec.ts` › slow one: 20.5 s" in r.stdout
    assert "::warning title=over time budget::orders/cancel.spec.ts" in r.stdout


# --- find-culprit.sh ------------------------------------------------------------------------------------------------

START_APP = """#!/usr/bin/env bash
# stands in for the hook: a process of its own on APP_PORT's behalf, recorded in APP_PIDFILE
echo "$DB_NAME" >> "$CULPRIT_TEST_DBS"
sleep 300 & echo $! >> "$APP_PIDFILE"; echo $! >> "$CULPRIT_TEST_DBS.pids"
"""
NPX = """#!/usr/bin/env bash
# stands in for `npx playwright test`: fails when the checked-out tree carries the defect
echo "npx $*" >> "$CULPRIT_TEST_RUNS"
grep -q broken app.txt && exit 1 || exit 0
"""


def with_hooks(repo: Path, app: str) -> str:
    """The first commit: the app, the stand-in hook and the culprit search, executable."""
    for f, text in {"app.txt": app, "ci/start-app.sh": START_APP, "ci/find-culprit.sh": (CI / "find-culprit.sh").read_text()}.items():
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text(text)
    (repo / "ci/start-app.sh").chmod(0o755)
    (repo / "ci/find-culprit.sh").chmod(0o755)
    return commit(repo, {}, "c0")


@pytest.mark.skipif(sys.platform == "win32", reason="bash")
def test_find_culprit_bisects_running_only_the_given_tests_and_stops_what_it_started(tmp_path):
    repo = scratch_repo(tmp_path / "app")
    shas = [with_hooks(repo, "fine 0\n")]
    for i in range(1, 7):
        shas.append(commit(repo, {"app.txt": ("broken" if i >= 4 else "fine") + f" {i}\n"}, f"change {i}"))
    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    (bin_dir / "npx").write_text(NPX); (bin_dir / "npx").chmod(0o755)
    dbs, runs = tmp_path / "dbs.txt", tmp_path / "runs.txt"
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "CULPRIT_INSTALL": "true", "CULPRIT_BUILD": "true",
           "CULPRIT_APP_PORT": "39417", "CULPRIT_START_TIMEOUT": "20", "CULPRIT_TEST_DBS": str(dbs), "CULPRIT_TEST_RUNS": str(runs),
           "CULPRIT_LOGS": str(tmp_path / "logs")}
    r = subprocess.run(["ci/find-culprit.sh", shas[0], "HEAD", "--", "orders/cancel.spec.ts", "--grep", "gone"],
                       cwd=repo, capture_output=True, text=True, env=env, timeout=120)
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[0] == f"first bad commit: {shas[4]} change 4"
    assert all("--project new --reporter list orders/cancel.spec.ts --grep gone" in l for l in runs.read_text().splitlines())
    names = dbs.read_text().split()
    assert len(names) == len(set(names)) >= 3                                  # a fresh database at every step
    assert git(repo, "symbolic-ref", "--short", "HEAD") == "main" and git(repo, "status", "--porcelain") == ""
    for pid in map(int, Path(f"{dbs}.pids").read_text().split()):          # every process the hook recorded was stopped
        with pytest.raises(ProcessLookupError):
            os.kill(pid, 0)


@pytest.mark.skipif(sys.platform == "win32", reason="bash")
def test_find_culprit_refuses_a_dirty_tree_and_stops_when_the_bad_commit_passes(tmp_path):
    repo = scratch_repo(tmp_path / "app")
    good = with_hooks(repo, "fine\n")
    commit(repo, {"app.txt": "still fine\n"}, "c1")
    bin_dir = tmp_path / "bin"; bin_dir.mkdir()
    (bin_dir / "npx").write_text(NPX); (bin_dir / "npx").chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "CULPRIT_INSTALL": "true", "CULPRIT_BUILD": "true",
           "CULPRIT_APP_PORT": "39418", "CULPRIT_TEST_DBS": str(tmp_path / "d"), "CULPRIT_TEST_RUNS": str(tmp_path / "r")}
    (repo / "app.txt").write_text("edited\n")
    r = subprocess.run(["ci/find-culprit.sh", good, "HEAD", "--", "x.spec.ts"], cwd=repo, capture_output=True, text=True, env=env)
    assert r.returncode == 2 and "working tree has changes" in r.stderr
    git(repo, "checkout", "--", "app.txt")
    r = subprocess.run(["ci/find-culprit.sh", good, "HEAD", "--", "x.spec.ts"], cwd=repo, capture_output=True, text=True, env=env, timeout=60)
    assert r.returncode == 1 and "nothing to search" in r.stderr
