#!/usr/bin/env python3
"""Install the CI/CD pipeline into an application repository, and check it (see ../SKILL.md).

  ci_setup.py install [--backend dotnet|node] --backend-solution PATH --backend-project PATH   (dotnet)
                      | --backend node --backend-dir DIR                                    (node)
                      --frontend-dir DIR --frontend-dist DIR
                      [--pm npm|bun] [--e2e-dir .] [--requirements PATH] [--dotnet-version 10.0.x]
                      [--node-version 22] [--repo .] [--force]
  ci_setup.py check [--repo .] [--step-proofs docs/ci-step-proofs.md]

install renders .github/workflows/ci.yml (kept if it exists, unless --force), copies the ci/ hook stubs that
don't exist yet and the ci/ pipeline scripts (the E2E plan, pull-request selection, the red-main item and report,
the time budget, the culprit search, the report check and the switched-off-test check, and the merge gates: the design-change check, the approval check for exceptions
and pending allowances, the merge check; kept if they exist, unless --force), the switch check's allow-list
ci/switch-allowed.txt (empty; kept if it exists, even with --force), and vendors this plugin's evidence gate
and parity tools into .agentic/ with the process version, so CI needs no access to the plugin repository and every
run is pinned to one process version. Re-run install to refresh .agentic/ after upgrading the plugin.

check fails when placeholders or hook stubs remain, ci.yml and merge-gate.yml disagree on LEGACY_EVERY_PR, a path or a ci/ script the workflow names doesn't exist, test
projects lack the JUnit logger, the frontend has no test:ci script (or leaves $JUNIT_OUTPUT unquoted), or actionlint (when installed) reports problems.
With --step-proofs FILE it also fails while a `run:` step of ci.yml has no row in FILE showing that the step can fail:
a Markdown table row `| job | step | the break made | URL of the red run |`, the step named by its `name:` or, without
one, by the first line of its command. The run must be a run of this repository (GITHUB_REPOSITORY, else the `origin`
remote; the URL alone in its cell, not inside another URL), and each run proves one step only (run ids read as
numbers; a URL naming the job, .../runs/<id>/job/<job id>, proves one step per job of ci.yml);
runs are not looked up on GitHub. Steps named `infra: …` (the environment, not the code), steps that run only
after a failure (`if: failure() …`, which report it) and steps that cannot fail by design (a command ending in `|| true`,
the time budget, which reports and never fails) need no row.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
PLUGIN = SKILL.parents[1]
TEMPLATES = SKILL / "templates"
VENDOR = {  # plugin path -> path under .agentic/ (keeps the action's relative path to the gate script)
    "actions/evidence-gate/action.yml": "actions/evidence-gate/action.yml",
    "skills/contract/scripts/evidence_gate.py": "skills/contract/scripts/evidence_gate.py",
    "skills/parity-e2e/scripts/parity.py": "skills/parity-e2e/scripts/parity.py",
}
HOOKS = ("start-app.sh", "legacy-up.sh", "deploy.sh")
# Node back end: no deploy job (nothing is deployed); db hooks give the app its database server.
NODE_HOOKS = ("start-app.sh", "legacy-up.sh", "db-up.sh", "wait-db.sh")
# Pipeline scripts (templates/ci/): the plan of E2E jobs, the pull request's tests, the red-main item and report, the
# time budget, the culprit search, the report check (a skipped, inverted, empty or missing JUnit report fails its job),
# the check for tests switched off in the source, and the merge gates (the design-change check, the approval check for
# exceptions and pending allowances, the merge check). Both variants; the workflow runs them with the runner's own node (the approval
# check with uv).
CI_SCRIPTS = ("e2e-plan.mjs", "select-pr-specs.mjs", "run-history.mjs", "red-main-issue.mjs", "red-main-report.mjs",
              "time-budget.mjs", "find-culprit.sh", "junit-check.mjs", "test-switch-check.mjs",
              "design-change-check.mjs", "check-exception-approvals.py", "merge-check.mjs")
# The switch check's allow-list (reviewed false refusals), shipped empty: a reviewed list, not a gate (ci/merge-check.mjs).
REVIEWED_LISTS = ("switch-allowed.txt",)
# The merge rule on GitHub, both variants: merge-gate.yml sets the status `merge-gate` that main requires, and
# merge-gate-trigger.yml starts it when a review arrives.
GATE_WORKFLOWS = ("merge-gate.yml", "merge-gate-trigger.yml")
NON_PATH_ENV = {"DOTNET_NOLOGO", "DB_PASSWORD", "DATABASE_URL", "LEGACY_MEMBER_PASSWORD"}
STUB = "is still the template stub"
PM = {"npm": ("npm ci", "npm run"), "bun": ("bun install --frozen-lockfile", "bun run")}


def process_version() -> str:
    version = json.loads((PLUGIN / ".claude-plugin" / "plugin.json").read_text())["version"]
    r = subprocess.run(["git", "-C", str(PLUGIN), "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    dirty = subprocess.run(["git", "-C", str(PLUGIN), "status", "--porcelain"], capture_output=True, text=True)
    sha = r.stdout.strip() + ("-dirty" if dirty.stdout.strip() else "") if r.returncode == 0 else "unknown"
    return f"{version}+{sha}"


def render(a, version: str, template: str = "") -> str:
    install, run = PM[a.pm]
    bun = "      - uses: oven-sh/setup-bun@v2\n" if a.pm == "bun" else ""
    subs = {
        "__PROCESS_VERSION__": version, "__BACKEND_SOLUTION__": a.backend_solution or "",
        "__BACKEND_PROJECT__": a.backend_project or "", "__BACKEND_DIR__": a.backend_dir or "",
        "__FRONTEND_DIR__": a.frontend_dir,
        "__FRONTEND_DIST__": a.frontend_dist, "__E2E_DIR__": a.e2e_dir,
        "__DOTNET_VERSION__": a.dotnet_version, "__NODE_VERSION__": a.node_version,
        "__SETUP_BUN__": bun, "__PM_INSTALL__": install, "__PM_RUN__": run,
        "__PARITY_REQUIREMENTS__": f"--requirements ${{{{ github.workspace }}}}/{a.requirements}" if a.requirements else "",
    }
    text = (TEMPLATES / "workflows" / (template or ("ci-node.yml" if a.backend == "node" else "ci.yml"))).read_text()
    for k, v in subs.items():
        text = text.replace(k, v)
    return text


def cmd_install(a) -> int:
    repo = Path(a.repo)
    version = process_version()
    wf = repo / ".github" / "workflows" / "ci.yml"
    if wf.exists() and not a.force:
        print(f"exists, kept: {wf} (--force to replace)")
    else:
        wf.parent.mkdir(parents=True, exist_ok=True)
        wf.write_text(render(a, version))
        print(f"wrote {wf}")
    for name in GATE_WORKFLOWS:
        dst = wf.parent / name
        if dst.exists() and not a.force:
            print(f"exists, kept: {dst} (--force to replace)")
            continue
        dst.write_text(render(a, version, name))
        print(f"wrote {dst}")
    for h in (NODE_HOOKS if a.backend == "node" else HOOKS):
        dst = repo / "ci" / h
        if dst.exists():
            print(f"exists, kept: {dst}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(TEMPLATES / "hooks" / h, dst)
        print(f"wrote {dst} (stub: fill it in)")
    for name in CI_SCRIPTS:
        dst = repo / "ci" / name
        if dst.exists() and not a.force:
            print(f"exists, kept: {dst} (--force to replace)")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(TEMPLATES / "ci" / name, dst)
        print(f"wrote {dst}")
    for name in REVIEWED_LISTS:  # kept if it exists, even with --force: its entries are the project's
        dst = repo / "ci" / name
        if dst.exists():
            print(f"exists, kept: {dst}")
            continue
        shutil.copy2(TEMPLATES / "ci" / name, dst)
        print(f"wrote {dst}")
    vend = repo / ".agentic"
    for src, dst in VENDOR.items():
        (vend / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(PLUGIN / src, vend / dst)
    (vend / "VERSION").write_text(version + "\n")
    print(f"vendored tools into {vend} at {version}")
    return 0


def workflow_paths(text: str) -> dict[str, str]:
    env = re.search(r"^env:\n((?:  .+\n)+)", text, re.M)
    pairs = re.findall(r"^  (\w+): (.+)$", env.group(1), re.M) if env else []
    return {k: v.strip().strip('"') for k, v in pairs if k not in NON_PATH_ENV and not k.endswith(('_PASSWORD', '_URL'))}


def proof_steps(text: str) -> list[tuple[str, str]]:
    """The `run:` steps of a workflow that must be shown to fail once: (job, step), the step named by its `name:` or by the
    first line of its command, without a trailing shell comment. Read line by line (no YAML library: this script runs on
    the standard library). Leaves out steps named `infra: …`, steps that run only after a failure, and steps that cannot
    fail by design (`|| true`, ci/time-budget.mjs)."""
    lines = text.splitlines()
    out, job, i = [], None, 0
    in_jobs = False
    while i < len(lines):
        line = lines[i]
        if re.match(r"^jobs:\s*$", line):
            in_jobs = True
        elif in_jobs and (m := re.match(r"^  ([\w-]+):\s*$", line)):
            job = m.group(1)
        elif in_jobs and job and (m := re.match(r"^(\s+)- (.*)$", line)) and len(m.group(1)) > 4:
            indent = len(m.group(1))
            body = [" " * (indent + 2) + m.group(2)]
            i += 1
            while i < len(lines) and (not lines[i].strip() or len(lines[i]) - len(lines[i].lstrip()) > indent):
                body.append(lines[i])
                i += 1
            keys = {}
            for j, b in enumerate(body):
                km = re.match(rf"^ {{{indent + 2}}}([\w-]+):\s?(.*)$", b)
                if not km:
                    continue
                key, val = km.group(1), km.group(2).strip()
                if val in ("|", ">", "|-", ">-", "|+", ">+"):
                    block = [x.strip() for x in body[j + 1:] if x.strip() and len(x) - len(x.lstrip()) > indent + 2]
                    val = block[0] if block else ""
                elif not val.startswith(("'", '"')):
                    val = re.sub(r"\s+#.*$", "", val)
                keys[key] = val
            name = keys.get("name", "").strip().strip("'\"")
            cond = keys.get("if", "").replace("${{", "").strip()
            command = "\n".join(body)
            never_fails = re.search(r"\|\|\s*true\s*$", keys.get("run", "")) or "ci/time-budget.mjs" in command
            if "run" in keys and not name.startswith("infra:") and not cond.startswith("failure()") and not never_fails:
                label = name or re.sub(r"\s+#.*$", "", keys["run"]).strip()
                out.append((job, " ".join(label.split())))
            continue
        i += 1
    return out


# A run's URL standing alone in its cell (or as a Markdown link or <…>): not inside another URL, not followed by more.
PROOF_URL = re.compile(r"(?:^|(?<=[\s(<]))https://github\.com/([\w.-]+/[\w.-]+)/actions/runs/(\d+)(?:/job/(\d+)|/attempts/\d+)?/?(?=$|[\s)>])")
# The `origin` remote on GitHub itself: https (with or without credentials), ssh or scp-like.
REMOTE = re.compile(r"^(?:https://(?:[^@/\s]+@)?github\.com/|ssh://git@github\.com/|git@github\.com:)([\w.-]+/[\w.-]+?)(?:\.git)?/?$")


def this_repository(repo: Path) -> str | None:
    """owner/repository of the checkout: GITHUB_REPOSITORY, else the `origin` remote on GitHub; None when neither says."""
    if os.environ.get("GITHUB_REPOSITORY", "").strip():
        return os.environ["GITHUB_REPOSITORY"].strip()
    r = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"], capture_output=True, text=True)
    m = REMOTE.search(r.stdout.strip()) if r.returncode == 0 else None
    return m.group(1) if m else None


def step_proof_problems(workflow: str, proofs: Path, shown: str, repository: str | None = None) -> list[str]:
    """Why the proof file does not show every step of the workflow failing once (empty when it does). A proof is a red
    run of `repository` (owner/repository), and each run proves one step. Runs are not looked up on GitHub."""
    if not proofs.is_file():
        return [f"{shown} missing: break each step of ci.yml once and record the red run (the ci-pipeline skill, install step 5)"]
    if not repository:
        return [f"{shown}: cannot tell which repository the red runs must belong to: set GITHUB_REPOSITORY to owner/repository, "
                "or add the GitHub remote `origin`"]
    rows = {}
    for line in proofs.read_text().splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", line.strip().strip("|"))]
        if len(cells) < 4 or set("".join(cells[:2])) <= set("-: ") or cells[0].lower() == "job":
            continue
        job, step = cells[0].strip("`"), " ".join(cells[1].strip("`").replace("\\|", "|").split())
        rows[(job, step)] = (cells[2], " ".join(cells[3:]))
    errs, used = [], {}
    for job, step in proof_steps(workflow):
        row = rows.get((job, step))
        url = PROOF_URL.search(row[1]) if row else None
        if row is None:
            errs.append(f"{shown}: job {job}, step `{step}`: no proof that it can fail (a row: job, step, the break made, the URL of the red run)")
        elif not row[0] or not url:
            errs.append(f"{shown}: job {job}, step `{step}`: the row needs the break made and the URL of the red run (https://github.com/<owner>/<repo>/actions/runs/<id>)")
        elif url.group(1).lower() != repository.lower():
            errs.append(f"{shown}: job {job}, step `{step}`: the red run is a run of {url.group(1)}, not of {repository}")
        else:
            # A job stops at its first failed step, so a job of a run proves one step. A URL that names the job
            # (…/runs/<id>/job/<job id>) lets one push prove one step in each of several pipeline jobs (keyed on the
            # step's job in ci.yml, not on the id in the URL); a URL of the whole run proves one step, and no other row
            # may cite that run. Run ids are numbers: runs/1 and runs/001 are one run.
            run_id, job_id = int(url.group(2)), url.group(3) and int(url.group(3))
            if job_id is None:
                clash = next((v for (r, _), v in used.items() if r == run_id), None)
            else:
                clash = used.get((run_id, None)) or used.get((run_id, ("id", job_id))) or used.get((run_id, ("job", job)))
            if clash:
                errs.append(f"{shown}: job {job}, step `{step}`: run {run_id}{f' job {job_id}' if job_id is not None else ''} is already the proof "
                            f"of {clash}: each step needs its own red run (or the URL of the job that went red, one step per job)")
            else:
                label = f"job {job}, step `{step}`"
                if job_id is None:
                    used[(run_id, None)] = label
                else:
                    used[(run_id, ("id", job_id))] = used[(run_id, ("job", job))] = label
    return errs


def legacy_every_pr(text: str) -> bool:
    """Whether a workflow's env sets LEGACY_EVERY_PR to `on` (a commented-out line does not)."""
    m = re.search(r"""^  LEGACY_EVERY_PR:\s*["']?([^"'\s#]*)""", text, re.M)
    return bool(m) and m.group(1) == "on"


