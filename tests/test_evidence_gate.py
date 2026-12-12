import copy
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


def test_cli_scaffold_and_gate(repo):
    (repo / ".agent").mkdir()
    (repo / ".agent/contract.yaml").write_text(yaml.safe_dump(CONTRACT))
    run = lambda *a: subprocess.run([sys.executable, str(TOOL), *a], capture_output=True, text=True)
    r = run("scaffold")
    assert r.returncode == 0 and yaml.safe_load((repo / ".agent/evidence.yaml").read_text())["criteria"][0] == \
        {"id": "AC1", "evidence": [{"test": "TODO"}]}
    assert run("scaffold").returncode != 0                      # never overwrites
    r = run("gate", "--junit", "junit.xml", "--summary", "summary.md")
    assert r.returncode == 1 and "FAILED" in (repo / "summary.md").read_text()
    (repo / ".agent/evidence.yaml").write_text(yaml.safe_dump(EVIDENCE))
    r = run("gate", "--junit", "junit.xml")
    assert r.returncode == 0, r.stdout + r.stderr
    assert run("gate").returncode == 2                          # results required unless --no-results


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
