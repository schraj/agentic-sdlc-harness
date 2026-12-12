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


def test_legacy_every_pr_runs_the_whole_legacy_suite_on_every_pull_request_and_push_to_main():
    code = {"files": ["src/x.ts"], "changed": ["src/x.ts"]}
    for ctx in (PR, MAIN, {"event": "schedule", "ref": "refs/heads/main"}, {"event": "workflow_dispatch", "ref": "refs/heads/main"}):
        p = plan(legacyEveryPr="on", legacyShards=3, **code, **ctx)
        assert (p["legacy"], p["legacySpecs"], p["legacyShards"]) == ("all", [], [1, 2, 3]), ctx
    assert plan(legacyEveryPr="on", files=["docs/a.md"], changedFiles=1, listed=1, **PR)["legacy"] == "none"            # documents only: nothing runs
    p = plan(legacyEveryPr="on", changed=["e2e/specs/b.spec.ts"], files=["e2e/specs/b.spec.ts"], **PR)
    assert p["legacy"] == "all"                                                             # the whole suite, not the changed specs
    for setting in (None, "", "off", "true", "ON", "onn"):                                  # exactly `on`, as merge-check.mjs reads it
        assert plan(legacyEveryPr=setting, **code, **PR)["legacy"] == "none", setting
        assert plan(legacyEveryPr=setting, **MAIN)["legacy"] == "none", setting
    assert plan(legacyEveryPr=" on\n", **code, **PR)["legacy"] == "all"


def test_a_pull_request_that_runs_the_whole_legacy_suite_runs_the_whole_new_suite_for_the_comparison():
    # the comparison reads e2e-full's reports: with the tiers on, a pull request that runs all of legacy runs all of new
    p = plan(tiers="on", legacyEveryPr="on", files=["src/x.ts"], **PR)
    assert (p["smoke"], p["full"], p["legacy"], p["checkMain"]) == (False, True, "all", True)
    p = plan(tiers="on", files=["e2e/drivers/x.ts"], changed=["e2e/drivers/x.ts"], **PR)
    assert (p["smoke"], p["full"], p["legacy"]) == (False, True, "all")
    p = plan(tiers="on", files=["e2e/specs/a.spec.ts"], changed=["e2e/specs/a.spec.ts"], **PR)
    assert (p["smoke"], p["full"], p["legacy"]) == (True, False, "changed")                 # changed specs alone are not compared


def test_plan_command_reads_legacy_every_pr_from_the_workflow(tmp_path):
    out = tmp_path / "out"
    r = run_plan({"EVENT": "push", "REF": "refs/heads/main", "LEGACY_EVERY_PR": "on", "LEGACY_SHARDS": "2", "GITHUB_OUTPUT": str(out)})
    assert r.returncode == 0, r.stderr
    assert "legacy=all\n" in out.read_text() and "legacy-shards=[1,2]\n" in out.read_text()
    assert "every pull request and every push to main" in r.stderr


def test_plan_code_is_true_when_a_code_file_is_removed():
    assert plan(files=["docs/a.md", "AGENTS.md"], changedFiles=2, listed=2, **PR)["code"] is False
    assert plan(files=["docs/a.md", "src/gone.ts"], changed=["docs/a.md"], **PR)["code"] is True   # removed: not in `changed`
    for ctx in (MAIN, {"event": "schedule", "ref": "refs/heads/main"}):
        assert plan(files=["docs/a.md"], **ctx)["code"] is True                    # only a pull request can be documents only
    assert plan(files=[], **PR)["code"] is True                                    # no list: never assume documents
    p = plan(tiers="on", files=["docs/a.md"], labels=["parity-full"], changedFiles=1, listed=1, **PR)
    assert (p["smoke"], p["full"], p["legacy"], p["checkMain"]) == (False, False, "none", False)   # the checks job alone