def cmd_check(a) -> int:
    repo = Path(a.repo)
    errs, notes = [], []
    wf = repo / ".github" / "workflows" / "ci.yml"
    if not wf.is_file():
        errs.append(f"{wf} missing: run install")
    else:
        text = wf.read_text()
        left = sorted(set(re.findall(r"__[A-Z_]+__", text)))
        if left:
            errs.append(f"ci.yml: placeholders left: {', '.join(left)}")
        for k, v in workflow_paths(text).items():
            # only path-valued settings (…_DIR, …_DIST, …_SOLUTION, …_PROJECT) must exist; other env values are data
            if not re.search(r"_(DIR|DIST|SOLUTION|PROJECT)$", k):
                continue
            if not (repo / v).exists() and k != "FRONTEND_DIST":
                errs.append(f"ci.yml: {k}={v} does not exist")
        for script in sorted(set(re.findall(r"\bci/[\w.-]+\.(?:mjs|sh|py)\b", text)) - {f"ci/{h}" for h in HOOKS + NODE_HOOKS}):
            if not (repo / script).is_file():
                errs.append(f"ci.yml runs {script}, which does not exist: run install")
    for name in GATE_WORKFLOWS:
        gw = wf.parent / name
        if not gw.is_file():
            errs.append(f"{gw} missing: run install (main requires the status it sets)")
            continue
        left = sorted(set(re.findall(r"__[A-Z_]+__", gw.read_text())))
        if left:
            errs.append(f"{name}: placeholders left: {', '.join(left)}")
        for script in sorted(set(re.findall(r"\bci/[\w.-]+\.(?:mjs|sh|py)\b", gw.read_text()))):
            if not (repo / script).is_file():
                errs.append(f"{name} runs {script}, which does not exist: run install")
    for h in (NODE_HOOKS if wf.is_file() and "Node back-end variant" in wf.read_text() else HOOKS):
        p = repo / "ci" / h
        if not p.is_file():
            if h in ("legacy-up.sh", "db-up.sh"):
                continue                                # optional hooks, checked above when present
            errs.append(f"{p} missing")
        elif h == "legacy-up.sh" and (repo / ".github/actions/legacy-up/action.yml").is_file():
            continue                                    # the parity job uses the local action instead
        elif h == "db-up.sh" and "parity-new:" in (wf.read_text() if wf.is_file() else ""):
            continue                                    # split parity: the new app runs on its own Linux job
        elif STUB in p.read_text():
            (notes if h in ("legacy-up.sh", "deploy.sh") else errs).append(f"{p} is still the stub")
    for csproj in repo.rglob("*.csproj"):
        text = csproj.read_text(errors="replace")
        if re.search(r"Microsoft\.NET\.Test\.Sdk|<IsTestProject>true", text) and "JunitXml.TestLogger" not in text:
            props = [p for p in csproj.parents if (p / "Directory.Packages.props").exists() or (p / "Directory.Build.props").exists()]
            if not any("JunitXml.TestLogger" in (p / f).read_text() for p in props
                       for f in ("Directory.Build.props", "Directory.Packages.props") if (p / f).exists()):
                errs.append(f"{csproj}: test project without JunitXml.TestLogger")
    for pkg in repo.rglob("package.json"):
        if "node_modules" in pkg.parts:
            continue
        scripts = json.loads(pkg.read_text()).get("scripts", {})
        if "build" in scripts and "test:ci" not in scripts and "test" in scripts and "workspaces" not in json.loads(pkg.read_text()):
            notes.append(f"{pkg}: no test:ci script (needed if this is the frontend)")
        # an unquoted $JUNIT_OUTPUT splits on spaces in the path, and the runner misreads the rest as arguments
        if re.search(r"""(?<!["'])\$\{?JUNIT_OUTPUT""", scripts.get("test:ci", "")):
            errs.append(f'{pkg}: quote $JUNIT_OUTPUT in test:ci ("$JUNIT_OUTPUT"); paths may contain spaces')
    gate = wf.parent / "merge-gate.yml"
    if wf.is_file() and gate.is_file() and legacy_every_pr(wf.read_text()) != legacy_every_pr(gate.read_text()):
        on, off = ("ci.yml", "merge-gate.yml") if legacy_every_pr(wf.read_text()) else ("merge-gate.yml", "ci.yml")
        errs.append(f"LEGACY_EVERY_PR is on in {on} and off in {off}: set it in both or in neither (the pipeline runs the "
                    "whole legacy suite on every event; the merge rule asks every code pull request for it)")
    if getattr(a, "step_proofs", None) and wf.is_file():
        errs += step_proof_problems(wf.read_text(), repo / a.step_proofs, a.step_proofs, this_repository(repo))
    if not (repo / ".agentic" / "VERSION").is_file():
        errs.append(".agentic/ not vendored: run install")
    if shutil.which("actionlint") and wf.is_file():
        r = subprocess.run(["actionlint", str(wf), *[str(wf.parent / n) for n in GATE_WORKFLOWS if (wf.parent / n).is_file()]],
                           capture_output=True, text=True)
        if r.returncode:
            errs.append("actionlint:\n" + r.stdout.strip())
    else:
        notes.append("actionlint not installed: workflow syntax not checked")
    print("\n".join([f"error: {e}" for e in errs] + [f"note: {n}" for n in notes]) or "ci ok")
    return 1 if errs else 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("install")
    p.add_argument("--backend", choices=("dotnet", "node"), default="dotnet")
    p.add_argument("--backend-solution"); p.add_argument("--backend-project"); p.add_argument("--backend-dir")
    for opt in ("--frontend-dir", "--frontend-dist"):
        p.add_argument(opt, required=True)
    p.add_argument("--pm", choices=PM, default="npm")
    p.add_argument("--e2e-dir", default=".")
    p.add_argument("--requirements", help="requirements.json path in the repo, for parity story coverage")
    p.add_argument("--dotnet-version", default="10.0.x")
    p.add_argument("--node-version", default="22")
    p.add_argument("--repo", default=".")
    p.add_argument("--force", action="store_true")
    p = sub.add_parser("check")
    p.add_argument("--repo", default=".")
    p.add_argument("--step-proofs", metavar="FILE", help="also fail while a run: step of ci.yml has no row in FILE (the red run that shows it can fail)")
    a = ap.parse_args(argv)
    if a.cmd == "install":
        need = ("backend_dir",) if a.backend == "node" else ("backend_solution", "backend_project")
        missing = [n for n in need if not getattr(a, n)]
        if missing:
            ap.error(f"--backend {a.backend} needs " + ", ".join("--" + m.replace("_", "-") for m in missing))
    return cmd_install(a) if a.cmd == "install" else cmd_check(a)


if __name__ == "__main__":
    sys.exit(main())
