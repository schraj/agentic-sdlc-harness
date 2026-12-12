import copy
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "skills" / "contract" / "scripts" / "evidence_gate.py"
sys.path.insert(0, str(TOOL.parent))
import evidence_gate as eg  # noqa: E402

CONTRACT = {
    "item": "GH#42", "title": "Cancel an order", "tier": "standard",
    "tier_reason": "New action on an existing page.",
    "criteria": [
        {"id": "AC1", "text": "Cancelled orders leave the open list.",
         "tests": [{"kind": "unit", "plan": "cancel then list"}], "evidence": ["test"]},
        {"id": "AC2", "text": "Warehouse pick list drops the cancelled order.",
         "tests": [{"kind": "e2e", "plan": "check pick list"}], "evidence": ["test"]},
    ],
}
EVIDENCE = {"contract": "GH#42", "criteria": [
    {"id": "AC1", "evidence": [{"test": "tests/test_orders.py::test_cancel_hides"}]},
    {"id": "AC2", "evidence": [{"test": "e2e/cancel.spec.ts::clerk no longer sees order"}]},
]}
JUNIT = """<testsuites>
<testsuite name="pytest"><testcase classname="tests.test_orders" name="test_cancel_hides[open]" file="tests/test_orders.py"/>
<testcase classname="tests.test_orders" name="test_other"><failure message="x"/></testcase></testsuite>
<testsuite name="cancel.spec.ts"><testcase classname="cancel.spec.ts" name="cancel › clerk no longer sees order"/></testsuite>
</testsuites>"""


@pytest.fixture
def repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_orders.py").write_text("def test_cancel_hides(): pass\ndef test_other(): pass\n")
    (tmp_path / "e2e").mkdir()
    (tmp_path / "e2e/cancel.spec.ts").write_text("test('clerk no longer sees order', async () => {})\n")
    (tmp_path / "junit.xml").write_text(JUNIT)
    return tmp_path


def run_gate(c=CONTRACT, e=EVIDENCE, **kw):
    kw.setdefault("cases", eg.junit_cases(["junit.xml"]))
    kw.setdefault("files", None)
    kw.setdefault("risk", None)
    kw.setdefault("signoff", None)
    return eg.gate(c, e, **kw)


def test_passing_pr(repo):
    errs, rows = run_gate()
    assert errs == [] and all(r["ok"] for r in rows)


def test_contract_validation():
    bad = copy.deepcopy(CONTRACT)
    bad["tier"] = "full"
    bad["criteria"][1]["id"] = "AC1"
    bad["criteria"][0]["tests"] = []
    errs = "\n".join(eg.check_contract(bad))
    assert "full tier needs rollback" in errs and "full tier needs data_checks" in errs
    assert "duplicate id" in errs and "AC1: no test plan" in errs


def test_missing_criterion_and_unknown_entry(repo):
    ev = copy.deepcopy(EVIDENCE)
    ev["criteria"][1]["id"] = "AC9"
    errs = "\n".join(run_gate(e=ev)[0])
    assert "AC2: no evidence" in errs and "AC9 is not a contract criterion" in errs


def test_failing_skipped_or_unrun_test_is_not_evidence(repo):
    ev = copy.deepcopy(EVIDENCE)
    ev["criteria"][0]["evidence"] = [{"test": "tests/test_orders.py::test_other"}]
    errs = "\n".join(run_gate(e=ev)[0])
    assert "AC1: test tests/test_orders.py::test_other: failed in this run" in errs
    (repo / "junit.xml").write_text(JUNIT.replace('name="test_cancel_hides[open]" file="tests/test_orders.py"/>',
                                                  'name="test_cancel_hides[open]"><skipped/></testcase>'))
    assert "AC1: test tests/test_orders.py::test_cancel_hides: skipped in this run" in run_gate()[0]


def test_invented_test_or_missing_artifact(repo):
    ev = copy.deepcopy(EVIDENCE)
    ev["criteria"][0]["evidence"] = [{"test": "tests/test_orders.py::test_made_up"}, {"artifact": "shot.png"}]
    errs = "\n".join(run_gate(e=ev, cases=None)[0])
    assert "'test_made_up' not found in tests/test_orders.py" in errs and "artifact shot.png not found" in errs
    errs = "\n".join(run_gate(e=ev)[0])                      # with reports: the reports decide
    assert "test tests/test_orders.py::test_made_up: no result in this run" in errs