def test_a_file_renamed_into_docs_is_code_for_the_plan():
    # the workflow passes a renamed file's old name beside its new one (previous_filename)
    assert plan(files=["docs/orders.ts", "src/orders.ts"], **PR)["code"] is True
    for name in ("ci.yml", "ci-node.yml"):
        wf = (ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text()
        assert """--jq '.[] | .filename, (.previous_filename // empty)'""" in wf, name


def test_plan_takes_a_pull_request_with_more_files_than_github_lists_for_code():
    # GitHub lists at most a set number of a pull request's files; the pull request says how many it changes
    assert plan(files=["docs/a.md"], changedFiles=3001, listed=3000, **PR)["code"] is True
    assert plan(files=["docs/a.md"], changedFiles=1, listed=1, **PR)["code"] is False
    for missing in (None, "", "many", "1.5"):
        assert plan(files=["docs/a.md"], changedFiles=missing, listed=1, **PR)["code"] is True, missing
    for changed, code in (("3001", "true"), ("1", "false"), ("", "true"), ("null", "true"), (" 1 ", "false")):
        r = run_plan({"EVENT": "pull_request", "REF": "refs/pull/7/merge", "FILES": "docs/a.md\n", "LISTED": "1", "PR_CHANGED_FILES": changed})
        assert r.returncode == 0 and f"code={code}\n" in r.stdout, (changed, r.stdout, r.stderr)
    for name in ("ci.yml", "ci-node.yml"):
        plan_step = (ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text().split("- id: plan")[1].split("\n      - ")[0]
        assert "PR_CHANGED_FILES: ${{ github.event.pull_request.changed_files }}" in plan_step and "LISTED=" in plan_step, name
        assert plan_step.count("gh api --paginate") == plan_step.count("gh api"), name


def test_merge_check_the_switch_allow_list_needs_the_review_and_travels_with_the_code_it_allows():
    # an entry must land with the line it allows (an entry that matches nothing fails the switch check), so the list is
    # a reviewed list, not a gate, although it sits under ci/
    for env in ({}, {"MERGE_GATE": "1"}):
        assert mc("""console.log(JSON.stringify([isGate('ci/switch-allowed.txt'), isGate('ci/test-switch-check.mjs'),
          needsReviewerApproval(['ci/switch-allowed.txt']),
          besideGates(['ci/switch-allowed.txt', 'src/a.test.ts'])]));""", **env) == [False, True, True, ["ci/switch-allowed.txt", "src/a.test.ts"]]
    assert mc("console.log(JSON.stringify(needsReviewerApproval(['ci/switch-allowed.txt'])));", UNREVIEWED_PATHS="ci/") is True


DOC_SETS = [["docs/a.md"], ["AGENTS.md", "CLAUDE.md", "FINAL-REPORT.md", "docs/decisions/DR-01.md"], ["README.md"], ["docs/a.md", "src/x.ts"],
            ["e2e/parity-exceptions.yaml"], ["documents/x.md"], ["web/AGENTS.md"], ["ci/merge-check.mjs"], ["docs/ci/x.md"]]


def test_plan_and_merge_check_agree_on_what_a_document_is():
    code = js(imp("e2e-plan.mjs", "e2ePlan") + f"console.log(JSON.stringify({json.dumps(DOC_SETS)}.map((files) => e2ePlan({{ event: 'pull_request', files, changedFiles: files.length, listed: files.length }}).code)));")
    reviewed = mc(f"console.log(JSON.stringify({json.dumps(DOC_SETS)}.map(needsReviewerApproval)));", MERGE_GATE="1")
    assert code == reviewed == [False, False, True, True, True, True, True, True, False]
    assert js(imp("e2e-plan.mjs", "DOCUMENTS") + "console.log(JSON.stringify(DOCUMENTS));") == ["docs/", "AGENTS.md", "CLAUDE.md", "FINAL-REPORT.md"]


def run_plan(env, *args):
    return subprocess.run(["node", str(CI / "e2e-plan.mjs"), *args], capture_output=True, text=True,
                          env={"PATH": os.environ["PATH"], **env})


def test_plan_command_writes_outputs_and_summary_and_refuses_a_bad_shard_count(tmp_path):
    out, summary = tmp_path / "out", tmp_path / "summary.md"
    r = run_plan({"E2E_TIERS": "on", "EVENT": "pull_request", "REF": "refs/pull/7/merge", "LABELS": "null",
                  "CHANGED": "e2e/specs/a.spec.ts\n", "E2E_DIR": ".", "E2E_SHARDS": "3",
                  "GITHUB_OUTPUT": str(out), "GITHUB_STEP_SUMMARY": str(summary)})
    assert r.returncode == 0, r.stderr
    assert out.read_text() == ("tiers=on\ncode=true\nsmoke=true\nfull=false\nmain-red=false\ncheck-main=true\nshards=[1,2,3]\n"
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
    s = select(contracts=[contract], evidence=[evidence])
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


def test_select_reads_every_contract_and_evidence_file_it_is_given():
    s = select(contracts=["item: GH#1\nstories: [S-01.01.01]\n", "item: GH#2\ndesign: [A4]\n"],
               evidence=["contract: GH#1\ncriteria:\n  - id: AC1\n    evidence:\n      - test: e2e/specs/a.spec.ts::one\n",
                         "contract: GH#2\ncriteria:\n  - id: AC1\n    evidence:\n      - test: e2e/specs/b.spec.ts::two\n"])
    assert s["ids"] == ["S-01.01.01", "A4"]
    assert s["cited"] == [{"file": "a.spec.ts", "name": "one"}, {"file": "b.spec.ts", "name": "two"}]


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
    commit(repo, {"e2e/specs/orders/cancel.spec.ts": "a\n", "e2e/specs/orders/list.spec.ts": "a\n", "e2e/specs/gone.spec.ts": "a\n",
                  ".agent/contracts/GH#1.yaml": "item: GH#1\nstories: [S-01.01.01]\n"}, "base")   # an earlier item's
    git(repo, "checkout", "-q", "-b", "pr")
    (repo / "e2e/specs/gone.spec.ts").unlink()
    commit(repo, {"e2e/specs/orders/cancel.spec.ts": "b\n", ".agent/contracts/GH#2.yaml": "item: GH#2\nstories: [S-02.01.03]\n",
                  ".agent/evidence/GH#2.yaml": "contract: GH#2\ncriteria:\n  - id: AC1\n    evidence:\n"
                                               "      - test: e2e/specs/orders/list.spec.ts::keeps the list\n"}, "pr")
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
    assert matches(pattern, "new orders/list.spec.ts keeps the list")          # the branch's evidence
    assert not matches(pattern, "new x.spec.ts [S-01.01.01] t")                # a contract the branch did not touch
    assert "gone.spec.ts" not in pattern                                       # deleted files are not selected
    bad = run("e2e: orders/nope.spec.ts")
    assert bad.returncode == 2 and '"orders/nope.spec.ts"' in bad.stderr


# --- run-history.mjs ------------------------------------------------------------------------------------------------

def job(name, conclusion, failed_step=None):
    steps = [{"name": "infra: database", "conclusion": "failure" if failed_step == "infra" else "success"},
             {"name": "Run npx playwright test", "conclusion": "failure" if failed_step == "tests" else "success"}]
    return {"name": name, "conclusion": conclusion, "steps": steps}


def test_run_outcome_any_failed_job_is_red_and_an_infrastructure_failure_says_nothing():
    f = imp("run-history.mjs", "runOutcome") + "const o = (jobs) => runOutcome(jobs);\n"
    cases = {
        "green": [job("backend", "success"), job("e2e-full (1)", "success"), job("e2e-full (2)", "success")],
        "red": [job("e2e-full (1)", "success"), job("e2e-full (2)", "failure", "tests")],
        "backend": [job("backend", "failure", "tests"), job("e2e-full (1)", "success"), job("e2e-full (2)", "success")],
        "legacy": [job("e2e-full (1)", "success"), job("e2e-full (2)", "success"), job("parity-legacy (1)", "failure", "tests")],
        "plan": [job("checks", "failure", "tests")],
        "timed out": [job("frontend", "timed_out"), job("e2e-full (1)", "success")],
        "infra": [job("e2e-full (1)", "success"), job("e2e-full (2)", "failure", "infra")],
        "infra elsewhere": [job("backend", "failure", "infra"), job("e2e-full (1)", "success")],
        "both": [job("e2e-full (1)", "failure", "infra"), job("e2e-full (2)", "failure", "tests")],
        "cancelled": [job("e2e-full (1)", "success"), job("e2e-full (2)", "cancelled")],
        "alarm itself": [job("e2e-full (1)", "success"), job("main-red", "failure", "tests")],
        "none": [job("backend", "success")],
    }
    got = js(f + f"const c = {json.dumps(cases)}; console.log(JSON.stringify(Object.fromEntries(Object.entries(c).map(([k, v]) => [k, o(v)]))));")
    assert got == {"green": "green", "red": "red", "backend": "red", "legacy": "red", "plan": "red", "timed out": "red",
                   "infra": None, "infra elsewhere": None, "both": "red", "cancelled": None, "alarm itself": "green", "none": None}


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


def test_alarm_names_the_plan_job_when_it_failed_and_nothing_else_ran(gh, tmp_path):
    repo, green, c1, c2, junit, state = history(tmp_path)
    state["jobs"]["9"] = [job("checks", "failure", "tests"), {"name": "backend", "conclusion": "skipped", "steps": []},
                          {"name": "e2e-full", "conclusion": "skipped", "steps": []}]
    r, calls = gh(repo, state, "alarm", "--sha", c2, "--run-id", "9", "--suite", "failure", "--junit", str(tmp_path / "none-*.xml"))
    assert r.returncode == 0, r.stderr
    body = next(c for c in calls if c[:2] == ["issue", "create"])
    body = body[body.index("--body") + 1]
    assert "## Failed jobs (1)\n- checks" in body, body

def test_alarm_with_no_green_run_and_an_account_that_cannot_be_assigned(gh, tmp_path):
    repo, green, c1, c2, junit, state = history(tmp_path)
    r, calls = gh(repo, {**state, "runs": [], "cannotAssign": True}, "alarm", "--sha", c2, "--run-id", "9", "--suite", "failure")
    assert r.returncode == 0, r.stderr
    creates = [c for c in calls if c[:2] == ["issue", "create"]]
    assert len(creates) == 2 and "--assignee" not in creates[1]
    body = creates[1][creates[1].index("--body") + 1]
    assert "Not assigned: @builder-b could not be assigned." in body
    assert "No green whole-suite run of main" in body and "a job failed outside its tests" in body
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


def test_alarm_opens_the_item_for_a_failed_job_outside_the_suite_and_names_the_job(gh, tmp_path):
    repo, green, c1, c2, junit, state = history(tmp_path)
    state["jobs"]["9"] = [job("backend", "failure", "tests"), job("e2e-full (1)", "success"), job("e2e-full (2)", "success"),
                          {"name": "main-red", "conclusion": None, "steps": []}]
    r, calls = gh(repo, state, "alarm", "--sha", c2, "--run-id", "9", "--suite", "failure")
    assert r.returncode == 0, r.stderr
    create = next(c for c in calls if c[:2] == ["issue", "create"])
    body = create[create.index("--body") + 1]
    assert f"<!-- red-main-sha: {c2} -->" in body and "## Failed jobs (1)" in body and "- backend" in body
    assert "No failed test in the reports" in body and "main-red" not in body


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


# --- design-change-check.mjs ----------------------------------------------------------------------------------------
# A commit that changes the design needs an entry in the design-change log naming the commit and the part it changes.
# Each case builds a scratch repository and runs the check on it.

GATE_ENV = ("GH_API_FIXTURE", "REQUIRE_CLASSES", "GITHUB_REPOSITORY", "REVIEWER_LOGINS", "AGENT_LOGINS", "DESIGN_PATHS",
            "DESIGN_LOG", "REQUIRED_CHECKS", "LEGACY_EVERY_PR", "E2E_DIR", "GATE_PATHS", "REVIEWED_LISTS", "GATE_COMPANIONS",
            "MERGE_GATE", "GITHUB_RUN_ID", "GITHUB_SERVER_URL")


def gate_env(**env):
    """The environment without any gate setting of the machine the tests run on, plus `env`."""
    return {**{k: v for k, v in os.environ.items() if k not in GATE_ENV}, **env}


def design_check(repo: Path, base: str, **env):
    return subprocess.run(["node", str(CI / "design-change-check.mjs"), "--base", base, "--head", "HEAD"], cwd=repo,
                          capture_output=True, text=True, env=gate_env(**env))


def design_commit(tmp_path, sections_line, message="Change the design", design="docs/system-design.md",
                  log="docs/design-changes.md", **env):
    """One design commit after the base, logged with `sections_line` (None: not logged); the check's exit status."""
    design_commit.n = getattr(design_commit, "n", 0) + 1
    repo = scratch_repo(tmp_path / f"design-{design_commit.n}")
    base = commit(repo, {design: "# Design\n"}, "base")
    sha = commit(repo, {design: "# Design\n\nchanged\n"}, message)[:7]
    if sections_line is not None:
        commit(repo, {log: f"# Design changes\n\n## 1. A change (commit `{sha}`)\n\n{sections_line}\n"}, "Log the design change")
    return design_check(repo, base, **env).returncode


def test_design_check_passes_an_entry_that_names_the_commit_and_a_section_statement_or_record(tmp_path):
    for line in ('- **Sections changed:** 10 ("Test strategy")', "- **Sections changed:** §14",
                 "- **Sections changed:** statement A12", "- **Sections changed:** DR-07", "- **Sections changed:** 6.1"):
        assert design_commit(tmp_path, line) == 0, line


def test_design_check_fails_a_design_commit_with_no_entry_even_when_its_message_claims_an_exemption(tmp_path):
    assert design_commit(tmp_path, None) == 1
    assert design_commit(tmp_path, None, "Status line\n\nNot-a-design-change: only a status line") == 1


def test_design_check_fails_an_entry_whose_sections_line_names_no_part(tmp_path):
    for line in ("- **Sections changed:** a few, maybe 3 lines",      # a bare number is not a section
                 "- **Sections changed:** none", "- some other line"):
        assert design_commit(tmp_path, line) == 1, line


def test_design_check_reads_the_design_and_its_log_where_the_settings_say(tmp_path):
    where = {"design": "design/architecture.md", "log": "design/changes.md"}
    settings = {"DESIGN_PATHS": "design/architecture.md, design/records", "DESIGN_LOG": "design/changes.md"}
    assert design_commit(tmp_path, None, **where, **settings) == 1
    assert design_commit(tmp_path, "- **Sections changed:** A1", **where, **settings) == 0
    assert design_commit(tmp_path, None, **where) == 0            # without the settings that file is not the design
    # the log is read only where the setting says: an entry in the default file does not count
    assert design_commit(tmp_path, "- **Sections changed:** A1", design="design/architecture.md", **settings) == 1


def test_design_check_does_not_count_a_merge_that_only_brings_in_a_logged_change_and_counts_one_that_edits_the_design(tmp_path):
    repo = scratch_repo(tmp_path / "app")
    commit(repo, {"docs/system-design.md": "# Design\n", "docs/decisions/DR-01.md": "# DR-01\n"}, "base")
    git(repo, "checkout", "-qb", "item")
    item_sha = commit(repo, {"docs/decisions/DR-01.md": "# DR-01\n\nappendix\n"}, "Appendix")[:7]
    git(repo, "checkout", "-q", "main")
    main_sha = commit(repo, {"docs/system-design.md": "# Design\n\nA1 changed\n"}, "A1")[:7]
    log = f"# Design changes\n\n## 1. A1 (commit `{main_sha}`)\n\n- **Sections changed:** A1\n"
    main_head = commit(repo, {"docs/design-changes.md": log}, "Log A1")
    git(repo, "checkout", "-q", "item")
    git(repo, "merge", "-q", "--no-edit", "main")
    commit(repo, {"docs/design-changes.md": log + f"\n## 2. Appendix (commit `{item_sha}`)\n\n- **Sections changed:** DR-01\n"},
           "Log the appendix")
    assert design_check(repo, main_head).returncode == 0
    # A merge whose result differs from both parents in a design file is a design change of its own.
    git(repo, "checkout", "-q", "main")
    main2 = commit(repo, {"docs/system-design.md": "# Design\n\nA1 changed\n\nA2 on main\n"}, "A2")
    git(repo, "checkout", "-q", "item")
    commit(repo, {"docs/system-design.md": "# Design\n\nA1 changed\n\nA2 on item\n"}, "A2 item")
    assert subprocess.run(["git", "-C", str(repo), "merge", "-q", "--no-edit", "main"], capture_output=True).returncode != 0   # a conflict
    commit(repo, {"docs/system-design.md": "# Design\n\nA1 changed\n\nA2 resolved\n"}, "Resolve A2 by hand")
    resolved = design_check(repo, main2)
    assert resolved.returncode == 1 and "Resolve A2 by hand" in resolved.stderr


def test_design_check_counts_a_merge_that_drops_a_logged_design_change_from_the_other_line(tmp_path):
    repo = scratch_repo(tmp_path / "app")
    commit(repo, {"docs/system-design.md": "# Design\n\nA7 as approved\n"}, "base")
    git(repo, "checkout", "-qb", "item")
    commit(repo, {"code.txt": "code\n"}, "Code only")
    git(repo, "checkout", "-q", "main")
    a7 = commit(repo, {"docs/system-design.md": "# Design\n\nA7 changed\n"}, "A7")[:7]
    main_head = commit(repo, {"docs/design-changes.md": f"# Design changes\n\n## 1. A7 (commit `{a7}`)\n\n- **Sections changed:** A7\n"}, "Log A7")
    git(repo, "checkout", "-q", "item")
    git(repo, "merge", "-q", "-s", "ours", "--no-edit", "-m", "Merge main, keeping ours", "main")   # as git merge -s ours does
    dropped = design_check(repo, main_head)
    assert dropped.returncode == 1 and "Merge main, keeping ours" in dropped.stderr



DESIGN_TEXT = "# Design\n\nA1 as approved\n\nmiddle\n\nmore\n\nA9 as approved\n"


def two_lines(tmp_path, on_main, on_item):
    """A repository whose `main` and `item` each changed and logged the design since the base; `item` is checked out.
    Returns (repo, main's head, the log both lines' entries make)."""
    repo = scratch_repo(tmp_path / "app")
    commit(repo, {"docs/system-design.md": DESIGN_TEXT, "docs/design-changes.md": "# Design changes\n"}, "base")
    git(repo, "checkout", "-qb", "item")
    item_sha = commit(repo, {"docs/system-design.md": on_item}, "Change on item")[:7]
    git(repo, "checkout", "-q", "main")
    main_sha = commit(repo, {"docs/system-design.md": on_main}, "Change on main")[:7]
    log = (f"# Design changes\n\n## 1. On main (commit `{main_sha}`)\n\n- **Sections changed:** A1\n"
           f"\n## 2. On item (commit `{item_sha}`)\n\n- **Sections changed:** A9\n")
    main_head = commit(repo, {"docs/design-changes.md": log}, "Log the change on main")
    git(repo, "checkout", "-q", "item")
    return repo, main_head, log


def test_design_check_does_not_count_a_merge_that_is_gits_own_join_of_two_logged_changes_to_one_file(tmp_path):
    a1, a9 = DESIGN_TEXT.replace("A1 as approved", "A1 changed"), DESIGN_TEXT.replace("A9 as approved", "A9 changed")
    repo, main_head, log = two_lines(tmp_path, on_main=a1, on_item=a9)
    git(repo, "merge", "-q", "--no-edit", "-m", "Merge main into item", "main")
    assert (repo / "docs/system-design.md").read_text() == a1.replace("A9 as approved", "A9 changed")
    joined = design_check(repo, main_head)
    assert joined.returncode == 0, joined.stderr
    # wording added in the merge commit itself is a design change of its own
    (repo / "docs/system-design.md").write_text(a1.replace("A9 as approved", "A9 changed") + "\nadded by hand\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "--amend", "-m", "Merge main into item, with a line of its own")
    evil = design_check(repo, main_head)
    assert evil.returncode == 1 and "Merge main into item, with a line of its own" in evil.stderr


def test_design_check_does_not_count_a_merge_of_a_base_branch_that_squashed_what_this_line_was_built_on(tmp_path):
    repo = scratch_repo(tmp_path / "app")
    commit(repo, {"docs/system-design.md": DESIGN_TEXT, "docs/design-changes.md": "# Design changes\n"}, "base")
    a1 = DESIGN_TEXT.replace("A1 as approved", "A1 changed")
    git(repo, "checkout", "-qb", "first")
    first_sha = commit(repo, {"docs/system-design.md": a1}, "A1")[:7]
    log = f"# Design changes\n\n## 1. A1 (commit `{first_sha}`)\n\n- **Sections changed:** A1\n"
    commit(repo, {"docs/design-changes.md": log}, "Log A1")
    git(repo, "checkout", "-qb", "second")                       # built on the first pull request's head
    second_sha = commit(repo, {"docs/system-design.md": a1.replace("A9 as approved", "A9 changed")}, "A9")[:7]
    log += f"\n## 2. A9 (commit `{second_sha}`)\n\n- **Sections changed:** A9\n"
    commit(repo, {"docs/design-changes.md": log}, "Log A9")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--squash", "first")                # the first pull request lands as one new commit
    git(repo, "commit", "-q", "-m", "A1 (squashed)")
    main_head = git(repo, "rev-parse", "HEAD")
    git(repo, "checkout", "-q", "second")
    git(repo, "merge", "-q", "--no-edit", "-X", "ours", "-m", "Merge main after the squash", "main")   # the log conflicts; the design does not
    assert git(repo, "diff", "HEAD^1", "HEAD") == ""              # the merge brings in nothing this line did not hold
    after = design_check(repo, main_head)
    assert after.returncode == 0, after.stderr


# With classes required: the class must be the reviewer's, shown in a review on GitHub. GitHub's answers come from a
# fixture file (GH_API_FIXTURE); each case breaks one rule.
REVIEWER = "reviewer-bot[bot]"
AGENT = "runner-bot[bot]"


def review_by(login, body):
    return {"user": {"login": login}, "state": "APPROVED", "body": body}


CLASS_FIXTURE = {
    "repos/o/app/pulls/5/reviews/50": review_by(REVIEWER, "Design-change entry 1 class: `same`."),
    "repos/o/app/pulls/6/reviews/60": review_by(AGENT, "Design-change entry 1 class: `same`."),
    "repos/o/app/pulls/7/reviews/70": review_by(REVIEWER, "Design-change entry 1 class: `stronger`."),
    "repos/other/app/pulls/5/reviews/50": review_by(REVIEWER, "Design-change entry 1 class: `same`."),
    # on the right pull request, "same" only in prose
    "repos/o/app/pulls/5/reviews/52": review_by(REVIEWER, "A9 and A10 have the same text on main and on the branch."),
    # the numbered form, for this entry and for another
    "repos/o/app/pulls/5/reviews/54": review_by(REVIEWER, "Design-change entry 1: same — nothing protected changes."),
    "repos/o/app/pulls/5/reviews/53": review_by(REVIEWER, "Design-change entry 2: same — nothing protected changes."),
    "repos/o/app/pulls/5/reviews/55": review_by(REVIEWER, "Design-change entry 2: same — x.\n\nClass: `same`, as before."),
    # a review by the reviewer on another pull request, stating the class
    "repos/o/app/pulls/8/reviews/80": review_by(REVIEWER, "Design-change entry 1 class: `same`."),
    "repos/o/app/pulls/5/commits?per_page=100": [{"sha": "0000000aaaa"}, {"sha": "abc1234def5678"}],
    "repos/o/app/pulls/6/commits?per_page=100": [{"sha": "abc1234def5678"}],
    "repos/o/app/pulls/7/commits?per_page=100": [{"sha": "abc1234def5678"}],
    "repos/o/app/pulls/8/commits?per_page=100": [{"sha": "fff9999eee"}],
    # an older review on pull request 9 that gives `stronger` without numbering its classes, for the case below
    "repos/o/app/pulls/9/reviews/9000000001": review_by(REVIEWER, "- Design-change entry 7 (A stricter limit) class: `stronger`"),
    "repos/o/app/pulls/9/commits?per_page=100": [{"sha": "d0d0d0daaaa"}, {"sha": "e1e1e1ebbbb"}],
}


def classed(tmp_path, class_line, heading="## 1. A change (commit `abc1234`)", **env):
    classed.n = getattr(classed, "n", 0) + 1
    repo = scratch_repo(tmp_path / f"class-{classed.n}")
    head = commit(repo, {
        "docs/design-changes.md": f"# Design changes\n\n{heading}\n\n- **Sections changed:** A1\n{class_line}\n"
                                  "- **Second reviewer's class:** unavailable.\n",
        "fixture.json": json.dumps(CLASS_FIXTURE)}, "log")
    settings = {"REQUIRE_CLASSES": "on", "GITHUB_REPOSITORY": "o/app", "REVIEWER_LOGINS": REVIEWER, "AGENT_LOGINS": AGENT,
                "GH_API_FIXTURE": str(repo / "fixture.json"), **env}
    r = design_check(repo, head, **settings)
    return r.returncode, r.stderr


def test_classes_pass_a_class_citing_a_review_by_the_reviewer_whose_body_gives_it_also_across_a_wrapped_line(tmp_path):
    assert classed(tmp_path, "- **Reviewer's class:** `same` (reviewer, PR #5 review 50: nothing protected changes).")[0] == 0
    assert classed(tmp_path, "- **Reviewer's class:** `same` (reviewer,\n  PR #5 review 50: nothing protected changes).")[0] == 0


def test_classes_fail_a_pending_class_or_a_class_line_that_is_missing(tmp_path):
    assert classed(tmp_path, "- **Reviewer's class:** pending (the reviewer classes it on this PR)")[0] == 1
    assert classed(tmp_path, "- **Note:** none")[0] == 1


def test_classes_fail_a_class_that_cites_no_review(tmp_path):
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (written by the author)")
    assert status == 1 and "the class cites no review" in err


def test_classes_fail_a_class_whose_review_is_on_a_pull_request_that_does_not_hold_the_entrys_commit(tmp_path):
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #8 review 80)")
    assert status == 1 and "PR #8 is not the pull request of this change" in err


def test_classes_fail_a_heading_that_names_a_commit_outside_the_cited_pull_request_beside_one_of_its_commits(tmp_path):
    # a new commit (1234567) beside a commit of the reviewed pull request (abc1234): the old review is borrowed
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 50)", "## 1. A new change (commits `1234567`, `abc1234`)")
    assert status == 1 and "1234567 named in the heading is not one of its commits" in err
    # a new commit named beside d0d0d0d of pull request 9, citing that pull request's older review: refused
    status, err = classed(tmp_path, "- **Reviewer's class:** `stronger` (written by the author; PR #9 review 9000000001)",
                          "## 1. A new weakening (commits `1234567`, `d0d0d0d`)")
    assert status == 1 and "1234567 named in the heading is not one of its commits" in err
    assert classed(tmp_path, "- **Reviewer's class:** `stronger` (PR #9 review 9000000001)", "## 1. Limits (commits `d0d0d0d`, `e1e1e1e`)")[0] == 0
    # every commit named is in the pull request: passes
    assert classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 50)", "## 1. A change (commits `0000000`, `abc1234`)")[0] == 0


def test_classes_fail_a_class_whose_entry_heading_names_no_commit(tmp_path):
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 50)", "## 1. A change with no commit")
    assert status == 1 and "the heading names no commit" in err


def test_classes_fail_a_class_the_cited_review_gives_only_in_prose_not_as_a_class_statement(tmp_path):
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 52)")
    assert status == 1 and "does not state the class `same` for entry 1" in err


