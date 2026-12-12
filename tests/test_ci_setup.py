import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "skills" / "ci-pipeline" / "scripts" / "ci_setup.py"
ARGS = ["--backend-solution", "backend/App.slnx", "--backend-project", "backend/src/App/App.csproj",
        "--frontend-dir", "web", "--frontend-dist", "web/dist/app"]


def run(repo, *a):
    return subprocess.run([sys.executable, str(TOOL), *a, "--repo", str(repo)], capture_output=True, text=True)


def make_app(repo: Path):
    (repo / "backend/src/App").mkdir(parents=True)
    (repo / "backend/App.slnx").write_text("<Solution/>")
    (repo / "backend/src/App/App.csproj").write_text("<Project/>")
    (repo / "backend/tests/App.Tests").mkdir(parents=True)
    (repo / "backend/tests/App.Tests/App.Tests.csproj").write_text(
        '<Project><ItemGroup><PackageReference Include="Microsoft.NET.Test.Sdk" /></ItemGroup></Project>')
    (repo / "web").mkdir()
    (repo / "web/package.json").write_text(json.dumps({"scripts": {"build": "ng build", "test": "vitest"}}))


def test_install_renders_vendors_and_keeps_existing(tmp_path):
    make_app(tmp_path)
    r = run(tmp_path, "install", *ARGS, "--pm", "bun", "--requirements", "requirements/requirements.json")
    assert r.returncode == 0, r.stderr
    wf = (tmp_path / ".github/workflows/ci.yml").read_text()
    assert "__" not in wf.replace("__PROCESS", "")
    assert "bun install --frozen-lockfile" in wf and "oven-sh/setup-bun" in wf and "bun run test:ci" in wf
    assert "--project new --forbid-only --reporter list,junit --pass-with-no-tests" in wf
    assert "BACKEND_SOLUTION: backend/App.slnx" in wf and "--requirements ${{ github.workspace }}/requirements/" in wf
    for f in ("actions/evidence-gate/action.yml", "skills/contract/scripts/evidence_gate.py",
              "skills/parity-e2e/scripts/parity.py", "VERSION"):
        assert (tmp_path / ".agentic" / f).is_file(), f
    assert (tmp_path / "ci/start-app.sh").stat().st_mode & 0o111
    (tmp_path / "ci/start-app.sh").write_text("#!/bin/sh\necho mine\n")
    run(tmp_path, "install", *ARGS)
    assert (tmp_path / "ci/start-app.sh").read_text() == "#!/bin/sh\necho mine\n"
    assert "bun" in (tmp_path / ".github/workflows/ci.yml").read_text()     # kept without --force