def test_tier_minimums_and_required_kinds(repo):
    ev = copy.deepcopy(EVIDENCE)
    ev["criteria"][0]["evidence"] = [{"note": "trust me"}]
    errs = "\n".join(run_gate(e=ev)[0])
    assert "AC1: requires test evidence" in errs and "AC1: standard tier needs a test or artifact" in errs
    light = dict(CONTRACT, tier="light", criteria=[dict(c, evidence=[]) for c in CONTRACT["criteria"]])
    assert run_gate(c=light, e=ev)[0] == []


def test_full_tier_needs_signoff(repo):
    full = dict(CONTRACT, tier="full", rollback="revert", data_checks=["none"])
    assert any("no human sign-off" in e for e in run_gate(c=full)[0])
    assert run_gate(c=full, signoff="reviewer")[0] == []


def test_risk_rules_set_the_minimum_tier(repo):
    risk = {"rules": [{"paths": ["src/Auth/**", "**/Web.config"], "min_tier": "full", "why": "auth"},
                      {"paths": ["src/**"], "min_tier": "standard"}]}
    assert eg.required_tier(risk, ["docs/a.md"])[0] == "light"
    assert eg.required_tier(risk, ["src/Orders/x.cs"])[0] == "standard"
    need, why = eg.required_tier(risk, ["src/x.cs", "app/Web.config"])
    assert need == "full" and "Web.config" in why[0]
    errs = "\n".join(run_gate(files=["src/Auth/Login.cs"], risk=risk)[0])
    assert "tier standard is below the full tier" in errs
    errs = "\n".join(run_gate(files=[".agent/risk.yaml"], risk=risk)[0])
    assert ".agent/risk.yaml changed" in errs


def test_glob():
    assert eg.glob_re("src/**/*.cs").match("src/a/b/c.cs") and eg.glob_re("src/**/*.cs").match("src/c.cs")
    assert not eg.glob_re("src/*.cs").match("src/a/c.cs")


def cli(*a, cwd=None):
    return subprocess.run([sys.executable, str(TOOL), *a], capture_output=True, text=True, cwd=cwd)


def test_cli_scaffold_and_gate(repo):
    (repo / ".agent/contracts").mkdir(parents=True)
    (repo / ".agent/contracts/GH#42.yaml").write_text(yaml.safe_dump(CONTRACT))
    assert cli("check-contract", "--item", "GH#42").returncode == 0
    r = cli("scaffold", "--item", "GH#42")
    assert r.returncode == 0 and yaml.safe_load((repo / ".agent/evidence/GH#42.yaml").read_text())["criteria"][0] == \
        {"id": "AC1", "evidence": [{"test": "TODO"}]}
    assert cli("scaffold", "--item", "GH#42").returncode != 0      # never overwrites
    r = cli("gate", "--item", "GH#42", "--junit", "junit.xml", "--summary", "summary.md")
    assert r.returncode == 1 and "FAILED" in (repo / "summary.md").read_text()
    (repo / ".agent/evidence/GH#42.yaml").write_text(yaml.safe_dump(EVIDENCE))
    r = cli("gate", "--item", "GH#42", "--junit", "junit.xml")
    assert r.returncode == 0, r.stdout + r.stderr
    assert cli("gate", "--item", "GH#42").returncode == 2           # results required unless --no-results
    assert cli("check-contract").returncode == 2                    # no default contract any more


def test_file_name_must_match_item(repo):
    (repo / ".agent/contracts").mkdir(parents=True)
    (repo / ".agent/contracts/GH#41.yaml").write_text(yaml.safe_dump(CONTRACT))
    r = cli("check-contract", "--contract", ".agent/contracts/GH#41.yaml")
    assert r.returncode == 1 and "file name GH#41.yaml does not match item 'GH#42'" in r.stdout


def git_repo(path: Path) -> Path:
    for args in (["init", "-q", "-b", "main"], ["config", "user.email", "t@example.com"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(path), *args], check=True)
    return path


def git(repo: Path, *args: str) -> str:
    r = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout


def add_item(repo: Path, item: str, commit=True):
    (repo / ".agent/contracts").mkdir(parents=True, exist_ok=True)
    (repo / ".agent/evidence").mkdir(parents=True, exist_ok=True)
    (repo / f".agent/contracts/{item}.yaml").write_text(yaml.safe_dump(dict(CONTRACT, item=item)))
    (repo / f".agent/evidence/{item}.yaml").write_text(yaml.safe_dump(dict(EVIDENCE, contract=item)))
    if commit:
        git(repo, "add", "-A")
        git(repo, "commit", "-q", "-m", item)