def test_classes_pass_a_class_stated_in_the_numbered_form_for_this_entry_and_fail_one_numbered_for_another(tmp_path):
    assert classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 54)")[0] == 0
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 53)")
    assert status == 1 and "does not state the class `same` for entry 1" in err
    # a review that numbers its classes is read by its numbers only
    assert classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 55)")[0] == 1


def test_classes_fail_a_review_by_a_login_outside_reviewer_logins_even_one_in_agent_logins(tmp_path):
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #6 review 60)")
    assert status == 1 and f"is by {AGENT}" in err


def test_classes_fail_a_class_the_cited_review_does_not_give(tmp_path):
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #7 review 70)")
    assert status == 1 and "does not state the class `same` for entry 1" in err


def test_classes_fail_a_class_whose_review_cannot_be_read_in_this_repository(tmp_path):
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 51)")
    assert status == 1 and "PR #5 review 51 could not be read in o/app" in err
    status, err = classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 50)", GITHUB_REPOSITORY="o/elsewhere")
    assert status == 1 and "could not be read in o/elsewhere" in err


def test_classes_fail_every_class_when_reviewer_logins_is_empty_or_github_repository_is_not_set(tmp_path):
    assert classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 50)", REVIEWER_LOGINS="")[0] == 1
    assert classed(tmp_path, "- **Reviewer's class:** `same` (PR #5 review 50)", GITHUB_REPOSITORY="")[0] == 1


def test_classes_are_not_looked_up_when_classes_are_not_required(tmp_path):
    assert classed(tmp_path, "- **Reviewer's class:** pending", REQUIRE_CLASSES="")[0] == 0


# --- check-exception-approvals.py -----------------------------------------------------------------------------------
# An exception or a pending allowance counts only with the reviewer's APPROVED review of the entry, given in this
# repository and not in another. GitHub's answers come from a fixture file; each case breaks one rule.

EXC = "specs/F-09.01-x.spec.ts :: [S-09.01.01] A story › differs @new-only"
PEND = "pending/F-09.01-x.spec.ts :: [S-09.01.01] A story › waits"
URL_HERE = "https://github.com/o/app/pull/5#pullrequestreview-50"
URL_ELSEWHERE = "https://github.com/someone/fork/pull/5#pullrequestreview-50"
EXC_FILE = "e2e/parity-exceptions.yaml"
PEND_FILE = "e2e/pending-allowed.yaml"


def exc_yaml(approval, reason="the new behaviour"):
    return f'exceptions:\n  - test: "{EXC}"\n    kind: approved-change\n    difference: D-01\n    reason: {reason}\n    approval: {approval}\n'


def pend_yaml(approval, reason="waits for the owner"):
    return f'pending:\n  - test: "{PEND}"\n    reason: {reason}\n    approval: {approval}\n'


def answers(repo, pr, rid, file, content, login=REVIEWER, state="APPROVED", before=None):
    """GitHub's answers for review `rid` on pull request `pr` of `repo`, which adds `file` as `content`; `before` is
    the file at the pull request's base (None: the file is not there)."""
    import base64
    b64 = lambda text: {"content": base64.b64encode(text.encode()).decode()}
    return {
        f"repos/{repo}/pulls/{pr}/reviews/{rid}": {"user": {"login": login}, "state": state, "commit_id": "c0ffee"},
        f"repos/{repo}/pulls/{pr}/files?per_page=100": [{"filename": file}],
        f"repos/{repo}/pulls/{pr}": {"base": {"sha": "ba5e"}},
        f"repos/{repo}/contents/{file}?ref=c0ffee": b64(content),
        **({} if before is None else {f"repos/{repo}/contents/{file}?ref=ba5e": b64(before)}),
    }


def approvals(tmp_path, files: dict, fixture: dict, args=None, **env):
    approvals.n = getattr(approvals, "n", 0) + 1
    repo = tmp_path / f"approvals-{approvals.n}"
    for f, text in files.items():
        (repo / f).parent.mkdir(parents=True, exist_ok=True)
        (repo / f).write_text(text)
    repo.mkdir(parents=True, exist_ok=True)
    (repo / "fixture.json").write_text(json.dumps(fixture))
    settings = {"GITHUB_REPOSITORY": "o/app", "REVIEWER_LOGINS": REVIEWER, "AGENT_LOGINS": AGENT,
                "GH_API_FIXTURE": str(repo / "fixture.json"), **env}
    r = subprocess.run([sys.executable, str(CI / "check-exception-approvals.py"), *(args or files)], cwd=repo,
                       capture_output=True, text=True, env=gate_env(**settings))
    return r.returncode, r.stdout + r.stderr


def test_approvals_accept_an_exception_approved_by_the_reviewer_on_a_pull_request_of_this_repository_that_adds_it(tmp_path):
    status, out = approvals(tmp_path, {EXC_FILE: exc_yaml(URL_HERE)}, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE)))
    assert status == 0, out
    assert f"{EXC_FILE}: 1 of 1 exceptions entries approved by the reviewer" in out


def test_approvals_refuse_a_url_naming_another_repository_even_where_that_repository_holds_a_matching_approval(tmp_path):
    status, out = approvals(tmp_path, {EXC_FILE: exc_yaml(URL_ELSEWHERE)}, answers("someone/fork", 5, 50, EXC_FILE, exc_yaml(URL_ELSEWHERE)))
    assert status == 1 and "not in this repository (o/app)" in out
    status, out = approvals(tmp_path, {PEND_FILE: pend_yaml(URL_ELSEWHERE)}, answers("someone/fork", 5, 50, PEND_FILE, pend_yaml(URL_ELSEWHERE)))
    assert status == 1 and "not in this repository (o/app)" in out


def test_approvals_refuse_to_run_without_github_repository(tmp_path):
    status, out = approvals(tmp_path, {EXC_FILE: exc_yaml(URL_HERE)}, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE)), GITHUB_REPOSITORY="")
    assert status == 1 and "GITHUB_REPOSITORY is not set" in out


def test_approvals_refuse_an_exception_whose_review_is_by_a_login_outside_reviewer_logins_or_not_approved(tmp_path):
    files = {EXC_FILE: exc_yaml(URL_HERE)}
    assert approvals(tmp_path, files, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE), login=AGENT))[0] == 1
    assert approvals(tmp_path, files, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE), state="COMMENTED"))[0] == 1
    # no reviewer named at all: nothing can be accepted
    status, out = approvals(tmp_path, files, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE)), REVIEWER_LOGINS="")
    assert status == 1 and "REVIEWER_LOGINS is empty" in out


def test_approvals_refuse_an_exception_changed_after_the_reviewed_commit(tmp_path):
    status, out = approvals(tmp_path, {EXC_FILE: exc_yaml(URL_HERE, "another reason")}, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE)))
    assert status == 1 and "the reviewed commit has no entry" in out


def test_approvals_compare_entries_as_yaml_reads_them_whatever_the_quoting_or_layout(tmp_path):
    title = 'specs/F-09.01-x.spec.ts :: [S-09.01.01] A story › shows "Sold out" @new-only'
    quoted = ('exceptions:\n  - test: "specs/F-09.01-x.spec.ts :: [S-09.01.01] A story › shows \\"Sold out\\" @new-only"\n'
              f'    kind: approved-change\n    difference: "D-01"\n    reason: the new behaviour\n    approval: {URL_HERE}\n')
    block = (f"exceptions:\n  - test: |-\n      {title}\n    kind: approved-change\n    difference: D-01\n"
             f"    reason: >-\n      the new\n      behaviour\n    approval: {URL_HERE}\n")
    for now, reviewed in ((quoted, quoted), (block, quoted), (quoted, block)):
        status, out = approvals(tmp_path, {EXC_FILE: now}, answers("o/app", 5, 50, EXC_FILE, reviewed))
        assert status == 0, out


def test_approvals_accept_a_corrected_entry_on_the_review_of_the_pull_request_that_corrects_it_and_on_no_other(tmp_path):
    first, corrected = exc_yaml(URL_HERE), exc_yaml(URL_HERE, "the corrected reason")
    # the correcting pull request: the base holds the entry as first approved, the reviewed commit the corrected one
    status, out = approvals(tmp_path, {EXC_FILE: corrected}, answers("o/app", 5, 50, EXC_FILE, corrected, before=first))
    assert status == 0, out
    # a pull request that changes the file but leaves this entry as its base had it approves nothing about it
    status, out = approvals(tmp_path, {EXC_FILE: corrected}, answers("o/app", 5, 50, EXC_FILE, corrected, before=corrected))
    assert status == 1 and "does not add or change this entry: its base already holds it" in out
    # the correction still needs its own review: the first one saw another reason
    status, out = approvals(tmp_path, {EXC_FILE: corrected}, answers("o/app", 5, 50, EXC_FILE, first))
    assert status == 1 and "the reviewed commit has no entry" in out


def test_approvals_refuse_an_entry_when_the_pull_request_or_its_base_cannot_be_read(tmp_path):
    files = {EXC_FILE: exc_yaml(URL_HERE)}
    state = answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE))
    no_pull = {k: v for k, v in state.items() if k != "repos/o/app/pulls/5"}
    status, out = approvals(tmp_path, files, no_pull)
    assert status == 1 and "the base of pull request #5 could not be read" in out
    no_change = {**state, "repos/o/app/pulls/5/files?per_page=100": [{"filename": "src/x.ts"}]}
    status, out = approvals(tmp_path, files, no_change)
    assert status == 1 and f"pull request #5 does not change {EXC_FILE}" in out
    import base64
    unreadable = {**state, "repos/o/app/contents/e2e/parity-exceptions.yaml?ref=ba5e": {"content": base64.b64encode(b"exceptions: [\n").decode()}}
    status, out = approvals(tmp_path, files, unreadable)
    assert status == 1 and "could not be read at the base of pull request #5" in out


def test_approvals_accept_a_pending_allowance_approved_by_the_reviewer_on_a_pull_request_of_this_repository_that_adds_it(tmp_path):
    status, out = approvals(tmp_path, {PEND_FILE: pend_yaml(URL_HERE)}, answers("o/app", 5, 50, PEND_FILE, pend_yaml(URL_HERE)))
    assert status == 0, out


def test_approvals_refuse_a_pending_allowance_that_is_not_the_reviewers_approval_of_it(tmp_path):
    files = {PEND_FILE: pend_yaml(URL_HERE)}
    # by the author
    assert approvals(tmp_path, files, answers("o/app", 5, 50, PEND_FILE, pend_yaml(URL_HERE), login=AGENT))[0] == 1
    # no review URL
    assert approvals(tmp_path, {PEND_FILE: pend_yaml("pending")}, {})[0] == 1
    # the reviewed commit does not carry it
    assert approvals(tmp_path, files, answers("o/app", 5, 50, PEND_FILE, "pending: []\n"))[0] == 1
    # the reviewed pull request does not add it: its base already holds it
    assert approvals(tmp_path, files, answers("o/app", 5, 50, PEND_FILE, pend_yaml(URL_HERE), before=pend_yaml("pending")))[0] == 1
    # its reason changed after the review
    assert approvals(tmp_path, {PEND_FILE: pend_yaml(URL_HERE, "another reason")}, answers("o/app", 5, 50, PEND_FILE, pend_yaml(URL_HERE)))[0] == 1


def test_approvals_treat_a_missing_allow_list_as_nothing_to_check_beside_an_exceptions_file_that_is_still_checked(tmp_path):
    files = {EXC_FILE: exc_yaml(URL_HERE)}
    status, out = approvals(tmp_path, files, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE)), args=[EXC_FILE, PEND_FILE])
    assert status == 0 and f"{PEND_FILE}: absent; no entries to check" in out
    # the exceptions file is still checked: with no answers from GitHub its entry is refused
    assert approvals(tmp_path, files, {}, args=[EXC_FILE, PEND_FILE])[0] == 1


def test_approvals_refuse_a_file_that_holds_both_lists(tmp_path):
    both = exc_yaml(URL_HERE) + "pending: []\n"
    assert approvals(tmp_path, {EXC_FILE: both}, answers("o/app", 5, 50, EXC_FILE, both))[0] == 1


def test_approvals_ask_github_for_a_file_by_its_path_from_the_root_whatever_the_leading_dot(tmp_path):
    # the workflow passes "$E2E_DIR/e2e/…", which is "./e2e/…" for a suite at the repository root
    files = {EXC_FILE: exc_yaml(URL_HERE)}
    status, out = approvals(tmp_path, files, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE)), args=[f"./{EXC_FILE}", f"./{PEND_FILE}"])
    assert status == 0, out
    nested = f"web/{EXC_FILE}"
    assert approvals(tmp_path, {nested: exc_yaml(URL_HERE)}, answers("o/app", 5, 50, nested, exc_yaml(URL_HERE)), args=[nested])[0] == 0
    # the same entry approved for a file at another path is not an approval of this one
    assert approvals(tmp_path, {nested: exc_yaml(URL_HERE)}, answers("o/app", 5, 50, EXC_FILE, exc_yaml(URL_HERE)), args=[nested])[0] == 1


# --- merge-check.mjs ------------------------------------------------------------------------------------------------
# Rule 1 (the required checks on the head), rule 2 (the legacy job), rules 5 and 6 (which files call for the reviewer's
# approval, and what a gate change may carry), then the command line against a stand-in `gh`.

SOURCE_CHECKS = "backend,frontend,lint,checks,e2e,parity"   # a pipeline with a lint job that compares on every pull request


def mc(code: str, **env):
    """Run a snippet that imports merge-check.mjs under the given settings and prints one JSON value."""
    names = "REQUIRED_CHECKS, besideGates, changesSuite, checkRunProblems, currentCheckRuns, gateStatus, isGate, needsReviewerApproval, requiredChecks"
    r = subprocess.run(["node", "--input-type=module", "-e", f"import {{ {names} }} from {json.dumps((CI / 'merge-check.mjs').as_uri())};\n{code}"],
                       capture_output=True, text=True, env=gate_env(**env))
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