def test_npm_default(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    wf = (tmp_path / ".github/workflows/ci.yml").read_text()
    assert "npm ci" in wf and "setup-bun" not in wf


def test_check_reports_what_is_missing(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    out = run(tmp_path, "check").stdout
    assert "ci/start-app.sh is still the stub" in out and "error:" in out
    assert "App.Tests.csproj: test project without JunitXml.TestLogger" in out
    assert "no test:ci script" in out
    (tmp_path / "ci/start-app.sh").write_text("#!/bin/sh\n")
    (tmp_path / "backend/Directory.Packages.props").write_text('<PackageVersion Include="JunitXml.TestLogger" />')
    pkg = tmp_path / "web/package.json"
    pkg.write_text(json.dumps({"scripts": {"build": "x", "test": "y", "test:ci": "z"}}))
    r = run(tmp_path, "check")
    assert "error:" not in r.stdout, r.stdout
    assert "legacy-up.sh is still the stub" in r.stdout          # a note, not an error
    pkg.write_text(json.dumps({"scripts": {"build": "x", "test:ci": "ng test --output-file=$JUNIT_OUTPUT"}}))
    assert "quote $JUNIT_OUTPUT" in run(tmp_path, "check").stdout
    pkg.write_text(json.dumps({"scripts": {"build": "x", "test:ci": 'ng test --output-file="${JUNIT_OUTPUT:-r.xml}"'}}))
    assert "error:" not in run(tmp_path, "check").stdout


def test_check_flags_placeholders_and_bad_paths(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    wf = tmp_path / ".github/workflows/ci.yml"
    wf.write_text(wf.read_text().replace("backend/App.slnx", "nope/App.slnx") + "\n# __LEFT_OVER__\n")
    out = run(tmp_path, "check").stdout
    assert "BACKEND_SOLUTION=nope/App.slnx does not exist" in out and "__LEFT_OVER__" in out


def test_local_legacy_action_replaces_the_hook(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    (tmp_path / ".github/actions/legacy-up").mkdir(parents=True)
    (tmp_path / ".github/actions/legacy-up/action.yml").write_text("runs: {using: composite, steps: []}")
    assert "legacy-up.sh" not in run(tmp_path, "check").stdout
    assert "hashFiles('.github/actions/legacy-up/action.yml')" in (tmp_path / ".github/workflows/ci.yml").read_text()


def test_install_alone_names_the_missing_skills(tmp_path):
    alone = tmp_path / "skills" / "ci-pipeline"
    shutil.copytree(TOOL.parents[1], alone)
    make_app(tmp_path / "app")
    r = subprocess.run([sys.executable, str(alone / "scripts/ci_setup.py"), "install", *ARGS, "--repo", str(tmp_path / "app")],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "contract, parity-e2e" in r.stderr
    assert not (tmp_path / "app/.github").exists() and not (tmp_path / "app/.agentic").exists()


NODE_ARGS = ["--backend", "node", "--backend-dir", "apps/api", "--frontend-dir", "apps/web", "--frontend-dist", "apps/web/dist"]
CI_SCRIPTS = ("e2e-plan.mjs", "select-pr-specs.mjs", "run-history.mjs", "red-main-issue.mjs", "red-main-report.mjs",
              "time-budget.mjs", "find-culprit.sh", "junit-check.mjs", "test-switch-check.mjs",
              "design-change-check.mjs", "check-exception-approvals.py", "merge-check.mjs")


def test_install_copies_the_pipeline_scripts_keeps_edited_ones_and_force_replaces_them(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    for f in CI_SCRIPTS:
        assert (tmp_path / "ci" / f).is_file(), f
    assert (tmp_path / "ci/switch-allowed.txt").read_text().startswith("#")     # the switch check's allow-list, empty
    assert (tmp_path / "ci/find-culprit.sh").stat().st_mode & 0o111
    (tmp_path / "ci/e2e-plan.mjs").write_text("// mine\n")
    run(tmp_path, "install", *ARGS)
    assert (tmp_path / "ci/e2e-plan.mjs").read_text() == "// mine\n"
    run(tmp_path, "install", *ARGS, "--force")
    assert "E2E_TIERS" in (tmp_path / "ci/e2e-plan.mjs").read_text()


def test_both_variants_carry_the_two_modes_the_alarm_and_the_one_e2e_check(tmp_path):
    for variant, args in (("dotnet", ARGS), ("node", NODE_ARGS)):
        repo = tmp_path / variant
        if variant == "dotnet":
            make_app(repo)
        else:
            for d in ("apps/api", "apps/web"):
                (repo / d).mkdir(parents=True)
        assert run(repo, "install", *args).returncode == 0
        wf = (repo / ".github/workflows/ci.yml").read_text()
        assert "__" not in wf.replace("__PROCESS", ""), variant
        assert "E2E_TIERS: ${{ vars.E2E_TIERS }}" in wf and "node ci/e2e-plan.mjs --gate" in wf
        assert "fromJSON(needs.checks.outputs.shards)" in wf and "--shard ${{ matrix.shard }}/${{ strategy.job-total }}" in wf
        assert "node ci/red-main-issue.mjs check" in wf and "node ci/red-main-issue.mjs alarm" in wf
        assert "issues: write          # the item itself; this job only" in wf
        # the E2E jobs need only the checks job, which plans them: they do not wait for the unit jobs
        for j in ("e2e-smoke", "e2e-full"):
            assert f"  {j}:\n    needs: [checks]\n" in wf, (variant, j)
        # runs on main are never cancelled or queued behind each other
        assert "cancel-in-progress: ${{ github.event_name == 'pull_request' }}" in wf and "github.run_id" in wf
        # the merge gates: the design-change check on every pull request (a step of the checks job), and in the parity job
        # the reviewer's approval of every exception and pending allowance before the comparison that reads them
        design = job_text(wf, "checks").split("- name: the design changes are logged\n")[1]
        assert design.startswith("        if: ${{ github.event_name == 'pull_request' }}\n"), variant
        assert "\n  design-changes:\n" not in wf and "\n  e2e-plan:\n" not in wf and "e2e-plan" not in wf.replace("ci/e2e-plan.mjs", ""), variant
        assert 'node ci/design-change-check.mjs --base "$BASE" --head "$HEAD"' in wf, variant
        assert "REQUIRE_CLASSES: ${{ vars.DESIGN_CLASSES_REQUIRED }}" in wf, variant
        # the gates read the reviewer's logins from the secret alone: a variable can be set by more accounts
        assert wf.count("REVIEWER_LOGINS: ${{ secrets.REVIEWER_LOGINS }}") == 2, variant
        assert "vars.REVIEWER_LOGINS" not in wf, variant
        # the merge rule is judged on GitHub: the gate runs the default branch's script on events that run the default
        # branch's workflow, and a review reaches it only through the workflow that does nothing else
        gate = (repo / ".github/workflows/merge-gate.yml").read_text()
        trigger = (repo / ".github/workflows/merge-gate-trigger.yml").read_text()
        assert "__" not in gate.replace("__PROCESS", "") and "__" not in trigger.replace("__PROCESS", ""), variant
        assert "node ci/merge-check.mjs --all-open --status" in gate and 'MERGE_GATE: "1"' in gate
        assert "workflows: [ci, merge-gate-trigger]" in gate and "pull_request_target" not in gate.split("\non:")[1]
        assert "types: [labeled, unlabeled]" not in trigger                    # a label starts ci.yml, whose end starts the gate
        assert "\n  pull_request:" not in gate and "pull_request_review" not in gate.split("\non:\n")[1], variant
        assert "ref: \"${{ github.event.repository.default_branch }}\"" in gate and "statuses: write" in gate
        assert "REVIEWER_LOGINS: ${{ secrets.REVIEWER_LOGINS }}" in gate and "vars.REVIEWER_LOGINS" not in gate
        assert "pull_request_review:" in trigger and "permissions: {}" in trigger and "ci/" not in trigger
        if shutil.which("actionlint"):
            r = subprocess.run(["actionlint", ".github/workflows/merge-gate.yml", ".github/workflows/merge-gate-trigger.yml"],
                               cwd=repo, capture_output=True, text=True)
            assert r.returncode == 0, (variant, r.stdout)
        parity = job_text(wf, "parity")
        approvals = parity.index('ci/check-exception-approvals.py "$E2E_DIR/e2e/parity-exceptions.yaml" "$E2E_DIR/e2e/pending-allowed.yaml"')
        assert approvals < parity.index("parity.py"), variant
        assert "--exceptions e2e/parity-exceptions.yaml --pending-allowed e2e/pending-allowed.yaml" in parity, variant
        # starting the application has a time limit but is not infrastructure: it migrates and seeds
        assert wf.count('name: "start the app"\n        timeout-minutes: 10') == 2, variant
        assert 'infra: start the app' not in wf, variant
        if shutil.which("actionlint"):
            r = subprocess.run(["actionlint", ".github/workflows/ci.yml"], cwd=repo, capture_output=True, text=True)
            assert r.returncode == 0, (variant, r.stdout)


def test_install_keeps_an_edited_gate_workflow_and_check_flags_a_missing_one(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    gate = tmp_path / ".github/workflows/merge-gate.yml"
    gate.write_text(gate.read_text() + "# mine\n")
    run(tmp_path, "install", *ARGS)
    assert gate.read_text().endswith("# mine\n")
    run(tmp_path, "install", *ARGS, "--force")
    assert not gate.read_text().endswith("# mine\n")
    (tmp_path / ".github/workflows/merge-gate-trigger.yml").unlink()
    assert "merge-gate-trigger.yml missing: run install" in run(tmp_path, "check").stdout
    (tmp_path / "ci/merge-check.mjs").unlink()
    assert "merge-gate.yml runs ci/merge-check.mjs, which does not exist" in run(tmp_path, "check").stdout


def test_check_flags_a_pipeline_script_the_workflow_runs_that_is_missing(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    (tmp_path / "ci/select-pr-specs.mjs").unlink()
    assert "ci.yml runs ci/select-pr-specs.mjs, which does not exist" in run(tmp_path, "check").stdout
    (tmp_path / "ci/check-exception-approvals.py").unlink()
    assert "ci.yml runs ci/check-exception-approvals.py, which does not exist" in run(tmp_path, "check").stdout


def test_both_workflow_templates_fail_a_whole_suite_that_has_no_tests_though_an_empty_shard_passes():
    for name in ("ci.yml", "ci-node.yml"):
        wf = (ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text()
        full = wf.split("\n  e2e-full:\n")[1].split("\n  e2e:\n")[0]
        assert "--pass-with-no-tests --shard" in full, name                 # an empty shard still passes
        count, shards = full.index("- name: the suite has tests"), full.index("--pass-with-no-tests --shard")
        assert count < shards, name                                         # counted before the shards run
        step = full[count:shards]
        assert "if: ${{ matrix.shard == 1 }}" in step, name                  # once per run
        assert 'npx playwright test --project new --list > "$RUNNER_TEMP/suite-list.txt" ||' in step and "--pass-with-no-tests" not in step.split("run: |")[1].split("working-directory")[0], name
        assert "grep -Eq '^Total: [1-9][0-9]* tests? in '" in step and step.count("exit 1") == 2, name


def job_text(wf: str, name: str) -> str:
    """One job of a workflow template, from its key to the next job's key."""
    rest = wf[wf.index(f"\n  {name}:\n") + 1:]
    m = re.search(r"\n  [\w-]+:\n", rest)
    return rest[:m.start()] if m else rest


def test_both_templates_check_every_report():
    for name in ("ci.yml", "ci-node.yml"):
        wf = (ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text()
        for job, check in (("backend", "node ci/junit-check.mjs reports/backend/"),
                           ("frontend", "node ci/junit-check.mjs reports/frontend/junit.xml"),
                           ("e2e-smoke", "node ci/junit-check.mjs reports/e2e/junit.xml"),
                           ("e2e-full", "node ci/junit-check.mjs --allow-empty reports/e2e-full/new-${{ matrix.shard }}.xml"),
                           ("e2e-full", "node ci/junit-check.mjs reports/e2e-full/checks.xml"),
                           ("parity-legacy", "node ci/junit-check.mjs --allow-empty reports/parity/legacy-${{ matrix.shard }}.xml")):
            text = job_text(wf, job)
            assert check in text, (name, job, check)
        # the accessibility scan writes a report, refuses .only, and is checked without --allow-empty
        full = job_text(wf, "e2e-full")
        scan = full[full.index("- name: accessibility scan"):]
        assert "playwright.checks.config.ts --forbid-only --reporter list,junit" in scan, name
        assert 'PLAYWRIGHT_JUNIT_OUTPUT_FILE: "${{ github.workspace }}/reports/e2e-full/checks.xml"' in scan, name
        # every report a test step writes is checked: no JUnit output without a check of it
        for out in ("reports/backend/", "reports/frontend/junit.xml", "reports/e2e/junit.xml", "reports/e2e-full/new-", "reports/parity/legacy-"):
            assert f"junit-check.mjs {out}" in wf or f"junit-check.mjs --allow-empty {out}" in wf, (name, out)
        # the plan job reads every test file for a test switched off, so it checks out the whole tree
        plan = job_text(wf, "checks")
        assert "node ci/test-switch-check.mjs" in plan and "sparse-checkout" not in plan, name


def test_both_templates_raise_the_alarm_on_any_failed_job_on_main():
    for name in ("ci.yml", "ci-node.yml"):
        alarm = job_text((ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text(), "main-red")
        needs = alarm.split("needs: [")[1].split("]")[0].split(", ")
        assert {"backend", "frontend", "e2e-full", "checks", "parity-legacy", "parity"} <= set(needs), (name, needs)
        cond = alarm.split("if:")[1].split("\n")[0]
        assert "contains(needs.*.result, 'failure')" in cond and "!cancelled()" in cond, name
        # a job that timed out may report `cancelled` though the run was not cancelled: red, not nothing
        assert "contains(needs.*.result, 'cancelled')" in cond, name
        # green needs the legacy job and the comparison passed or skipped (they run only when the plan says so)
        for job in ("parity-legacy", "parity"):
            assert f"""contains(fromJSON('["success", "skipped"]'), needs.{job}.result)""" in cond, (name, job)
        red = "(contains(needs.*.result, 'failure') || contains(needs.*.result, 'cancelled'))"
        assert red in cond and f"SUITE: ${{{{ {red} && 'failure' || 'success' }}}}" in alarm, name


def github_if(cond: str, *, event="push", ref="refs/heads/main", tiers="on", results=None, outputs=None, cancelled=False):
    """Evaluate a job's `if:` (the subset the templates use) for one run: the results and outputs of the jobs it needs."""
    import json as _json
    results = results or {}
    outputs = outputs or {}
    expr = cond.strip().removeprefix("${{").removesuffix("}}")
    for a, b in ((r"needs\.\*\.result", "ALL"), (r"needs\.([\w-]+)\.outputs\.([\w-]+)", r"OUT('\1', '\2')"),
                 (r"needs\.([\w-]+)\.result", r"RES('\1')"), (r"vars\.(\w+)", r"VAR('\1')"),
                 (r"github\.event\.repository\.default_branch", "'main'"), (r"github\.event_name", "EVENT"), (r"github\.ref\b", "REF"),
                 (r"&&", " and "), (r"\|\|", " or "), (r"!(?!=)", " not "), (r"\bfromJSON\(", "_json.loads("), (r"\bformat\(", "FMT(")):
        expr = re.sub(a, b, expr)
    env = {"ALL": list(results.values()), "OUT": lambda j, k: outputs.get(j, {}).get(k, ""), "RES": lambda j: results.get(j, ""),
           "VAR": lambda k: tiers if k == "E2E_TIERS" else "", "EVENT": event, "REF": ref, "_json": _json,
           "FMT": lambda f, *a: f.format(*a), "contains": lambda a, b: b in a, "cancelled": lambda: cancelled}
    return eval(expr, env)


def test_both_templates_raise_the_alarm_when_the_plan_job_itself_fails_on_main():
    needs = ("checks", "backend", "frontend", "e2e-full", "parity-legacy", "parity")
    plan_failed = {j: ("failure" if j == "checks" else "skipped") for j in needs}
    green = {j: ("skipped" if j.startswith("parity") else "success") for j in needs}
    for name in ("ci.yml", "ci-node.yml"):
        alarm = job_text((ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text(), "main-red")
        cond = alarm.split("if:")[1].split("\n")[0]
        # the plan job failed: its outputs are empty, and the alarm still runs on a push to main with tiers on
        assert github_if(cond, results=plan_failed), name
        assert github_if(cond, results={**plan_failed, "checks": "cancelled"}), name
        assert not github_if(cond, results=plan_failed, tiers=""), name
        assert not github_if(cond, results=plan_failed, event="pull_request", ref="refs/pull/3/merge"), name
        assert not github_if(cond, results=plan_failed, cancelled=True), name
        # as before: the plan's word decides when the plan ran
        assert github_if(cond, results={**green, "backend": "failure"}, outputs={"checks": {"main-red": "true"}}), name
        assert github_if(cond, results=green, outputs={"checks": {"main-red": "true"}}), name
        assert not github_if(cond, results=green, outputs={"checks": {"main-red": "false"}}), name
        assert "vars.E2E_TIERS == 'on'" in cond, name

def load_ci_setup():
    import importlib.util
    spec = importlib.util.spec_from_file_location("ci_setup", TOOL)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


RUN_URL = "https://github.com/o/app/actions/runs/{}"


def check_proofs(repo, **env):
    """`check --step-proofs` with the environment given (GITHUB_REPOSITORY unset unless named)."""
    base = {k: v for k, v in os.environ.items() if k != "GITHUB_REPOSITORY"}
    return subprocess.run([sys.executable, str(TOOL), "check", "--step-proofs", "docs/ci-step-proofs.md", "--repo", str(repo)],
                          capture_output=True, text=True, env=base | env)


def test_check_takes_a_step_proof_only_from_a_run_of_this_repository_and_each_run_for_one_step(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    steps = load_ci_setup().proof_steps((tmp_path / ".github/workflows/ci.yml").read_text())
    proofs = tmp_path / "docs/ci-step-proofs.md"
    proofs.parent.mkdir()

    def write(url):
        proofs.write_text("| Job | Step | Break | Red run |\n|---|---|---|---|\n" + "".join(
            f"| {j} | `{s.replace('|', chr(92) + '|')}` | broke it | [run]({url(i)}) |\n" for i, (j, s) in enumerate(steps)))

    def problems(**env):
        return [l for l in check_proofs(tmp_path, **env).stdout.splitlines() if l.startswith("error:") and "ci-step-proofs" in l]

    write(lambda i: f"https://github.com/o/app/actions/runs/{100 + i}")
    assert problems(GITHUB_REPOSITORY="o/app") == []
    # a run of another repository proves nothing here
    bad = problems(GITHUB_REPOSITORY="o/other")
    assert len(bad) == len(steps) and all("a run of o/app, not of o/other" in l for l in bad), bad[:2]
    # one red run cannot prove two steps
    write(lambda i: "https://github.com/o/app/actions/runs/1")
    bad = problems(GITHUB_REPOSITORY="o/app")
    assert len(bad) == len(steps) - 1 and all("run 1 is already the proof of" in l for l in bad), bad[:2]
    # one push that breaks several jobs: each job's URL proves its own step, once
    jobs = sorted({j for j, _ in steps})
    write(lambda i: f"https://github.com/o/app/actions/runs/1/job/{jobs.index(steps[i][0])}")
    bad = problems(GITHUB_REPOSITORY="o/app")
    assert len(bad) == len(steps) - len(jobs) and all("is already the proof of" in l for l in bad), bad[:2]
    first = {j: next(i for i, (k, _) in enumerate(steps) if k == j) for j in jobs}
    write(lambda i: f"https://github.com/o/app/actions/runs/1/job/{i}" if first[steps[i][0]] == i else f"https://github.com/o/app/actions/runs/{100 + i}")
    assert problems(GITHUB_REPOSITORY="o/app") == []                        # one push: the first step of each job
    write(lambda i: f"https://github.com/o/app/actions/runs/1" + ("" if i == 0 else f"/job/{i}"))
    assert len(problems(GITHUB_REPOSITORY="o/app")) == len(steps) - 1      # the whole run cited, then one of its jobs
    # no GITHUB_REPOSITORY: the origin remote names the repository; neither: the check cannot be made
    write(lambda i: f"https://github.com/o/app/actions/runs/{100 + i}")
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    assert any("cannot tell which repository" in l for l in check_proofs(tmp_path).stdout.splitlines())
    subprocess.run(["git", "-C", str(tmp_path), "remote", "add", "origin", "git@github.com:o/app.git"], check=True)
    assert problems() == []
    subprocess.run(["git", "-C", str(tmp_path), "remote", "set-url", "origin", "https://github.com/o/other.git"], check=True)
    assert len(problems()) == len(steps)


PROOF_WORKFLOW = """
jobs:
  a:
    runs-on: x
    steps:
      - name: one
        run: echo 1
      - name: two
        run: echo 2
  b:
    runs-on: x
    steps:
      - name: three
        run: echo 3
"""


def test_step_proofs_read_a_run_id_as_a_number_anchor_the_url_and_take_one_step_per_job_of_a_run(tmp_path):
    """Cases of an independent re-check: (label, the three URLs for a.one, a.two, b.three, whether they pass)."""
    cs = load_ci_setup()
    r = "https://github.com/o/r/actions/runs/"
    cases = [
        ("distinct runs", (r + "1", r + "2", r + "3"), True),
        ("leading zeros are one run", (r + "1", r + "01", r + "001"), False),
        ("one run for all", (r + "1", r + "1", r + "1"), False),
        ("two steps of one job from one run, by job URLs", (r + "1/job/5", r + "1/job/6", r + "1/job/7"), False),
        ("one step per job from one run", (r + "1/job/5", r + "2", r + "1/job/7"), True),
        ("one job id for steps of two jobs", (r + "1/job/5", r + "2", r + "1/job/5"), False),
        ("the whole run, then a job of it", (r + "1", r + "2", r + "1/job/9"), False),
        ("a job, then the whole run", (r + "1/job/9", r + "2", r + "1"), False),
        ("trailing text after the id", (r + "1abc", r + "2?x", r + "3#y"), False),
        ("embedded in another URL", ("https://other.example/?u=" + r + "1", r + "2", r + "3"), False),
        ("another host", ("https://github.com.other.example/o/r/actions/runs/1", r + "2", r + "3"), False),
        ("another repository", ("https://github.com/o/r-fork/actions/runs/1", r + "2", r + "3"), False),
        ("a markdown link", ("[run](" + r + "1)", "<" + r + "2>", r + "3/attempts/2"), True),
        ("the same job id under three runs", (r + "1/job/5", r + "2/job/5", r + "3/job/5"), True),
    ]
    p = tmp_path / "p.md"
    failed = []
    for label, urls, want in cases:
        p.write_text("| job | step | break | run |\n|---|---|---|---|\n" + "".join(
            f"| {j} | {s} | x | {u} |\n" for (j, s), u in zip((("a", "one"), ("a", "two"), ("b", "three")), urls)))
        errs = cs.step_proof_problems(PROOF_WORKFLOW, p, "p.md", "o/r")
        if (not errs) != want:
            failed.append((label, errs))
    assert failed == []


def test_the_repository_is_read_only_from_a_github_remote():
    cs = load_ci_setup()
    for remote, want in (("git@github.com:o/r.git", "o/r"), ("https://github.com/o/r", "o/r"), ("https://tok@github.com/o/r.git/", "o/r"),
                         ("ssh://git@github.com/o/r", "o/r"), ("https://github.example/o/r.git", None),
                         ("https://notgithub.com/o/r.git", None), ("https://example.com/github.com/o/r", None)):
        m = cs.REMOTE.search(remote)
        assert (m.group(1) if m else None) == want, remote


def test_check_flags_a_step_with_no_proof(tmp_path):
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    steps = load_ci_setup().proof_steps((tmp_path / ".github/workflows/ci.yml").read_text())
    jobs = {j for j, _ in steps}
    assert {"backend", "frontend", "checks", "e2e-smoke", "e2e-full", "parity-legacy", "parity", "deploy"} <= jobs, jobs
    labels = [s for _, s in steps]
    assert 'dotnet restore "$BACKEND_SOLUTION"' in labels and "the suite has tests" in labels and "start the app" in labels
    assert not any(s.startswith("infra:") for s in labels)                       # the environment's steps are not the code's
    assert not any("Infrastructure failure" in s or "infrastructure::" in s for s in labels)   # a report of a failure cannot fail
    assert not any("time-budget" in s or s.endswith("|| true") for s in labels)    # nor can a step that reports by design
    proofs = tmp_path / "docs/ci-step-proofs.md"
    proofs.parent.mkdir()

    def write(rows):
        proofs.write_text("# CI step proofs\n\n| Job | Step | Break | Red run |\n|---|---|---|---|\n" + "".join(
            f"| {j} | `{s.replace('|', chr(92) + '|')}` | broke it | [run]({url}) |\n" for j, s, url in rows))

    def problems(**env):
        out = check_proofs(tmp_path, **({"GITHUB_REPOSITORY": "o/app"} | env)).stdout
        return [l for l in out.splitlines() if "ci-step-proofs" in l and l.startswith("error:")]

    assert any("missing" in l for l in problems())                                # no file: every step is unproven
    write([(j, s, RUN_URL.format(i)) for i, (j, s) in enumerate(steps)])
    assert problems() == []
    write([(j, s, RUN_URL.format(i)) for i, (j, s) in enumerate(steps) if (j, s) != ("backend", 'dotnet restore "$BACKEND_SOLUTION"')])
    assert problems() == ['error: docs/ci-step-proofs.md: job backend, step `dotnet restore "$BACKEND_SOLUTION"`: no proof that it can fail '
                          '(a row: job, step, the break made, the URL of the red run)']
    write([(j, s, RUN_URL.format(i) if j != "frontend" else "a red run") for i, (j, s) in enumerate(steps)])
    assert problems() and all("frontend" in l and "URL" in l for l in problems())
    # without the option the check is as before
    assert "ci-step-proofs" not in run(tmp_path, "check").stdout


def test_gate_workflows_filter_what_starts_them():
    wf = ROOT / "skills/ci-pipeline/templates/workflows"
    gate, trigger = (wf / "merge-gate.yml").read_text(), (wf / "merge-gate-trigger.yml").read_text()
    cond = job_text(gate, "merge-gate").split("if:")[1].split("\n")[0]
    # a pipeline run that a newer one replaced starts nothing; a run of a push to main does: the red-main item is opened
    # and closed with the workflow's own token, whose events start no workflow, so main going red or green arrives here
    assert "github.event.workflow_run.conclusion != 'cancelled'" in cond and "github.event.workflow_run.event" not in cond
    assert "startsWith(github.event.issue.title, 'BROKEN: main is red')" in cond
    assert "cancel-in-progress: false" in gate and "group: merge-gate\n" in gate        # one serial group, never cancelled
    # labels start ci.yml, whose end starts the gate: the trigger listens to reviews only, and not to plain comments
    on = trigger.split("\non:\n")[1].split("\npermissions:")[0]
    assert "pull_request_review:" in on and "pull_request:" not in on.replace("pull_request_review:", "")
    assert "if: ${{ github.event.action == 'dismissed' || github.event.review.state != 'commented' }}" in job_text(trigger, "review-arrived")


def test_document_pull_requests_run_the_checks_job_alone():
    for name in ("ci.yml", "ci-node.yml"):
        wf = (ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text()
        checks = job_text(wf, "checks")
        assert "if:" not in checks.split("steps:")[0], name                              # it always runs: the design lives in docs/
        assert "code: ${{ steps.plan.outputs.code }}" in checks and "fetch-depth: 0" in checks, name
        for job in ("backend", "frontend", "e2e-smoke", "e2e-full", "e2e", "evidence-gate"):
            head = job_text(wf, job).split("steps:")[0]
            assert "checks" in head.split("needs:")[1].split("\n")[0], (name, job)
            assert "needs.checks.outputs.code == 'true'" in head.split("if:")[1].split("\n")[0], (name, job)
        # the spec selection still reads only the paths that exist
        assert """select(.status != "removed") | .filename""" in checks, name


def test_the_pipeline_and_the_merge_gate_agree_on_legacy_every_pr(tmp_path):
    line = '  # LEGACY_EVERY_PR: "on"'
    for name in ("ci.yml", "ci-node.yml", "merge-gate.yml"):
        assert line in (ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text(), name
    make_app(tmp_path)
    run(tmp_path, "install", *ARGS)
    wf, gate = tmp_path / ".github/workflows/ci.yml", tmp_path / ".github/workflows/merge-gate.yml"
    assert "LEGACY_EVERY_PR" not in run(tmp_path, "check").stdout
    wf.write_text(wf.read_text().replace(line, line.replace("# ", "")))          # the pipeline runs legacy on every event...
    out = run(tmp_path, "check").stdout
    assert "error: LEGACY_EVERY_PR is on in ci.yml and off in merge-gate.yml" in out, out
    gate.write_text(gate.read_text().replace(line, line.replace("# ", "")))      # ...and the rule asks for it on every pull request
    assert "LEGACY_EVERY_PR" not in run(tmp_path, "check").stdout


def test_an_edit_of_the_title_or_description_does_not_rerun_the_pipeline():
    # A retarget is also `edited`; leaving it out fails closed: a pull request into another branch than the default is
    # refused by the merge rule, and after a retarget to the default branch its old failure stays until a push or a
    # label runs the pipeline again (the skill says so).
    for name in ("ci.yml", "ci-node.yml"):
        wf = (ROOT / "skills/ci-pipeline/templates/workflows" / name).read_text()
        types = wf.split("\n  pull_request:\n")[1].split("types: [")[1].split("]")[0].split(", ")
        assert "edited" not in types and {"opened", "synchronize", "labeled", "unlabeled"} <= set(types), (name, types)
    skill = (ROOT / "skills/ci-pipeline/SKILL.md").read_text()
    assert "after retargeting a pull request, push or relabel" in " ".join(skill.split()).lower()