def reopen(repo: Path, item: str, *, criterion="C9", evidence_for=None):
    """Reopen an item: a criterion added to its contract, and an entry for it (or for `evidence_for`) in its evidence."""
    c = yaml.safe_load((repo / f".agent/contracts/{item}.yaml").read_text())
    c["criteria"].append({**CONTRACT["criteria"][0], "id": criterion, "text": "the regression stays fixed"})
    e = yaml.safe_load((repo / f".agent/evidence/{item}.yaml").read_text())
    e["criteria"].append({"id": evidence_for or criterion, "evidence": [{"test": "tests/test_orders.py::test_other"}]})
    (repo / f".agent/contracts/{item}.yaml").write_text(yaml.safe_dump(c))
    (repo / f".agent/evidence/{item}.yaml").write_text(yaml.safe_dump(e))


def test_two_branches_add_contracts_and_merge_without_conflict(repo):
    git_repo(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "a")
    add_item(repo, "GH#1")
    git(repo, "checkout", "-q", "-b", "b", "main")
    add_item(repo, "GH#2")
    git(repo, "checkout", "-q", "main")
    git(repo, "merge", "-q", "--no-ff", "-m", "merge a", "a")
    git(repo, "checkout", "-q", "b")
    git(repo, "merge", "-q", "--no-edit", "main")                   # brings GH#1 in: no conflict
    assert (repo / ".agent/contracts/GH#1.yaml").is_file()
    r = cli("contracts", "--base", "main", cwd=repo)
    assert r.returncode == 0 and r.stdout.split() == [".agent/contracts/GH#2.yaml"]   # only what b adds
    r = cli("gate", "--base", "main", "--no-results", cwd=repo)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "GH#2" in r.stdout and "GH#1" not in r.stdout
    (repo / ".agent/contracts/GH#1.yaml").write_text(yaml.safe_dump(dict(CONTRACT, item="GH#1", title="Reopened")))
    r = cli("contracts", "--base", "main", cwd=repo)                # a change to an old contract alone does not count
    assert r.stdout.split() == [".agent/contracts/GH#2.yaml"]
    (repo / ".agent/evidence/GH#1.yaml").write_text(yaml.safe_dump(dict(EVIDENCE, contract="GH#1", note="reopened")))
    r = cli("contracts", "--base", "main", cwd=repo)                # nor with its evidence touched: no criterion changed
    assert r.stdout.split() == [".agent/contracts/GH#2.yaml"]
    reopen(repo, "GH#1")
    r = cli("contracts", "--base", "main", cwd=repo)                # a new criterion with its evidence counts
    assert r.stdout.split() == [".agent/contracts/GH#1.yaml", ".agent/contracts/GH#2.yaml"]


def test_touching_an_old_contract_is_not_a_work_item(repo):
    git_repo(repo)
    add_item(repo, "GH#1", commit=False)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "code")
    (repo / "src.py").write_text("x = 1\n")
    (repo / ".agent/contracts/GH#1.yaml").write_text(yaml.safe_dump(dict(CONTRACT, item="GH#1", title="touched")))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "code and a touched contract")
    for args in (["gate", "--base", "main", "--no-results"], ["contracts", "--base", "main"]):
        r = cli(*args, cwd=repo)
        assert r.returncode == 1 and "adds or changes no contract under .agent/contracts/" in r.stdout + r.stderr, (args, r.stdout)
    # reopening the item: a failing test added to its contract and its evidence, in the same branch
    c = copy.deepcopy(CONTRACT)
    c["item"] = "GH#1"
    c["criteria"].append({**c["criteria"][0], "id": "C9", "text": "the regression stays fixed"})
    e = copy.deepcopy(EVIDENCE)
    e["contract"] = "GH#1"
    e["criteria"].append({**e["criteria"][0], "id": "C9"})
    (repo / ".agent/contracts/GH#1.yaml").write_text(yaml.safe_dump(c))
    (repo / ".agent/evidence/GH#1.yaml").write_text(yaml.safe_dump(e))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "reopen GH#1")
    r = cli("contracts", "--base", "main", cwd=repo)
    assert r.returncode == 0 and r.stdout.split() == [".agent/contracts/GH#1.yaml"], r.stdout + r.stderr


def changed_item_repo(repo, change):
    """main holds item GH#1; branch `w` adds code and applies `change(repo)`. The contracts `contracts --base main` lists."""
    git_repo(repo)
    add_item(repo, "GH#1", commit=False)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "w")
    (repo / "src.py").write_text("x = 1\n")
    change(repo)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "w")
    r = cli("contracts", "--base", "main", cwd=repo)
    return r.stdout.split() if r.returncode == 0 else []