def test_merge_check_asks_for_the_reviewers_approval_on_everything_but_documents():
    assert mc("""console.log(JSON.stringify([
      needsReviewerApproval(['e2e/pending-allowed.yaml', 'e2e/specs/F-03.01-orders.spec.ts']),
      needsReviewerApproval(['e2e/parity-exceptions.yaml']),
      needsReviewerApproval(['ci/design-change-check.mjs']),
      needsReviewerApproval(['app/routes/home.tsx', 'e2e/specs/F-03.01-orders.spec.ts']),
      needsReviewerApproval(['test/unit/orders.test.ts']), needsReviewerApproval(['vitest.config.ts']),
      needsReviewerApproval(['package.json']), needsReviewerApproval(['README.md']),
      needsReviewerApproval(['docs/system-design.md', 'src/orders.ts']),
      needsReviewerApproval(['docs/system-design.md', 'docs/decisions/DR-01.md', 'AGENTS.md', 'CLAUDE.md', 'FINAL-REPORT.md']),
      needsReviewerApproval(['documents/x.md']), needsReviewerApproval(['web/AGENTS.md']),
      needsReviewerApproval([])]));""") == [True, True, True, True, True, True, True, True, True, False, True, True, False]


def test_merge_check_documents_are_the_setting_by_hand_and_a_reviewed_list_among_them_still_needs_the_review():
    code = """console.log(JSON.stringify([needsReviewerApproval(['notes/x.md']), needsReviewerApproval(['docs/x.md']),
      needsReviewerApproval(['notes/exceptions.yaml']), needsReviewerApproval(['src/x.ts'])]));"""
    assert mc(code, UNREVIEWED_PATHS="notes/", REVIEWED_LISTS="notes/exceptions.yaml") == [False, True, True, True]
    assert mc(code) == [True, False, True, True]
    assert mc(code, MERGE_GATE="1", UNREVIEWED_PATHS="notes/, src/") == [True, False, True, True]     # on GitHub the setting is not read


def test_merge_check_lets_a_gate_change_carry_its_tests_wiring_and_the_contract_directory_and_nothing_else():
    assert mc("""console.log(JSON.stringify([
      besideGates(['ci/select-pr-specs.mjs', 'test/unit/x.test.ts', '.agent/contract.yaml', 'package.json']),
      besideGates(['.agentic/VERSION', 'e2e/pending-allowed.yaml', 'e2e/parity-exceptions.yaml', 'e2e/specs/F-03.01-orders.spec.ts', 'docs/x.md'])]));""") == \
        [[], ["e2e/pending-allowed.yaml", "e2e/parity-exceptions.yaml", "e2e/specs/F-03.01-orders.spec.ts", "docs/x.md"]]   # not the pending allow-list


def test_merge_check_gates_are_the_workflows_the_pipeline_scripts_the_vendored_tools_and_the_spec_lint_exactly():
    files = [".github/workflows/ci.yml", "ci/merge-check.mjs", ".agentic/skills/parity-e2e/scripts/parity.py", "e2e/lint/spec-lint.mjs",
             ".github/actions/legacy-up/action.yml", "docs/ci/x.md", "src/ci/x.ts", "e2e/linting.md", "package.json", "web/package.json",
             "tests/x.py", "packages/api/test/x.test.ts"]
    code = f"const f = {json.dumps(files)}; console.log(JSON.stringify([f.filter(isGate), besideGates(f)]));"
    assert mc(code) == [files[:4], [".github/actions/legacy-up/action.yml", "docs/ci/x.md", "src/ci/x.ts", "e2e/linting.md",
                                    "web/package.json", "tests/x.py", "packages/api/test/x.test.ts"]]


def test_merge_check_paths_follow_the_settings():
    code = """console.log(JSON.stringify([
      needsReviewerApproval(['web/e2e/pending-allowed.yaml']), needsReviewerApproval(['e2e/pending-allowed.yaml']),
      isGate('web/e2e/lint/rules.mjs'), isGate('e2e/lint/rules.mjs'), changesSuite(['web/e2e/specs/a.spec.ts']),
      changesSuite(['web/playwright.config.ts']), changesSuite(['e2e/specs/a.spec.ts'])]));"""
    assert mc(code, E2E_DIR="web") == [True, True, True, False, True, True, False]      # either list is reviewed: neither is a document
    assert mc(code, E2E_DIR="./web/") == mc(code, E2E_DIR="web")
    assert mc(code) == [True, True, False, True, False, False, True]
    code = """console.log(JSON.stringify([isGate('pipeline/x.sh'), isGate('ci/x.sh'), isGate('Makefile'), isGate('Makefile.inc'),
      needsReviewerApproval(['docs/lists/exceptions.yaml']), needsReviewerApproval(['docs/e2e/parity-exceptions.yaml']),
      besideGates(['pipeline/x.sh', 'spec/x_spec.rb', 'test/x.test.ts'])]));"""
    assert mc(code, GATE_PATHS="pipeline/, Makefile", REVIEWED_LISTS="docs/lists/exceptions.yaml", GATE_COMPANIONS="spec/") == \
        [True, False, True, False, True, False, ["test/x.test.ts"]]


def test_merge_check_requires_the_checks_the_templates_run_on_every_pull_request_or_the_ones_the_setting_names():
    assert mc("console.log(JSON.stringify(REQUIRED_CHECKS));") == ["backend", "frontend", "checks", "e2e", "evidence-gate"]
    assert mc("console.log(JSON.stringify(REQUIRED_CHECKS));", REQUIRED_CHECKS=SOURCE_CHECKS) == \
        ["backend", "frontend", "lint", "checks", "e2e", "parity"]                      # exactly these: no evidence gate
    assert mc("console.log(JSON.stringify(REQUIRED_CHECKS));", REQUIRED_CHECKS=" ") == ["backend", "frontend", "checks", "e2e", "evidence-gate"]


PASS_JS = "const HEAD = 'abcdef1234567890'; const pass = (name, id = 1) => ({ name, id, status: 'completed', conclusion: 'success' });\n"


def test_merge_check_lets_every_required_check_passing_through_and_refuses_each_one_that_has_no_run_on_the_head():
    code = PASS_JS + """
      const all = checkRunProblems(REQUIRED_CHECKS.map((n) => pass(n)), HEAD).why;
      const each = REQUIRED_CHECKS.map((missing) => checkRunProblems(REQUIRED_CHECKS.filter((n) => n !== missing).map((n) => pass(n)), HEAD).why);
      console.log(JSON.stringify({ all, each, required: REQUIRED_CHECKS }));"""
    for env in ({}, {"REQUIRED_CHECKS": SOURCE_CHECKS}):
        got = mc(code, **env)
        assert got["all"] == []
        assert got["each"] == [[f"{name}: no run on the head commit abcdef1 (required)"] for name in got["required"]]
        assert len(got["required"]) >= 5


def test_merge_check_reads_the_latest_run_of_a_name_a_later_failure_refuses_a_later_pass_clears():
    code = PASS_JS + """
      const failed = { name: 'parity', id: 2, status: 'completed', conclusion: 'failure' };
      const base = REQUIRED_CHECKS.filter((n) => n !== 'parity').map((n) => pass(n));
      console.log(JSON.stringify([checkRunProblems([...base, pass('parity', 1), failed], HEAD).why,
        checkRunProblems([...base, failed, pass('parity', 3)], HEAD).why]));"""
    later_failure, later_pass = mc(code, REQUIRED_CHECKS=SOURCE_CHECKS)
    assert "parity: failure (required)" in later_failure and later_pass == []
    # a check that is not required still refuses while its latest run failed, and a skipped required check is no pass
    later_failure, later_pass = mc(code)
    assert later_failure == ["parity: failure"] and later_pass == []
    skipped = mc(PASS_JS + """console.log(JSON.stringify(checkRunProblems(
      REQUIRED_CHECKS.map((n) => (n === 'e2e' ? { ...pass(n), conclusion: 'skipped' } : pass(n))), HEAD).why));""")
    assert skipped == ["e2e: skipped (required)"]


REPLACED_JS = """const HEAD = 'abcdef1234567890';
const run = (name, id, suite, conclusion) => ({ name, id, status: 'completed', conclusion, check_suite: { id: suite } });
const OLD = { id: 10, workflow_id: 7, check_suite_id: 100 };
const NEW = { id: 11, workflow_id: 7, check_suite_id: 200 };
// The older run was cancelled before its legacy matrix expanded, so its job is named "parity-legacy" and the newer
// run's "parity-legacy (1)": the latest-by-name rule alone never replaces it.
const cancelled = [...REQUIRED_CHECKS.map((n, i) => run(n, i + 1, 100, 'cancelled')), run('parity-legacy', 50, 100, 'cancelled')];
const passed = [...REQUIRED_CHECKS.map((n, i) => run(n, i + 60, 200, 'success')), run('parity-legacy (1)', 90, 200, 'success')];
"""


def test_merge_check_drops_the_check_runs_of_a_workflow_run_replaced_on_the_same_head_and_keeps_the_newest_runs():
    for env in ({}, {"REQUIRED_CHECKS": SOURCE_CHECKS}):
        names, why = mc(REPLACED_JS + """const kept = currentCheckRuns([...cancelled, ...passed], [OLD, NEW]);
          console.log(JSON.stringify([kept.map((r) => r.name), checkRunProblems(kept, HEAD).why]));""", **env)
        assert "parity-legacy" not in names and "parity-legacy (1)" in names and why == []


def test_merge_check_still_refuses_when_the_newest_run_is_the_cancelled_one():
    why = mc(REPLACED_JS + """const kept = currentCheckRuns([...passed, ...cancelled], [{ ...OLD, check_suite_id: 200 }, { ...NEW, check_suite_id: 100 }]);
      console.log(JSON.stringify(checkRunProblems(kept, HEAD).why));""")
    assert "parity-legacy: cancelled" in why


def test_merge_check_keeps_the_newest_run_of_each_workflow_and_check_runs_that_belong_to_no_workflow_run():
    names = mc(REPLACED_JS + """const other = { id: 5, workflow_id: 8, check_suite_id: 300 };
      const foreign = run('external', 99, 400, 'failure');
      const kept = currentCheckRuns([...cancelled, ...passed, run('docs', 95, 300, 'failure'), foreign], [OLD, NEW, other]);
      console.log(JSON.stringify(kept.map((r) => r.name)));""")
    assert "docs" in names and "external" in names


MERGE_GH = r'''#!/usr/bin/env python3
"""Stand-in for `gh` under merge-check.mjs: answers `api`, `variable get` and `repo view` from FAKE_GH_STATE."""
import json, os, sys
state = json.load(open(os.environ["FAKE_GH_STATE"]))
a = sys.argv[1:]
if a[0] == "api" and "-X" in a:                      # a write: logged, one line per call
    with open(os.environ["FAKE_GH_STATE"] + ".writes", "a") as f:
        f.write(json.dumps(a[1:]) + "\n")
    if state.get("refuse_writes"):
        sys.exit("gh: Resource not accessible by integration (HTTP 403)")
    print("{}")
elif a[0] == "api":
    path = [x for x in a[1:] if not x.startswith("--")][0]
    answer = state["search"] if path.startswith("search/issues") else state["api"].get(path)
    if answer is None:
        sys.exit("gh: Not Found (HTTP 404)")
    print(json.dumps([answer] if "--slurp" in a else answer))
elif a[:2] == ["variable", "get"]:
    if a[2] not in state.get("variables", {}):
        sys.exit("variable not found")
    print(state["variables"][a[2]])
elif a[:2] == ["repo", "view"]:
    if not state.get("repo"):
        sys.exit("no git remotes found")
    print(state["repo"])
else:
    sys.exit(f"unexpected gh call: {a}")
'''
HEAD_SHA, BASE_SHA = "a" * 40, "b" * 40


APPROVED_ON_HEAD = {"user": {"login": REVIEWER}, "state": "APPROVED", "commit_id": HEAD_SHA}


def merge_state(files, checks=None, legacy="skipped", labels=(), reviews=None, scheduled=(), broken=(), first_pipeline=False):
    """What GitHub holds for pull request 7 of o/r: its files, its head's check runs (one workflow run), and main.
    Unless `reviews` is given (`()` for none), the reviewer has approved the head."""
    reviews = [APPROVED_ON_HEAD] if reviews is None else reviews
    names = checks if checks is not None else ["backend", "frontend", "checks", "e2e", "evidence-gate"]
    runs = [{"name": n, "id": i + 1, "status": "completed", "conclusion": "success", "check_suite": {"id": 100}} for i, n in enumerate(names)]
    if legacy:
        name = "parity-legacy" if legacy == "skipped" else "parity-legacy (1)"     # a skipped matrix job reports under its bare name
        runs.append({"name": name, "id": 90, "status": "completed", "conclusion": legacy, "check_suite": {"id": 100}})
    api = {
        "repos/o/r": {"default_branch": "main"},
        "repos/o/r/pulls/7": {"head": {"sha": HEAD_SHA}, "base": {"sha": BASE_SHA, "ref": "main"}, "labels": [{"name": l} for l in labels],
                              "changed_files": len(files)},
        "repos/o/r/pulls/7/files?per_page=100": [f if isinstance(f, dict) else {"filename": f} for f in files],
        f"repos/o/r/commits/{HEAD_SHA}/check-runs?per_page=100": {"check_runs": runs},
        f"repos/o/r/actions/runs?head_sha={HEAD_SHA}&per_page=100": {"workflow_runs": [{"id": 10, "workflow_id": 7, "check_suite_id": 100}]},
        "repos/o/r/actions/workflows/ci.yml/runs?event=schedule&branch=main&status=completed&per_page=20": {"workflow_runs": list(scheduled)},
        "repos/o/r/pulls/7/reviews?per_page=100": list(reviews),
        "repos/o/r/pulls?state=open&per_page=100": [{"number": 7, "head": {"sha": HEAD_SHA}}],
    }
    if not first_pipeline:
        api[f"repos/o/r/contents/.github/workflows/ci.yml?ref={BASE_SHA}"] = {"name": "ci.yml"}
    return {"api": api, "search": {"items": list(broken)}, "variables": {"REVIEWER_LOGINS": REVIEWER}, "repo": "o/r"}


@pytest.fixture
def merge_check(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (bin_dir / "gh").write_text(MERGE_GH.replace("/usr/bin/env python3", sys.executable))
    (bin_dir / "gh").chmod(0o755)

    def run(state, *args, repository="o/r", **env):
        (tmp_path / "gh-state.json").write_text(json.dumps(state))
        (tmp_path / "gh-state.json.writes").write_text("")
        settings = {"PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}", "FAKE_GH_STATE": str(tmp_path / "gh-state.json"), **env}
        if repository:
            settings["GITHUB_REPOSITORY"] = repository
        r = subprocess.run(["node", str(CI / "merge-check.mjs"), *(args or ("7",))], cwd=tmp_path, capture_output=True, text=True,
                           env=gate_env(**settings))
        return r.returncode, r.stdout + r.stderr
    return run


def test_merge_check_command_lets_a_green_pull_request_merge_and_says_why_another_may_not(merge_check):
    status, out = merge_check(merge_state(["src/orders.ts"]))
    assert status == 0 and f"#7 may merge (head {HEAD_SHA[:7]}): every rule holds" in out, out
    status, out = merge_check(merge_state(["src/orders.ts"], checks=["backend", "frontend", "checks", "e2e"]))
    assert status == 1 and "#7 may NOT merge" in out and f"evidence-gate: no run on the head commit {HEAD_SHA[:7]} (required)" in out
    assert merge_check(merge_state(["src/orders.ts"]), "seven")[0] == 2
    # main is red, and the last scheduled run failed on something other than infrastructure
    status, out = merge_check(merge_state(["src/orders.ts"], broken=[{"number": 12}]))
    assert status == 1 and "main is red (#12); only a pull request labelled fixes-main may merge" in out
    assert merge_check(merge_state(["src/orders.ts"], broken=[{"number": 12}], labels=["fixes-main"]))[0] == 0
    red = {"id": 55, "conclusion": "failure", "html_url": "https://github.example/o/r/actions/runs/55"}
    state = merge_state(["src/orders.ts"], scheduled=[red])
    state["api"]["repos/o/r/actions/runs/55/jobs?per_page=100"] = {"jobs": [{"steps": [{"name": "run the suite", "conclusion": "failure"}]}]}
    status, out = merge_check(state)
    assert status == 1 and "the last scheduled run on main is failure" in out
    state["api"]["repos/o/r/actions/runs/55/jobs?per_page=100"] = {"jobs": [{"steps": [{"name": "infra: legacy up", "conclusion": "failure"}]}]}
    assert merge_check(state)[0] == 0                                     # infrastructure only: the run before it decides


def test_merge_check_command_asks_for_the_legacy_job_when_the_suite_changes_or_on_every_pull_request_when_set(merge_check):
    code, suite = ["src/orders.ts"], ["src/orders.ts", "e2e/specs/F-03.01-orders.spec.ts"]
    assert merge_check(merge_state(code))[0] == 0                         # the legacy job was skipped: nothing in the suite changed
    status, out = merge_check(merge_state(suite))
    assert status == 1 and f"the pull request changes the suite and the legacy job has not passed on {HEAD_SHA[:7]}: parity-legacy skipped" in out
    status, out = merge_check(merge_state(suite, legacy=None))
    assert status == 1 and "the legacy job has not passed" in out and "(no run)" in out
    assert merge_check(merge_state(suite, legacy="failure"))[0] == 1
    assert merge_check(merge_state(suite, legacy="success"))[0] == 0
    # a pipeline that runs the whole legacy suite on every pull request
    status, out = merge_check(merge_state(code), LEGACY_EVERY_PR="on")
    assert status == 1 and f"the legacy job has not passed on {HEAD_SHA[:7]}: parity-legacy skipped" in out and "changes the suite" not in out
    assert merge_check(merge_state(code, legacy="success"), LEGACY_EVERY_PR="on")[0] == 0


def test_merge_check_command_holds_every_change_but_documents_to_the_reviewers_approval_on_the_head(merge_check):
    approved = APPROVED_ON_HEAD
    refusal = f"the pull request changes more than documents and has no APPROVED review on {HEAD_SHA[:7]} by {REVIEWER}"
    # source, a test alone, the tests' configuration alone, the wiring alone: none merges on green checks only
    for files in (["src/orders.ts"], ["test/unit/orders.test.ts"], ["vitest.config.ts"], ["package.json"], ["docs/x.md", "src/orders.ts"]):
        status, out = merge_check(merge_state(files, reviews=()))
        assert status == 1 and refusal in out, files
        assert merge_check(merge_state(files, reviews=[approved]))[0] == 0, files
    # only a review that approves, by the reviewer, on the head commit: a new commit needs a new one
    for review in ({**approved, "commit_id": "c" * 40}, {**approved, "state": "COMMENTED"}, {**approved, "user": {"login": AGENT}}):
        status, out = merge_check(merge_state(["src/orders.ts"], reviews=[review]))
        assert status == 1 and refusal in out, review
    # documents alone need no review
    status, out = merge_check(merge_state(["docs/system-design.md", "docs/decisions/DR-01.md", "AGENTS.md", "CLAUDE.md", "FINAL-REPORT.md"], reviews=()))
    assert status == 0 and "every rule holds" in out, out


def test_merge_check_asks_a_document_pull_request_for_the_checks_job_only(merge_check):
    docs = ["docs/system-design.md", "AGENTS.md"]
    status, out = merge_check(merge_state(docs, checks=["checks"], reviews=()))
    assert status == 0 and "every rule holds" in out, out
    status, out = merge_check(merge_state(docs, checks=[], reviews=()))
    assert status == 1 and f"checks: no run on the head commit {HEAD_SHA[:7]} (required)" in out
    assert "backend" not in out and "e2e:" not in out
    assert mc("console.log(JSON.stringify([requiredChecks(['docs/a.md']), requiredChecks(['docs/a.md', 'src/x.ts'])]));") == \
        [["checks"], ["backend", "frontend", "checks", "e2e", "evidence-gate"]]
    # a pipeline that runs the whole legacy suite on every pull request runs it on code: documents need none
    assert merge_check(merge_state(docs, checks=["checks"], reviews=()), LEGACY_EVERY_PR="on")[0] == 0


def test_merge_check_refuses_a_code_pull_request_whose_code_jobs_were_skipped(merge_check):
    state = merge_state(["src/orders.ts"], checks=["checks", "backend", "frontend", "e2e", "evidence-gate"])
    for run_ in state["api"][f"repos/o/r/commits/{HEAD_SHA}/check-runs?per_page=100"]["check_runs"]:
        if run_["name"] != "checks":
            run_["conclusion"] = "skipped"                  # a plan that called a code pull request documents only
    status, out = merge_check(state)
    assert status == 1 and all(f"{n}: skipped (required)" in out for n in ("backend", "frontend", "e2e", "evidence-gate")), out


def test_a_file_renamed_into_docs_is_code_for_the_merge_check(merge_check):
    renamed = {"filename": "docs/orders.ts", "previous_filename": "src/orders.ts", "status": "renamed"}
    status, out = merge_check(merge_state([renamed], checks=["checks"], reviews=()))
    assert status == 1 and "backend: no run on the head commit" in out and "has no APPROVED review" in out, out
    assert merge_check(merge_state([{"filename": "docs/b.md", "previous_filename": "docs/a.md"}], checks=["checks"], reviews=()))[0] == 0


def test_merge_check_refuses_an_approval_followed_by_changes_requested_on_the_head(merge_check):
    approved = APPROVED_ON_HEAD
    changes = {**approved, "state": "CHANGES_REQUESTED"}
    refusal = f"the pull request changes more than documents and has no APPROVED review on {HEAD_SHA[:7]} by {REVIEWER}"
    for reviews, latest in (([approved, changes], "CHANGES_REQUESTED"), ([approved, {**approved, "state": "DISMISSED"}], "DISMISSED"),
                            ([approved, changes, {**approved, "state": "COMMENTED"}], "CHANGES_REQUESTED")):
        status, out = merge_check(merge_state(["src/orders.ts"], reviews=reviews))
        assert status == 1 and refusal in out and f"(the reviewer's latest review on it is {latest})" in out, (reviews, out)
    # the latest review that is not a plain comment decides; a comment after an approval leaves it standing
    for reviews in ([changes, approved], [approved, {**approved, "state": "COMMENTED"}],
                    [approved, {**changes, "commit_id": "c" * 40}],                      # changes asked on an older commit
                    [approved, {**changes, "user": {"login": AGENT}}]):                  # by someone who is not the reviewer
        status, out = merge_check(merge_state(["src/orders.ts"], reviews=reviews))
        assert status == 0, (reviews, out)


def test_merge_check_command_holds_a_gate_change_to_the_reviewers_approval_on_the_head_and_to_nothing_else(merge_check):
    approved = APPROVED_ON_HEAD
    status, out = merge_check(merge_state(["ci/merge-check.mjs", "src/orders.ts"], reviews=()))
    assert status == 1 and f"has no APPROVED review on {HEAD_SHA[:7]} by {REVIEWER}" in out
    assert "the pull request changes a gate and also changes src/orders.ts; a gate change changes nothing else" in out
    assert merge_check(merge_state(["ci/merge-check.mjs"], reviews=[approved]))[0] == 0
    for review in ({**approved, "commit_id": "c" * 40}, {**approved, "state": "COMMENTED"}, {**approved, "user": {"login": AGENT}}):
        assert merge_check(merge_state(["ci/merge-check.mjs"], reviews=[review]))[0] == 1, review
    # an exception travels with its spec: the reviewer's approval, and the legacy job for the suite it changes
    travels = ["e2e/parity-exceptions.yaml", "e2e/specs/F-03.01-orders.spec.ts", "src/orders.ts"]
    assert merge_check(merge_state(travels, legacy="success", reviews=()))[0] == 1
    assert merge_check(merge_state(travels, legacy="success", reviews=[approved]))[0] == 0
    # the first pipeline is exempt from "nothing else", not from the review
    assert merge_check(merge_state(["ci/merge-check.mjs", ".github/workflows/ci.yml", "src/orders.ts"], reviews=(), first_pipeline=True))[0] == 1
    # the first pipeline lands with the scaffold it tests: the base has no workflow
    first = merge_state(["ci/merge-check.mjs", ".github/workflows/ci.yml", "src/orders.ts"], reviews=[approved], first_pipeline=True)
    assert merge_check(first)[0] == 0
    # the reviewer's logins come from the setting before the repository variable
    assert merge_check(merge_state(["ci/merge-check.mjs"], reviews=[approved]), REVIEWER_LOGINS="someone-else")[0] == 1


def test_merge_check_command_names_no_repository_of_its_own(merge_check):
    state = merge_state(["src/orders.ts"])
    assert merge_check(state, repository=None)[0] == 0                    # the repository of the checkout, as gh names it
    status, out = merge_check({**state, "repo": ""}, repository=None)
    assert status == 2 and "set GITHUB_REPOSITORY to owner/repository" in out
    other = json.loads(json.dumps(state).replace("repos/o/r/", "repos/o/other/").replace('"repos/o/r"', '"repos/o/other"'))
    assert merge_check(other, repository="o/other")[0] == 0


# The rule as GitHub judges it (MERGE_GATE=1, from merge-gate.yml): the lists are the script's own, the reviewer's
# logins are the ones the workflow passes, the gate's own run does not hold it up, and the verdict becomes a status.

def test_merge_check_does_not_wait_for_the_gates_own_workflows_and_still_counts_a_job_that_only_borrows_the_name():
    code = REPLACED_JS + """
      const CI_RUN = { id: 11, workflow_id: 7, check_suite_id: 200, path: '.github/workflows/ci.yml' };
      const GATE = { id: 12, workflow_id: 9, check_suite_id: 300, path: '.github/workflows/merge-gate.yml' };
      const TRIGGER = { id: 13, workflow_id: 10, check_suite_id: 400, path: '.github/workflows/merge-gate-trigger.yml' };
      const running = (name, id, suite) => ({ name, id, status: 'in_progress', conclusion: null, check_suite: { id: suite } });
      const own = currentCheckRuns([...passed, running('merge-gate', 95, 300), running('review-arrived', 96, 400)], [CI_RUN, GATE, TRIGGER]);
      const borrowed = currentCheckRuns([...passed, running('merge-gate', 95, 200)], [CI_RUN, GATE]);
      console.log(JSON.stringify([own.map((r) => r.name), checkRunProblems(own, HEAD).why, checkRunProblems(borrowed, HEAD).why]));"""
    names, why, borrowed = mc(code)
    assert "merge-gate" not in names and "review-arrived" not in names and why == []
    assert borrowed == ["merge-gate: still in_progress"]        # a job of the pipeline named like the gate is still a job of the pipeline


def test_merge_check_on_github_takes_its_lists_from_the_script_whatever_the_environment_says():
    code = """console.log(JSON.stringify([REQUIRED_CHECKS, isGate('ci/x.sh'), isGate('pipeline/x.sh'),
      needsReviewerApproval(['e2e/parity-exceptions.yaml']), besideGates(['ci/x.sh', 'src/x.ts'])]));"""
    loosened = {"REQUIRED_CHECKS": "backend", "GATE_PATHS": "pipeline/", "REVIEWED_LISTS": "lists/none.yaml", "GATE_COMPANIONS": "src/",
                "UNREVIEWED_PATHS": "e2e/"}
    assert mc(code, **loosened) == [["backend"], False, True, False, ["ci/x.sh"]]                                # by hand: the settings are read
    assert mc(code, MERGE_GATE="1", **loosened) == \
        [["backend", "frontend", "checks", "e2e", "evidence-gate"], True, False, True, ["src/x.ts"]]     # on GitHub: they are not
    # where the suite lives is the workflow's to say, and is read
    assert mc("console.log(JSON.stringify(changesSuite(['web/e2e/specs/a.spec.ts'])));", MERGE_GATE="1", E2E_DIR="web") is True


def test_merge_check_turns_a_verdict_into_a_status_pending_only_while_checks_run():
    code = """console.log(JSON.stringify([gateStatus([]), gateStatus(['backend: still in_progress', 'e2e: still queued']),
      gateStatus(['backend: still in_progress', 'e2e: failure (required)']), gateStatus(['x'.repeat(200)]).description.length]));"""
    ok, waiting, failed, length = mc(code)
    assert ok["state"] == "success" and waiting["state"] == "pending" and failed["state"] == "failure"
    assert waiting["description"] == "backend: still in_progress (and 1 more)" and length == 140


def writes(tmp_path):
    return [json.loads(l) for l in (tmp_path / "gh-state.json.writes").read_text().splitlines()]


def second_pull_request(state, number, sha, change):
    """Add an open pull request shaped like number 7, with `change` applied to its head's check runs."""
    for path, answer in list(state["api"].items()):
        if "pulls/7" in path or HEAD_SHA in path:
            state["api"][path.replace("pulls/7", f"pulls/{number}").replace(HEAD_SHA, sha)] = json.loads(json.dumps(answer).replace(HEAD_SHA, sha))
    change(state["api"][f"repos/o/r/commits/{sha}/check-runs?per_page=100"]["check_runs"])
    state["api"]["repos/o/r/pulls?state=open&per_page=100"].append({"number": number, "head": {"sha": sha}})


def test_merge_check_by_hand_says_the_status_decides_and_cannot_set_it(merge_check, tmp_path):
    status, out = merge_check(merge_state(["src/orders.ts"]))
    assert status == 0 and "This run only reports the rule. What decides is the commit status `merge-gate`" in out
    status, out = merge_check(merge_state(["src/orders.ts"]), "--all-open", "--status")
    assert status == 2 and "--status is for the merge-gate workflow" in out and writes(tmp_path) == []
    assert merge_check(merge_state(["src/orders.ts"]), "7", "--all-open")[0] == 2
    assert merge_check(merge_state(["src/orders.ts"]), "--force")[0] == 2
    status, out = merge_check(merge_state(["src/orders.ts"]), "--all-open")              # every open one, reported, nothing set
    assert status == 0 and "#7 may merge" in out and writes(tmp_path) == []


def test_merge_check_on_github_sets_merge_gate_on_the_head_of_every_open_pull_request(merge_check, tmp_path):
    state = merge_state(["src/orders.ts"])
    second_pull_request(state, 8, "c" * 40, lambda runs: runs[0].update(status="in_progress", conclusion=None))
    second_pull_request(state, 9, "d" * 40, lambda runs: runs[1].update(conclusion="failure"))
    status, out = merge_check(state, "--all-open", "--status", MERGE_GATE="1", REVIEWER_LOGINS=REVIEWER,
                              GITHUB_RUN_ID="77", GITHUB_SERVER_URL="https://github.example")
    assert status == 0, out
    assert "What decides is the commit status" not in out
    sent = {w[2]: dict(f.split("=", 1) for f in w[3:] if f != "-f") for w in writes(tmp_path)}
    assert set(sent) == {f"repos/o/r/statuses/{HEAD_SHA}", f"repos/o/r/statuses/{'c' * 40}", f"repos/o/r/statuses/{'d' * 40}"}
    assert all(w["context"] == "merge-gate" and w["target_url"] == "https://github.example/o/r/actions/runs/77" for w in sent.values())
    assert sent[f"repos/o/r/statuses/{HEAD_SHA}"]["state"] == "success"
    assert sent[f"repos/o/r/statuses/{'c' * 40}"] == {"state": "pending", "context": "merge-gate", "description": "backend: still in_progress",
                                                    "target_url": "https://github.example/o/r/actions/runs/77"}
    assert sent[f"repos/o/r/statuses/{'d' * 40}"]["state"] == "failure" and sent[f"repos/o/r/statuses/{'d' * 40}"]["description"].startswith("frontend: failure")
    # a status that cannot be written is the run's failure, not a silent pass
    state["refuse_writes"] = True
    status, out = merge_check(state, "--all-open", "--status", MERGE_GATE="1", REVIEWER_LOGINS=REVIEWER)
    assert status == 1 and f"could not set merge-gate on {HEAD_SHA[:7]}" in out


def test_merge_check_on_github_takes_the_reviewers_logins_from_the_workflow_and_never_from_the_repository_variable(merge_check, tmp_path):
    approved = {"user": {"login": AGENT}, "state": "APPROVED", "commit_id": HEAD_SHA}
    state = merge_state(["ci/merge-check.mjs"], reviews=[approved])
    state["variables"]["REVIEWER_LOGINS"] = AGENT              # the variable now names the author of the change as its reviewer
    assert merge_check(state)[0] == 0                          # by hand, with nothing set, the variable is what is read
    status, out = merge_check(state, "--all-open", "--status", MERGE_GATE="1", REVIEWER_LOGINS=REVIEWER)
    assert status == 0 and f"has no APPROVED review on {HEAD_SHA[:7]} by {REVIEWER}" in out
    assert [w[3:] for w in writes(tmp_path)][0][1] == "state=failure"
    status, out = merge_check(state, "--all-open", "--status", MERGE_GATE="1")       # no secret, no variable passed: nobody's approval counts
    assert "(REVIEWER_LOGINS empty)" in out and [w[3:] for w in writes(tmp_path)][0][1] == "state=failure"
    # a pull request that cannot be judged gets the state `error`, and the run fails
    del state["api"]["repos/o/r/pulls/7/files?per_page=100"]
    status, out = merge_check(state, "--all-open", "--status", MERGE_GATE="1", REVIEWER_LOGINS=REVIEWER)
    assert status == 1 and "#7 could not be judged" in out and [w[3:] for w in writes(tmp_path)][0][1] == "state=error"



# --- junit-check.mjs: a skipped, inverted, empty or missing report fails its job -------------------------------------

JUNIT_PASSED = '<testcase classname="a.test.ts" name="passes" time="0.1"></testcase>'
JUNIT_FAILED = '<testcase classname="a.test.ts" name="fails" time="0.1"><failure message="x"/></testcase>'
JUNIT_SKIPPED = '<testcase classname="a.test.ts" name="is skipped" time="0"><skipped/></testcase>'
JUNIT_SKIPPED_TOO = '<testcase classname="a.test.ts" name="is skipped too" time="0">\n  <skipped message="todo"></skipped>\n</testcase>'
# What Playwright's JUnit reporter writes for `test.fail()` and for the annotation `{ type: 'fail' }`.
JUNIT_INVERTED = ('<testcase name="is inverted" classname="a.spec.ts" time="0.002">\n<properties>\n<property name="fail" value="">\n'
                  '</property>\n</properties>\n</testcase>')


def junit_report(tmp_path, name, cases):
    f = tmp_path / name
    f.write_text(f'<?xml version="1.0"?>\n<testsuites><testsuite name="s" tests="{len(cases)}">{"".join(cases)}</testsuite></testsuites>\n')
    return str(f)


def junit_check(*args):
    r = subprocess.run(["node", str(CI / "junit-check.mjs"), *args], capture_output=True, text=True)
    return r.returncode, r.stdout + r.stderr


def test_junit_check_passes_a_report_of_passing_tests(tmp_path):
    status, out = junit_check(junit_report(tmp_path, "ok.xml", [JUNIT_PASSED, JUNIT_PASSED]))
    assert status == 0, out


def test_junit_check_fails_a_skipped_test_and_names_it(tmp_path):
    for case in (JUNIT_SKIPPED, JUNIT_SKIPPED_TOO):
        status, out = junit_check(junit_report(tmp_path, "skip.xml", [JUNIT_PASSED, case]))
        assert status == 1 and "skipped test" in out and "is skipped" in out, out


def test_junit_check_fails_a_report_with_no_test_unless_an_empty_shard_is_allowed(tmp_path):
    empty = junit_report(tmp_path, "empty.xml", [])
    assert junit_check(empty)[0] == 1
    assert junit_check("--allow-empty", empty)[0] == 0
    assert junit_check("--allow-empty", junit_report(tmp_path, "skip2.xml", [JUNIT_SKIPPED]))[0] == 1   # still no skipped test


def test_junit_check_counts_reports_together_and_fails_a_missing_one_even_where_empty_is_allowed(tmp_path):
    assert junit_check(junit_report(tmp_path, "one.xml", [JUNIT_PASSED]), junit_report(tmp_path, "none.xml", []))[0] == 0
    missing = str(tmp_path / "missing.xml")
    for status, out in (junit_check(missing), junit_check("--allow-empty", missing),
                        junit_check("--allow-empty", junit_report(tmp_path, "two.xml", [JUNIT_PASSED]), missing)):
        assert status == 1 and "missing.xml: no such report" in out, out
    assert junit_check()[0] == 2                                                         # no report named: usage


def test_junit_check_fails_an_inverted_test_and_names_it_even_where_empty_is_allowed(tmp_path):
    for args in ([], ["--allow-empty"]):
        status, out = junit_check(*args, junit_report(tmp_path, "inverted.xml", [JUNIT_PASSED, JUNIT_INVERTED]))
        assert status == 1 and "inverted test" in out and "is inverted" in out, out


def test_junit_check_leaves_a_failed_test_to_the_test_runner(tmp_path):
    assert junit_check(junit_report(tmp_path, "failed.xml", [JUNIT_FAILED]))[0] == 0


# --- test-switch-check.mjs: a test switched off in the source is refused ---------------------------------------------

SWITCHED_OFF = [
    "import { it } from 'vitest';\nit.skip('a', () => {});",
    "import { it } from 'vitest';\nit.only('a', () => {});",
    "import { it } from 'vitest';\nit.todo('a');",
    "import { describe } from 'vitest';\ndescribe.skip('a', () => {});",
    "import { it } from 'vitest';\nit.skipIf(true)('a', () => {});",
    "import { it } from 'vitest';\nit.runIf(false)('a', () => {});",
    "import { it } from 'vitest';\nit.fails('a', () => {});",
    "import { it } from 'vitest';\nit['skip']('a', () => {});",
    "import { it } from 'vitest';\nit('a', (ctx) => { ctx.skip(); });",
    "import { test } from '@playwright/test';\ntest.describe.skip('a', () => {});",
    "import { test } from '@playwright/test';\ntest.fixme('a', async () => {});",
    "import { test } from '@playwright/test';\ntest('a', async () => { test.skip(true, 'why'); });",
    "import { it } from 'vitest';\nit('a', { skip: true }, () => {});",
    "import { it } from 'vitest';\nit('a', { 'only': true }, () => {});",
    "import { it } from 'vitest';\nit('a', { todo: true }, () => {});",
    "import { it } from 'vitest';\nit('a', { fails: true }, () => {});",
    "import { describe } from 'vitest';\ndescribe.only('a', () => {});",
    "import { it } from 'vitest';\nconst { fails } = it;\nfails('a', () => {});",
    "import { it } from 'vitest';\nconst { skip: off } = it;\noff('a', () => {});",
    "import { it } from 'vitest';\nit[`fails`]('a', () => {});",
    "import { it } from 'vitest';\nit[`skip`]('a', () => {});",
    "import { test } from '@playwright/test';\ntest('a', async () => { test.fail(); });",
    "import { test } from '@playwright/test';\ntest.fail('a', async () => {});",
    "import { test } from '@playwright/test';\ntest('a', { annotation: { type: 'fail' } }, async () => {});",
    "import { test } from '@playwright/test';\ntest('a', { annotation: [{ type: 'issue' }, { type: 'skip' }] }, async () => {});",
    "import { test } from '@playwright/test';\ntest('a', { annotation: { type: 'fixme', description: 'later' } }, async () => {});",
]
SWITCHED_ON = [
    "import { describe, it } from 'vitest';\ndescribe('a', () => { it('b', () => {}); });",
    "import { test } from '@playwright/test';\nconst row = { a: 1 };\n"
    "test('a', { annotation: { type: 'issue', description: 'x' } }, async () => { console.log(row[`a`]); });",
]


def switch_check(*args, cwd=None):
    r = subprocess.run(["node", str(CI / "test-switch-check.mjs"), *args], capture_output=True, text=True, cwd=cwd)
    return r.returncode, r.stdout + r.stderr


def test_switch_check_refuses_each_form(tmp_path):
    for where in ("packages/core/test/unit/x.test.ts", "apps/web/test/x.ts", "e2e/checks/x.spec.ts", "src/orders.spec.mjs"):
        for i, code in enumerate(SWITCHED_OFF):
            f = tmp_path / str(i) / where
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(code)
            status, out = switch_check(str(tmp_path / str(i)))
            assert status == 1 and "a test is never switched off" in out and f"{where}:" in out, (where, code, out)
    found = js(imp("test-switch-check.mjs", "switchedOff") + f"console.log(JSON.stringify({json.dumps(SWITCHED_OFF)}.map((c) => switchedOff(c, 'x.test.ts').length)));")
    assert all(found), found
    lines = js(imp("test-switch-check.mjs", "switchedOff") + "console.log(JSON.stringify(switchedOff(\"it('a', () => {});\\nconst { fails } = it;\", 'x.test.ts')));")
    assert [h["line"] for h in lines] == [2]                                             # each place is named by its line


def test_switch_check_passes_ordinary_tests_and_leaves_out_node_modules(tmp_path):
    for i, code in enumerate(SWITCHED_ON):
        (tmp_path / "test").mkdir(exist_ok=True)
        (tmp_path / "test" / f"ok{i}.test.ts").write_text(code)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/pager.ts").write_text("export const page = (q) => q.skip(10).take(5);\n")   # layer A only
    (tmp_path / "node_modules/x/test").mkdir(parents=True)
    (tmp_path / "node_modules/x/test/a.test.js").write_text("it.skip('a', () => {});\n")         # not the repository's
    status, out = switch_check(cwd=tmp_path)
    assert status == 0 and "2 test file(s), 1 other source file(s), none switched off" in out, out
    assert switch_check("--all", cwd=tmp_path)[0] == 2


def test_switch_check_refuses_a_skipped_dotnet_test_and_passes_the_shipped_suite_templates(tmp_path):
    cs = tmp_path / "backend/tests/App.Tests/OrdersTests.cs"
    cs.parent.mkdir(parents=True)
    cs.write_text('using Xunit;\npublic class OrdersTests {\n  [Fact]\n  public void A() {}\n  [Fact(Skip = "later")]\n  public void B() {}\n}\n')
    status, out = switch_check(str(tmp_path))
    assert status == 1 and "OrdersTests.cs:5:" in out, out
    cs.write_text('using Xunit;\npublic class OrdersTests {\n  [Fact]\n  public void A() { var p = new Page { Skip = 10 }; }\n}\n')
    assert switch_check(str(tmp_path))[0] == 0, "an object initialiser is not an attribute"
    status, out = switch_check(str(ROOT / "skills/parity-e2e/templates"))
    assert status == 0, out                                                             # the scaffold's own suite is not refused


SWITCHED_OFF_TOO = [
    "import { it } from 'vitest';\nconst k = 'fails';\nit[k]('a', () => {});",
    "import { it } from 'vitest';\nReflect.get(it, 'fails')('a', () => {});",
    "import { it } from 'vitest';\nit.fails('a', () => {});",
    "import { test } from 'bun:test';\ntest.failing('a', () => {});",
    "import { it } from 'vitest';\nit.todoIf(c)('a', () => {});",
    "import { test } from 'bun:test';\ntest.if(c)('a', () => {});",
    "import { it } from 'vitest';\nit.fa\\u0069ls('a', () => {});",
    "import { it } from 'vitest';\nit['\\x66ails']('a', () => {});",
    "import { it } from 'vitest';\nit[`${'fa'}ils`]('a', () => {});",
    "import { it } from 'vitest';\nconst off = Reflect.get(it, 'skip');\noff('a', () => {});",
    "import { it } from 'vitest';\nit?.skip('a', () => {});",
    "import { test } from '@playwright/test';\ntest('a', async ({}, testInfo) => { testInfo.fixme(); });",
    "import { test } from 'node:test';\ntest('a', (t) => { t.skip(); });",
    "import { it } from 'vitest';\nconst x = it;\nx.skip('a', () => {});",
    "import { it } from 'vitest';\nit('a', { skip }, () => {});",
    "import { test } from '@playwright/test';\ntest.describe.configure({ mode: 'serial' });\ntest.describe['only']('a', () => {});",
    "import { test } from '@playwright/test';\ntest('a', async () => { test.info().annotations.push({ type: 'skip' }); });",
]
SWITCHED_ON_TOO = [
    "import { test, expect } from '@playwright/test';\ntest('a', async ({ request }) => {\n"
    "  const res = await request.get('/api/todos', { params: { skip: 0, limit: 10 } });\n"
    "  const body = await res.json();\n  expect(body[0].todo).toBe('Buy milk');\n"
    "  await request.post('/api/todos', { data: { todo: 'x', completed: false } });\n"
    "  if (!res.ok()) assert.fail('x');\n});",
    "import { it } from 'vitest';\n// it.skip would switch this off; /* it.only */ too\nit('a', () => {});",
    "// spec lint: refuse switched-off tests\nconst BANNED = ['skip', 'only', 'fixme'];\n"
    "export const check = (src) => BANNED.filter((n) => new RegExp(`test\\\\.${n}\\\\(`).test(src));",
    "import test from 'node:test'; import assert from 'node:assert';\n"
    "test('refuses a skipped spec', () => { assert.deepEqual(check(\"test.skip('x', () => {})\"), ['skip']); });",
    "import { it } from 'vitest';\nit('a', { skip: false, concurrent: true }, () => {});\nit.concurrent('b', () => {});",
    "import { it } from 'vitest';\nit('a', () => { const re = /it.skip('/; expect(re.test(\"x\")).toBe(false); });",
    "import { test } from '@playwright/test';\ntest('a', async ({ context }) => { const page = await context.newPage(); const c = context; });",
    "import { it } from 'vitest';\nconst t = (k) => k;\nit('a', () => { expect(t('skip')).toBe('skip'); const label = t; });",
]


def test_switch_check_refuses_what_hides_behind_a_variable_a_reflection_an_escape_or_another_runner():
    found = js(imp("test-switch-check.mjs", "switchedOff") + f"console.log(JSON.stringify({json.dumps(SWITCHED_OFF_TOO)}.map((c) => switchedOff(c, 'x.test.ts').length)));")
    assert all(found), [c for c, n in zip(SWITCHED_OFF_TOO, found) if not n]


def test_switch_check_passes_honest_files_that_name_the_switches_as_data(tmp_path):
    found = js(imp("test-switch-check.mjs", "switchedOff") + f"console.log(JSON.stringify({json.dumps(SWITCHED_ON_TOO)}.map((c) => switchedOff(c, 'e2e/x.spec.ts'))));")
    assert found == [[]] * len(SWITCHED_ON_TOO), [(c, n) for c, n in zip(SWITCHED_ON_TOO, found) if n]
    cs = tmp_path / "tests/PagingTests.cs"
    cs.parent.mkdir(parents=True)
    cs.write_text("using Xunit;\npublic class PagingTests { [Fact] public void Pages() { var q = new[] { new Page { Skip = 10, Take = 5 } }; "
                  "int[] a = [ new Page { Skip = 1 }.Skip ]; } }\n// [Fact(Skip = \"x\")]\n")
    assert switch_check(str(tmp_path)) == (0, "test-switch-check: 1 test file(s), 0 other source file(s), none switched off\n")


def test_switch_check_refuses_an_ignored_dotnet_test_in_a_test_project(tmp_path):
    cs = tmp_path / "tests/T.cs"
    cs.parent.mkdir(parents=True)
    for attr in ('[Theory(Skip = "x")]', '[Test, Ignore("later")]', '[TestMethod]\n[Ignore]', '[Explicit]', '[TestCase(1), Explicit("slow")]',
                 '[Xunit.Fact(Skip = "x")]', '[FactAttribute(Skip = "x")]'):
        cs.write_text(f"using Xunit;\npublic class T {{\n  {attr}\n  public void A() {{}}\n}}\n")
        status, out = switch_check(str(tmp_path))
        assert status == 1 and ("T.cs:3:" in out or "T.cs:4:" in out), (attr, out)
    for honest in ('[Fact]\n  public void A() { var p = new Page { Skip = 10 }; }', '[Fact(DisplayName = "Skip = x")]',
                   '[Trait("Skip", "x")]', '[Fact]\n  public void A() { var s = items[Skip = 1]; }'):
        cs.write_text(f"using Xunit;\npublic class T {{\n  {honest}\n  public void B() {{}}\n}}\n")
        assert switch_check(str(tmp_path))[0] == 0, honest


# Cases of an independent re-check: each refused (both layers), each honest file passing, and what is still not seen.
SWITCHED_OFF_SOURCES = [
    ('a01.test.js', "(it).skip('x', () => {});\n"),
    ('a02.test.js', "globalThis.it.skip('x', () => {});\n"),
    ('a03.test.js', "import { it as x } from 'vitest'; x.fails('x', () => {});\n"),
    ('a04.test.js', "const {skip} = test; skip('x', () => {});\n"),
    ('a05.test.js', "it?.skip('x', () => {});\n"),
    ('a06.test.js', "it . skip('x', () => {});\n"),
    ('a07.test.js', "it /* c */\n  // d\n  .skip('x', () => {});\n"),
    ('a08.test.js', "it['sk'+'ip']('x', () => {});\n"),
    ('a09.test.js', "describe.skip.each([1])('x', () => {});\n"),
    ('a10.test.js', "const r = /`/; \nit.skip('x', () => {});\n"),
    ('a11.test.js', "function f(s){ if (s) /`/.test(s); }\nit.skip('after backtick regex following paren', () => {});\nconst z = `end`;\n"),
    ('a12.test.js', "const q = a++ / 2; it.fails('x', () => {}); const w = 1 / 2;\n"),
    ('a13.test.tsx', "const el = <code>use ` here</code>;\nit.skip('after jsx backtick', () => {});\nconst s = `x`;\n"),
    ('a14.test.js', "const s = `a ${ `b ${ {a:1}.a } ` } c`;\nit.skip('x', () => {});\n"),
    ('a15.test.js', "const x = (it); x.skip('x', () => {});\n"),
    ('a16.test.js', "const { it: x } = require('vitest'); x.fails('x', () => {});\n"),
    ('a17.test.js', "const { ['skip']: s } = it; s('x', () => {});\n"),
    ('a18.test.js', "const { ...r } = it; r.skip('x', () => {});\n"),
    ('a19.test.js', "const [x] = [it]; x.skip('x', () => {});\n"),
    ('a20.test.js', "const x = it.bind(null); x.skip;  const y = Object.assign(it); y.fails('x', () => {});\n"),
    ('a21.test.js', "it('a', { ['skip']: true }, () => {});\n"),
    ('a22.test.js', "it('a', { ...{ skip: true } }, () => {});\n"),
    ('a23.test.js', "it('a', Object.assign({}, { fails: true }), () => {});\n"),
    ('a24.test.js', "test('x', ({ skip }) => { skip(); });\n"),
    ('a25.spec.ts', "test('x', async ({ page }, info) => { info.fail(); expect(1).toBe(2); });\n"),
    ('a26.test.js', "xit('x', () => {}); xdescribe('y', () => {}); fit('z', () => {}); xtest('q', ()=>{});\n"),
    ('a27.test.js', "require('vitest').it.fails('x', () => {});\n"),
    ('a28.test.js', "import * as v from 'vitest'; v.it.fails('x', () => {});\n"),
    ('a29.test.js', "it.each`a${1}`('x', { fails: true }, () => {});\n"),
    ('a30.test.ts', "const f = <T,>(a: T) => a; @dec class A { m<T>(x: T): Array<Array<T>> { return [] as any; } }\nit.skip('x', () => {});\n"),
    ('a31.test.js', "const a = 1\n/foo'/.test('x')\nit.skip('x', () => {});\n"),
    ('a32.test.js', "label: { }\n/`/.test('q');\nit.skip('regex after block', () => {});\nconst t2 = `x`;\n"),
    ('a33.test.js', "it.skip('x', () => {});\n"),
    ('a34.test.js', "it\n?.\n[ 'skip' ]('x', () => {});\n"),
    ('a35.test.js', "it.concurrent.fails('x', () => {}); test.describe.serial.only('y', () => {});\n"),
    ('a36.test.js', "const run = cond ? it : it.skip; run('x', () => {});\n"),
    ('a37.test.js', "const m = true && it; m.skip('x', ()=>{});\n"),
    ('a38.test.js', "function g(r){ r.fails('x', ()=>{}); } g(it);\n"),
    ('a39.spec.ts', "import { test as base } from '@playwright/test'; base.fixme('x', async () => {});\n"),
    ('a40.test.js', 'const s = \'it\\\'s\'; const u = "a\\\nb"; it.skip(\'x\', () => {});\n'),
    ('a41.test.js', "const h = '<!--'; const re = x => x.replace(/[/`]/g, ''); \nit.skip('x', () => {});\n"),
    ('a42.test.js', "if (a) {\n}\n/`/.exec(s);\nit.only('x', () => {});\n``;\n"),
    ('a43.spec.ts', "test('x', async ({ page }) => { test.info().annotations.push({ type: 'fixme', description: 'd' }); });\n"),
    ('a44.spec.ts', "test('x', { annotation: [{ type: 'issue' }, { type: 'fail' }] }, async () => {});\n"),
    ('a45.test.js', "it['skip' ]('x', () => {}); it[`only`]('y', ()=>{});\n"),
    ('a46.test.js', "const R = Reflect; R.get(it,'skip')('x', () => {});\n"),
    ('a48.test.js', "it.apply(null, ['a', {fails:true}, ()=>{}]);\n"),
    ('a49.test.js', "Reflect['get'](it, 'skip')('y', ()=>{});\n"),
    ('a50.test.js', "it('a', () => {}), it.skip('b', () => {});\n"),
    ('c01.cs', '[Fact(Skip = "x")] public void A() {}\n'),
    ('c02.cs', '[global::Xunit.Fact(Skip = "x")] public void A() {}\n'),
    ('c03.cs', '[Fact(Skip = "x"), Foo<int>] public void A() {}\n'),
    ('c06.cs', '[Fact(Explicit = true)] public void A() {}\n'),
    ('c08.cs', '[Fact(DisplayName = "a]b", Skip = "x")] public void A() {}\n'),
    ('c09.cs', '[Fact(\n  Skip\n  = "x")] public void A() {}\n'),
    ('c10.cs', '[TestMethod, Ignore] public void A() {}\n'),
    ('c11.cs', '[Theory(Skip = nameof(X))] [InlineData(new[] { 1 })] public void A(int[] a) {}\n'),
    ('c12.cs', 'var s = $"{a["k"]}"; var t = @"a ""b"" [";\n[Fact(Skip = "x")] public void A() {}\n'),
    ('c13.cs', 'var r = """\n  [ "\n  """;\n[Ignore("x")] public void A() {}\n'),
    ('c14.cs', 'var ch = \'"\'; var d = \'\\\\\'\'; \n[Fact(Skip = "x")] public void A() {}\n'),
    ('c15.cs', '[Fact(Skip = "x") /* c */ ] public void A() {}\n'),
    ('c16.cs', '[Fact(DisplayName = $"{1}", Skip = "x")] public void A() {}\n'),
    ('c18.cs', '[Fact(Skip = "x")] [Trait("a", "b")] public void A() {}\n'),
    ('c19.cs', '[type: Fact(Skip = "x")] public void A() {}\n'),
    ('c20.cs', 'var s = $@"{x["a"]} "" "; \n[Fact(Skip = "x")] public void A() {}\n'),
    ('c21.cs', 'var s = $"{(a ? "x" : "y")}"; var q = $"""{{ {a} }}""";\n[Fact(Skip = "x")] public void A() {}\n'),
    ('c22.cs', '[Fact(Skip = "x"), Trait("a", typeof(Dictionary<string, int[]>))] public void A() {}\n'),
    ('c23.cs', '[FactAttribute(Skip = "x")] public void A() {}\n'),
    ('c24.cs', '[Fact(Skip = "x")][Obsolete] public void A() {}\n'),
    ('c25.cs', '[Fact(Timeout = 1, Skip = "x"), Category("a,b)")] public void A() {}\n'),
    ('c26.cs', '[TestCase(1, Ignore = "x")] public void A(int a) {}  \n'),
    ('c27.cs', '[TestCase(1, IgnoreReason = "x")] [Test, Category("x"), Platform(Exclude="Win,Linux,MacOsX,Unix")] public void A(int a) {}  \n'),
    ('c28.cs', 'var c = \'a\'; var x = a[1]; char q = \'\\\'\'; string z = "\\"";\n[Fact(Skip = "x")] public void A() {}\n'),
    ('c05.cs', 'using F = Xunit.FactAttribute;\n[F(Skip = "x")] public void A() {}\n'),   # a named Skip in any attribute
    ('c17.cs', '[Fact] public void A() { Assert.Skip("x"); }\n'),
    ('z.test.js', "describe('a', function () { it('b', function () { this.skip(); }); });\n"),
]
HONEST_SOURCES = [
    ('h01.test.js', 'const cfg = { skip: 1, only: 2 }; const r = body[0].todo; assert.fail(\'x\'); // it.skip\nconst s = "test.skip(\'x\')"; const names = [\'skip\',\'only\']; expect(cfg.skip).toBe(1);\n'),
    ('h02.test.js', 'for (const test of cases) { if (test.skip) continue; run(test.only); }\n'),
    ('h03.test.js', "import test from 'ava'; test('x', t => { if (!ok) t.fail('boom'); });\n"),
    ('h06.test.js', 'module.exports.test = test; exports.it = it;\n'),
    ('h07.test.ts', "test('paging', async () => { const page = await api.list({ skip: 10, take: 5 }); expect(page.items.length).toBe(5); });\n"),
    ('h08.test.ts', "it('q', () => { const q = repo.find({ skip: 0, only: ['a'] }); });\ndescribe('x', () => { beforeEach(() => { db.query({ todo: true }); }); });\n"),
    ('h09.test.ts', "test.each([{ skip: true, name: 'a' }])('row $name', ({ skip }) => { expect(skip).toBe(true); });\n"),
    ('h10.test.ts', "it('x', () => { const ctx = canvas.getContext('2d'); const t = i18n.t; expect(t('a')).toBe('b'); });\nconst context = await browser.newContext(); const page2 = context;\n"),
    ('h11.test.ts', "it('x', async () => { await expect(fn).rejects.toThrow(); expect.fail; const todo = list.todo; if (cond) { return; } });\n"),
    ('h12.test.ts', 'const it2 = it; \n'),
    ('h13.test.ts', "describe('Todo', () => { it('renders', () => { render(<Todo only={true} skip />); }); });\n"),
    ('h14.test.ts', "vi.mock('x', () => ({ test: { skip: vi.fn() }, it: 1 })); const suite = makeSuite(); suite.only = 3;\n"),
    ('h15.test.ts', 'function runner(fn = it) {} ; const cases: Array<typeof test> = []; type T = typeof it;\n'),
    ('h16.test.ts', 'it(\'rule\', () => { ruleTester.run(\'no-skip\', rule, { valid: [\'it("a")\'], invalid: [{ code: \'it.skip()\', only: false }] }); });\n'),
    ('h17.test.ts', "it('x', { timeout: 10, retry: 2 }, () => {}); test('y', { tag: '@only' }, async () => {}); it('z', {skip: false}, ()=>{});\n"),
    ('h18.test.ts', "test('x', async ({ page }) => { await page.getByRole('button', { name: 'Skip' }).click(); await page.route('**/api', r => r.fulfill({ json: { todo: [] } })); });\n"),
    ('h19.test.ts', 'const t = setTimeout(() => {}, 1); const ctx = { fail: 1 }; ctx.fail; t.skip;\n'),
    ('h20.test.ts', "it('uses node test ctx', (t) => { t.diagnostic('x'); t.mock.fn(); });\nsuite('a', () => { test('b', () => { assert.ok(1) }) });\n"),
    ('h1.cs', '[ApiController] public class C { [HttpPost, IgnoreAntiforgeryToken] public void P() {} [IgnoreDataMember] public int X { get; set; } }\n'),
    ('h2.cs', 'var v = opts[IgnoreCase]; var w = map[ExplicitKey]; var p = new Page { Skip = 10 }; var q = db.Items.Skip(5); [Fact] public void A() {}\n'),
    ('h3.cs', '[Fact(DisplayName = "Skip = works")] public void A() { var s = "[Ignore]"; /* [Explicit] */ }\n'),
    ('h4.cs', '[JsonIgnore] public int X; [StructLayout(LayoutKind.Explicit)] struct S {} [Theory, InlineData(Skip.None)] public void A(Skip s) {}\n'),
    ('e2e/fixtures.ts', "import { test as base } from '@playwright/test';\nexport const test = base.extend<{ todo: Todo }>({ todo: async ({}, use) => { await use(1); } });\nexport const describe = test.describe;\nexport { expect } from '@playwright/test';\n"),
    ('e2e/h05.spec.ts', 'test.extend({ todo: async ({}, use) => { await use(1); } });\n'),
]
STILL_NOT_SEEN = [
    ('a47.test.js', "const k = 'skip'; Object.getOwnPropertyDescriptor(it, k).value('x', () => {});\n"),
    ('c04.cs', 'class SkipFact : FactAttribute { public SkipFact() { Skip = "x"; } }\n[SkipFact] public void A() {}\n'),
    ('c07.cs', '#if NEVER\n[Fact] public void A() {}\n#endif\n'),
]


def switched_off_by_file(cases):
    return js(imp("test-switch-check.mjs", "switchedOff")
              + f"console.log(JSON.stringify({json.dumps(cases)}.map(([f, c]) => switchedOff(c, f))));")


def test_switch_check_refuses_every_switched_off_case_of_the_recheck():
    found = switched_off_by_file(SWITCHED_OFF_SOURCES)
    assert [f for (f, _), hits in zip(SWITCHED_OFF_SOURCES, found) if not hits] == []


def test_switch_check_passes_every_honest_case_of_the_recheck(tmp_path):
    found = switched_off_by_file(HONEST_SOURCES)
    assert [(f, hits) for (f, _), hits in zip(HONEST_SOURCES, found) if hits] == []
    for f, code in HONEST_SOURCES:
        path = tmp_path / (f if "/" in f else f"tests/{f}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code)
    (tmp_path / "src").mkdir()
    (tmp_path / "src/lib.js").write_text("it.skip('not a test file')\n")
    status, out = switch_check(str(tmp_path))
    assert status == 0, out


def test_switch_check_still_does_not_see_what_its_header_lists():
    """The forms the header and the skill name as not seen: a test here documents them, and fails once one is seen."""
    found = switched_off_by_file(STILL_NOT_SEEN + [
        ("x.test.js", "const k = 'fa' + 'ils'; it[k]; const f = Reflect.get; f(it, k)('x', () => {});\n"),
        ("y.test.js", "const o = { skip: true }; it('a', o, () => {});\n"),
        ("w.test.ts", "const opts = { fails };\nit('a', opts, () => {});\n"),            # options built elsewhere
    ])
    assert found == [[]] * len(found), found


INVERTED_EVERYWHERE = [
    "// it.fails('a', () => {}) would invert this test\nit('a', () => {});",
    "const fixture = \"it.fails('x', () => {})\";\nit('a', () => {});",
    "it /* c */ . /* d */\n  fails('a', () => {});",
    "it?.failing('a', () => {});",
    "it[`fails`]('a', () => {});",
    "it [ 'skipIf' ](true)('a', () => {});",
    "it.\\u{66}ails('a', () => {});",
    "it['\\x66ailing']('a', () => {});",
    "it('a', { fails: true }, () => {});",
    "it('a', { 'failing': 1 }, () => {});",
    "it('a', { ['fails']: true }, () => {});",
    "const { fails = 1 } = it;",
    "const s = `${x}\nit.fails('a', () => {});",                                  # a template still open: layer A still sees it
    "test.fixme('a', async () => {});",
    "xit('a', () => {});", "xdescribe('a', () => {});", "xtest`a`;", "fit('a', () => {});", "fdescribe('a', () => {});",
    "xcontext('a', () => {});", "xit.each([1])('a', () => {});",
]
INVERTED_HONEST = [
    "it('fails when the limit is exceeded', () => { expect(() => f(11)).toThrow(); });",
    "const fixture = 'it.fa' + 'ils(';\nit('names the fixture', () => { expect(check(fixture + \"'x', () => {})\")).toBe(1); });",
    "it('a', { fails: false }, () => {});",
    "const failsafe = 1; const r = { failures: 2 }; model.fit(data); const fits = 1;",
    "const reason = 'it fails: the cause';",
]


def test_switch_check_refuses_an_inverted_test_from_the_raw_text_whatever_the_tokens_say():
    found = js(imp("test-switch-check.mjs", "switchedOff") + f"console.log(JSON.stringify({json.dumps(INVERTED_EVERYWHERE)}.map((c) => switchedOff(c, 'x.test.ts').length)));")
    assert all(found), [c for c, n in zip(INVERTED_EVERYWHERE, found) if not n]
    found = js(imp("test-switch-check.mjs", "switchedOff") + f"console.log(JSON.stringify({json.dumps(INVERTED_HONEST)}.map((c) => switchedOff(c, 'x.test.ts'))));")
    assert found == [[]] * len(INVERTED_HONEST), [(c, n) for c, n in zip(INVERTED_HONEST, found) if n]


SWITCH_USES = [
    "test.skip`a`;",
    "describe.skip.each([1])('a', () => {});",
    "(it).skip('a', () => {});", "((it)).only('a', () => {});",
    "globalThis.it.skip('a', () => {});", "require('vitest').it.only('a', () => {});",
    "import * as v from 'vitest';\nv.it.skip('a', () => {});",
    "import { it as x } from 'vitest';\nx.skip('a', () => {});",
    "import { test as base } from '@playwright/test';\nbase.skip('a', async () => {});",
    "const { it: x } = require('vitest');\nx.only('a', () => {});",
    "const x = (it);\nx.todo('a');",
    "const it2 = it;\nit2.skip('a', () => {});",
    "import { test as base } from '@playwright/test';\nexport const test = base.extend({ a: 1 });\ntest.skip('b', async () => {});",
    "import { test as base } from '@playwright/test';\nconst t2 = base.extend<{ a: number }>({ a: 1 });\nt2.only('b', async () => {});",
    "const off = it.skip;\noff('a', () => {});",
    "test('a', async ({}, testInfo) => { testInfo.skip(); });",
    "test('a', async ({}, testInfo) => { testInfo.fail(); });",
    "it('a', (ctx) => { ctx.todo(); });", "it('a', (context) => { context.skip(); });", "test('a', (t) => { t.skip(); });",
    "it('a', { ['skip']: true }, () => {});", "it('a', { [`only`]: true }, () => {});",
]
SWITCH_READS = [
    "for (const test of cases) { if (test.skip) continue; run(test.only); }",
    "const suite = make(); suite.only = 3; suite.skip = false;",
    "import { test as base } from '@playwright/test';\nexport const test = base.extend({ todo: async ({}, use) => { await use(1); } });",
    "test.extend({ todo: async ({}, use) => { await use(1); } });",
    "exports.it = it; module.exports.test = test;",
    "function runner(fn = it) { return fn; }",
    "import test from 'ava';\ntest('a', (t) => { t.fail('boom'); });",
    "test('a', async ({ page }, testInfo) => { testInfo.annotations.push({ type: 'issue' }); });",
    "for (const test of cases) { run(test.steps[0]); test.rows[1](); }",                  # a number names no switch
    "test('a', async ({ context }) => { const c = context; const k = 'x'; await c[k].close(); });",   # a browser context
]


def test_switch_check_counts_a_switch_only_when_it_is_used_and_follows_a_receiver_under_another_name():
    found = js(imp("test-switch-check.mjs", "switchedOff") + f"console.log(JSON.stringify({json.dumps(SWITCH_USES)}.map((c) => switchedOff(c, 'x.test.ts').length)));")
    assert all(found), [c for c, n in zip(SWITCH_USES, found) if not n]
    found = js(imp("test-switch-check.mjs", "switchedOff") + f"console.log(JSON.stringify({json.dumps(SWITCH_READS)}.map((c) => switchedOff(c, 'e2e/x.spec.ts'))));")
    assert found == [[]] * len(SWITCH_READS), [(c, n) for c, n in zip(SWITCH_READS, found) if n]


TOKENIZER_TRAPS = [
    ("x.test.js", "function f(s) { if (s) /`/.test(s); }\nit.skip('a', () => {});\nconst z = `end`;"),
    ("x.test.js", "if (a) {\n}\n/`/.exec(s);\nit.only('a', () => {});\n``;"),
    ("x.test.js", "label: { }\n/`/.test('q');\nit.skip('a', () => {});\nconst t2 = `x`;"),
    ("x.test.js", "const q = a++ / 2; it.only('a', () => {}); const w = 1 / 2;"),
    ("x.test.tsx", "const el = <code title=\"`\">use ` here {`${1}`}</code>;\nit.skip('a', () => {});\nconst s = `x`;"),
    ("x.test.js", "const s = `a ${ `b ${ {a:1}.a } ` } c`;\nit.skip('a', () => {});"),
    ("x.test.ts", "const f = <T,>(a: T) => a;\nit.skip('a', () => {});"),
]


def test_switch_check_keeps_its_place_past_a_regex_a_division_or_jsx_and_refuses_a_file_it_cannot_read():
    found = switched_off_by_file(TOKENIZER_TRAPS)
    assert [f"{f}: {c}" for (f, c), hits in zip(TOKENIZER_TRAPS, found)
            if not any("could not read" not in h["form"] for h in hits)] == []
    for code in ("const s = `open\nit('a', () => {});", "const s = 'open\nit('a', () => {});", "/* open\nit('a', () => {});",
                 "const r = x => /open\nit('a', () => {});"):
        hits = switched_off_by_file([("x.test.js", code)])[0]
        assert hits and "could not read" in hits[0]["form"], (code, hits)
    honest = [("x.test.tsx", "const el = <p>it's `fine`</p>;\nit('a', () => { expect(a / b / c).toBe(1); const r = /x/g; });"),
              ("x.test.js", "const w = (a + b) / 2 / c; const o = {}\n/x/.test(s) && it('a', () => {});")]
    assert switched_off_by_file(honest) == [[], []]


# A status sits on a commit, not on a pull request: a documents pull request into a side branch must not pass the head
# that a code pull request into the default branch shares.

def side_branch_state(order):
    """Branch b1 holds code; b2 adds a document on top. Pull request 7 is b2 into b1 (documents only), 8 the same head
    into main (code, approved, every check green). `order`: the order in which GitHub lists them."""
    state = merge_state(["docs/note.md"], reviews=())
    second_pull_request(state, 8, HEAD_SHA, lambda runs: None)
    state["api"]["repos/o/r/pulls/7"] = {**state["api"]["repos/o/r/pulls/7"], "base": {"sha": "c" * 40, "ref": "b1"}}
    state["api"]["repos/o/r/pulls/8/files?per_page=100"] = [{"filename": "docs/note.md"}, {"filename": "src/app.ts"}]
    state["api"]["repos/o/r/pulls/8/reviews?per_page=100"] = []
    state["api"]["repos/o/r/pulls?state=open&per_page=100"] = [{"number": n, "head": {"sha": HEAD_SHA}} for n in order]
    return state


def test_merge_check_refuses_a_pull_request_whose_base_is_not_the_default_branch(merge_check):
    state = side_branch_state([7])
    status, out = merge_check(state)
    assert status == 1 and "base is not the default branch" in out, out
    state["api"]["repos/o/r/pulls/7"]["base"]["ref"] = "main"
    assert merge_check(state)[0] == 0


def test_merge_check_writes_the_worst_verdict_of_the_pull_requests_that_share_a_head_in_either_order(merge_check, tmp_path):
    for order in ([7, 8], [8, 7]):
        status, out = merge_check(side_branch_state(order), "--all-open", "--status", MERGE_GATE="1", REVIEWER_LOGINS=REVIEWER)
        sent = [dict(f.split("=", 1) for f in w[3:] if f != "-f") for w in writes(tmp_path)]
        assert [s["state"] for s in sent] == ["failure"], (order, sent, out)
    # the code pull request approved: the documents one into b1 still holds the head back
    for order in ([7, 8], [8, 7]):
        state = side_branch_state(order)
        state["api"]["repos/o/r/pulls/8/reviews?per_page=100"] = [APPROVED_ON_HEAD]
        merge_check(state, "--all-open", "--status", MERGE_GATE="1", REVIEWER_LOGINS=REVIEWER)
        sent = [dict(f.split("=", 1) for f in w[3:] if f != "-f") for w in writes(tmp_path)]
        assert [s["state"] for s in sent] == ["failure"] and "#7" in sent[0]["description"], (order, sent)
        # the side pull request closed: the one into main alone decides
        state["api"]["repos/o/r/pulls?state=open&per_page=100"] = [{"number": 8, "head": {"sha": HEAD_SHA}}]
        merge_check(state, "--all-open", "--status", MERGE_GATE="1", REVIEWER_LOGINS=REVIEWER)
        assert [w[3:][1] for w in writes(tmp_path)] == ["state=success"]


def test_merge_check_judges_a_retargeted_pull_request_on_its_new_base(merge_check):
    # documents only, into b1: refused; the same pull request retargeted to main, now listing code: judged as code
    state = side_branch_state([7])
    assert "base is not the default branch" in merge_check(state)[1]
    state["api"]["repos/o/r/pulls/7"]["base"]["ref"] = "main"
    state["api"]["repos/o/r/pulls/7/files?per_page=100"] = [{"filename": "docs/note.md"}, {"filename": "src/app.ts"}]
    status, out = merge_check(state)
    assert status == 1 and "has no APPROVED review" in out and "base is not" not in out, out




def test_merge_check_takes_a_pull_request_with_more_files_than_github_lists_for_code(merge_check):
    state = merge_state(["docs/a.md"], checks=["checks"], reviews=())
    assert merge_check(state)[0] == 0
    state["api"]["repos/o/r/pulls/7"]["changed_files"] = 3001          # GitHub listed one of them
    status, out = merge_check(state)
    assert status == 1 and "has no APPROVED review" in out and "backend: no run on the head commit" in out, out
    state["api"]["repos/o/r/pulls/7"]["changed_files"] = 1
    assert merge_check(state)[0] == 0
    # a count that is missing or not a number says nothing about what was left out: code
    for count in (None, "many", "", "1.5", [1], "DELETE"):
        if count == "DELETE":
            del state["api"]["repos/o/r/pulls/7"]["changed_files"]
        else:
            state["api"]["repos/o/r/pulls/7"]["changed_files"] = count
        status, out = merge_check(state)
        assert status == 1 and "backend: no run on the head commit" in out, (count, out)
    state["api"]["repos/o/r/pulls/7"]["changed_files"] = "1"
    assert merge_check(state)[0] == 0