def append(path: Path, text: str):
    path.write_text(path.read_text() + text)


def test_a_changed_contract_counts_only_when_a_criterion_and_its_evidence_change(repo, tmp_path):
    contract, evidence = Path(".agent/contracts/GH#1.yaml"), Path(".agent/evidence/GH#1.yaml")

    def comments(r):                                                # a comment in both files
        append(r / contract, "# touched\n"); append(r / evidence, "# touched\n")

    def mode(r):                                                    # a comment in the contract, a mode change of the evidence
        append(r / contract, "# t\n"); (r / evidence).chmod(0o755)

    def deleted(r):                                                 # the evidence deleted
        append(r / contract, "# t\n"); (r / evidence).unlink()

    def evidence_only(r):
        append(r / evidence, "# t\n")

    def text_changed_evidence_same(r):                              # a criterion changed, its evidence as it was
        c = yaml.safe_load((r / contract).read_text()); c["criteria"][0]["text"] = "reworded"
        (r / contract).write_text(yaml.safe_dump(c)); append(r / evidence, "# t\n")

    def text_changed_with_evidence(r):                              # a criterion changed, and its evidence gains an entry
        c = yaml.safe_load((r / contract).read_text()); c["criteria"][0]["text"] = "reworded"
        e = yaml.safe_load((r / evidence).read_text()); e["criteria"][0]["evidence"].append({"test": "tests/test_orders.py::test_other"})
        (r / contract).write_text(yaml.safe_dump(c)); (r / evidence).write_text(yaml.safe_dump(e))

    def evidence_for_another_id(r):                                 # a new criterion, but evidence gained for another one
        reopen(r, "GH#1", criterion="C9", evidence_for="AC1")

    def yml(r):                                                     # a contract under another extension
        (r / ".agent/contracts/GH#1.yml").write_text((r / contract).read_text())

    for change, want in ((comments, []), (mode, []), (deleted, []), (evidence_only, []), (text_changed_evidence_same, []),
                         (evidence_for_another_id, []), (yml, []),
                         (text_changed_with_evidence, [str(contract)]), (lambda r: reopen(r, "GH#1"), [str(contract)])):
        where = tmp_path / change.__name__
        where.mkdir()
        os.chdir(where)
        assert changed_item_repo(where, change) == want, change.__name__


def test_a_renamed_contract_is_a_new_item_left_to_the_reviewer(repo):
    def rename(r):
        for folder, key in ((".agent/contracts", "item"), (".agent/evidence", "contract")):
            doc = yaml.safe_load((r / folder / "GH#1.yaml").read_text())
            doc[key] = "GH#9"
            (r / folder / "GH#9.yaml").write_text(yaml.safe_dump(doc))
            (r / folder / "GH#1.yaml").unlink()
    assert changed_item_repo(repo, rename) == [".agent/contracts/GH#9.yaml"]


def test_a_branch_that_adds_no_contract_fails(repo):
    git_repo(repo)
    # main carries an old-layout contract and evidence that pass, and an earlier item's contract
    (repo / ".agent").mkdir()
    (repo / ".agent/contract.yaml").write_text(yaml.safe_dump(CONTRACT))
    (repo / ".agent/evidence.yaml").write_text(yaml.safe_dump(EVIDENCE))
    add_item(repo, "GH#1", commit=False)
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "base")
    git(repo, "checkout", "-q", "-b", "fix")
    (repo / "src.py").write_text("x = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "code only")
    for args in (["gate", "--base", "main", "--no-results"], ["contracts", "--base", "main"]):
        r = cli(*args, cwd=repo)
        assert r.returncode == 1 and "adds or changes no contract under .agent/contracts/" in r.stdout + r.stderr, args


def test_dotnet_and_vitest_junit_names():
    dotnet = [{"classname": "App.Tests.Features.Users.TokenTests", "name": 'Rejects_Tokens(scenario: "expired")',
               "file": "", "status": "passed"}]
    assert eg.test_result(dotnet, "backend/tests/App.Tests/Features/Users/TokenTests.cs", "Rejects_Tokens") == "passed"
    assert eg.test_result(dotnet, "backend/tests/App.Tests/Features/Users/OtherTests.cs", "Rejects_Tokens") == "no result"
    vitest = [{"classname": "src/app/jwt.service.spec.ts", "name": "JwtService > getToken > reads storage",
               "file": "", "status": "passed"}]
    assert eg.test_result(vitest, "web/src/app/jwt.service.spec.ts", "reads storage") == "passed"


def test_a_title_found_only_in_the_reports_is_evidence(repo):
    # A template-literal or parametrised title is not in the source text as written; the report decides.
    (repo / "e2e/cancel.spec.ts").write_text("for (const n of [7]) test(`clerk sees order ${n}`, async () => {})\n")
    (repo / "junit.xml").write_text(JUNIT.replace("cancel › clerk no longer sees order", "cancel › clerk sees order 7"))
    ev = copy.deepcopy(EVIDENCE)
    ev["criteria"][1]["evidence"] = [{"test": "e2e/cancel.spec.ts::clerk sees order 7"}]
    assert run_gate(e=ev)[0] == []


def test_a_family_with_one_skipped_case_is_not_evidence(repo):
    (repo / "junit.xml").write_text(JUNIT.replace(
        '<testcase classname="tests.test_orders" name="test_other">',
        '<testcase classname="tests.test_orders" name="test_cancel_hides[closed]" file="tests/test_orders.py">'
        '<skipped/></testcase>\n<testcase classname="tests.test_orders" name="test_other">'))
    assert "AC1: test tests/test_orders.py::test_cancel_hides: skipped in this run" in run_gate()[0]


def test_a_title_in_the_source_but_not_in_the_reports_fails(repo):
    (repo / "tests/test_orders.py").write_text("def test_cancel_hides(): pass\ndef test_never_run(): pass\n")
    ev = copy.deepcopy(EVIDENCE)
    ev["criteria"][0]["evidence"] = [{"test": "tests/test_orders.py::test_never_run"}]
    assert "AC1: test tests/test_orders.py::test_never_run: no result in this run" in run_gate(e=ev)[0]


ACTION = ROOT / "actions" / "evidence-gate"


def run_action_steps(repo: Path, tmp: Path, base: str, junit="junit.xml") -> tuple[int, str, str]:
    """Run the action's steps after the sign-off lookup, as GitHub would on a pull request, with a stand-in `uv`.
    Returns the exit status of the first step that fails (or 0), the output, and the job summary."""
    bin_dir = tmp / "bin"
    bin_dir.mkdir(exist_ok=True)
    (bin_dir / "uv").write_text(f"#!/bin/sh\nshift; shift\nexec {sys.executable} \"$@\"\n")   # uv run --quiet X …
    (bin_dir / "uv").chmod(0o755)
    steps = {s.get("name"): s for s in yaml.safe_load((ACTION / "action.yml").read_text())["runs"]["steps"]}
    summary, outputs = tmp / "summary.md", {}
    summary.write_text("")
    log = ""
    for name, env in (("List the contracts to gate", {"BASE": base, "CONTRACT": "", "EVIDENCE": ""}),
                      ("Find design approval (APPROVED review on each contract's design PR)",
                       {"APPROVERS": "", "LIST": lambda: outputs["list"]}),
                      ("Gate", {"LIST": lambda: outputs["list"], "APPROVALS": lambda: outputs["approvals"],
                                "BASE": base, "SIGNOFF": "", "JUNIT": junit})):
        out_file = tmp / "output"
        out_file.write_text("")
        full_env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "RUNNER_TEMP": str(tmp),
                    "GITHUB_ACTION_PATH": str(ACTION), "GITHUB_OUTPUT": str(out_file),
                    "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_REPOSITORY": "o/r",
                    **{k: v() if callable(v) else v for k, v in env.items()}}
        r = subprocess.run(["bash", "-e", "-c", steps[name]["run"]], cwd=repo, env=full_env, capture_output=True, text=True)
        log += r.stdout + r.stderr
        if r.returncode:
            return r.returncode, log, summary.read_text()
        outputs.update(line.split("=", 1) for line in out_file.read_text().splitlines() if "=" in line)
    return 0, log, summary.read_text()


def test_action_gates_every_contract_the_pull_request_adds_and_fails_when_it_adds_none(repo, tmp_path_factory):
    git_repo(repo)
    add_item(repo, "GH#1")                                              # an earlier item, already on main
    git(repo, "checkout", "-q", "-b", "two")
    add_item(repo, "GH#2")
    add_item(repo, "GH#3", commit=False)
    bad = dict(EVIDENCE, contract="GH#3", criteria=[{"id": "AC1", "evidence": [{"test": "tests/test_orders.py::test_other"}]}])
    (repo / ".agent/evidence/GH#3.yaml").write_text(yaml.safe_dump(bad))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "two items")
    status, log, summary = run_action_steps(repo, tmp_path_factory.mktemp("a"), "main")
    assert status == 1, log
    assert summary.count("## Evidence gate") == 2 and "GH#2" in summary and "GH#3" in summary and "GH#1" not in summary
    assert "AC1: test tests/test_orders.py::test_other: failed in this run" in log
    (repo / ".agent/evidence/GH#3.yaml").write_text(yaml.safe_dump(dict(EVIDENCE, contract="GH#3")))
    git(repo, "commit", "-q", "-am", "fixed")
    status, log, summary = run_action_steps(repo, tmp_path_factory.mktemp("b"), "main")
    assert status == 0, log
    git(repo, "checkout", "-q", "-b", "none", "main")
    (repo / "src.py").write_text("x = 1\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "code only")
    status, log, summary = run_action_steps(repo, tmp_path_factory.mktemp("c"), "main")
    assert status == 1 and "adds or changes no contract" in log and "FAILED" in summary, log


def test_a_cited_test_is_not_matched_by_stem_across_files():
    unit = [{"classname": "login.test.ts", "name": "signs in", "file": "", "status": "passed"}]
    assert eg.test_result(unit, "e2e/specs/login.spec.ts", "signs in") == "no result"
    assert eg.test_result([{**unit[0], "classname": "", "file": "src/login.test.ts"}], "e2e/specs/login.spec.ts", "signs in") == "no result"
    assert eg.test_result(unit, "web/src/login.test.ts", "signs in") == "passed"
    # a classname with no path and no extension (a module or class name) is still matched by its stem
    assert eg.test_result([{**unit[0], "classname": "tests.test_login"}], "tests/test_login.py", "signs in") == "passed"
    assert eg.test_result([{**unit[0], "classname": "App.Tests.LoginTests"}], "backend/tests/LoginTests.cs", "signs in") == "passed"


def test_a_report_names_the_cited_file_or_its_module():
    """Cases of an independent re-check of path matching (those it agreed with)."""
    def c(file, classname):
        return {"file": file, "classname": classname}
    for case, path, want in (
        (c("", "login.test.ts"), "e2e/specs/login.spec.ts", False),
        (c("", "web/src/login.spec.ts"), "e2e/specs/login.spec.ts", False),
        (c("", "e2e/specs/login.spec.ts"), "e2e/specs/login.spec.ts", True),
        (c("/home/runner/work/r/r/e2e/specs/login.spec.ts", "x"), "e2e/specs/login.spec.ts", True),
        (c("", "tests.test_orders"), "tests/test_orders.py", True),
        (c("", "App.Tests.OrdersTests"), "tests/App.Tests/OrdersTests.cs", True),
        (c("", "login.test.tsx"), "src/login.spec.tsx", False),
        (c("", "a/login.spec.ts"), "login.spec.ts", True),
        (c("", "xlogin.spec.ts"), "e2e/login.spec.ts", False),
        (c("", "chromium › login.spec.ts"), "e2e/specs/other.spec.ts", False),
        (c("", "com.app.LoginTest"), "src/test/java/com/app/LoginTest.java", True),
        (c("e2e\\specs\\login.spec.ts", ""), "e2e/specs/login.spec.ts", True),
        (c("src/other.py", "tests.test_orders"), "tests/test_orders.py", False),
    ):
        assert eg.path_matches(case, path) == want, (case, path)


def test_a_report_file_matches_a_cited_path_only_on_a_folder_boundary():
    """`mylogin.spec.ts` is not `login.spec.ts`, and `xspecs/login.spec.ts` is not `specs/login.spec.ts`."""
    cited = "e2e/specs/login.spec.ts"
    case = lambda f: {"file": f, "classname": "", "name": "signs in", "status": "passed"}
    assert eg.path_matches(case("e2e/specs/login.spec.ts"), cited)
    assert eg.path_matches(case("specs/login.spec.ts"), cited)            # the report gives a shorter path
    assert eg.path_matches(case("/work/app/e2e/specs/login.spec.ts"), cited)   # or a longer one
    assert not eg.path_matches(case("e2e/specs/mylogin.spec.ts"), cited)
    assert not eg.path_matches(case("mylogin.spec.ts"), "login.spec.ts")
    assert not eg.path_matches(case("xspecs/login.spec.ts"), "specs/login.spec.ts")
