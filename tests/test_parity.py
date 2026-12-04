import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "skills" / "parity-e2e" / "scripts" / "parity.py"
sys.path.insert(0, str(TOOL.parent))
import parity as pa  # noqa: E402


def junit(cases):
    """cases: {title: status} for one spec file -> Playwright-style JUnit XML."""
    body = {"passed": "", "failed": "<failure message='x'/>", "skipped": "<skipped/>"}
    tcs = "".join(f'<testcase classname="specs/a.spec.ts" name="{t}">{body[s]}</testcase>' for t, s in cases.items())
    return f"<testsuites><testsuite name='specs/a.spec.ts'>{tcs}</testsuite></testsuites>"


SAME = "[S-01] Sign up › creates an account"
REG = "[S-02] Post article › shows the article"
DIV = "[S-03] Follow › shows followers"
BROKEN = "[S-04] Comment › lists comments"
LEGACY = {SAME: "passed", REG: "passed", DIV: "failed", BROKEN: "failed"}
NEW = {SAME: "passed", REG: "failed", DIV: "passed", BROKEN: "failed"}


def results(legacy=LEGACY, new=NEW, tmp=None):
    out = {}
    for name, cases in (("legacy", legacy), ("new", new)):
        p = tmp / f"{name}.xml"
        p.write_text(junit(cases))
        out[name] = pa.read_junit(str(p))
    return out


def by_story(rep):
    return {r["stories"][0]: r for r in rep["rows"]}


def test_classification(tmp_path):
    rep = pa.compare(results(tmp=tmp_path), "legacy", [])
    rows = by_story(rep)
    assert {k: r["class"] for k, r in rows.items()} == \
        {"S-01": "parity", "S-02": "regression", "S-03": "divergence", "S-04": "broken"}
    assert len(rep["unapproved"]) == 3


def test_missing_and_skipped(tmp_path):
    rep = pa.compare(results({SAME: "skipped", REG: "passed"}, {SAME: "passed"}, tmp_path), "legacy", [])
    rows = by_story(rep)
    assert rows["S-01"]["class"] == "not run"
    assert rows["S-02"]["class"] == "regression" and rows["S-02"]["statuses"]["new"] is None


def test_exceptions_approve_and_go_stale(tmp_path):
    exs = [{"match": "S-02", "kind": "approved-change", "reason": "business changed it", "ref": "Q-07"},
           {"match": "S-03", "kind": "legacy-bug", "reason": "legacy fails to list followers", "ref": "B-02"},
           {"match": "S-04", "kind": "legacy-bug", "reason": "x", "ref": "B-09"},
           {"match": "S-01", "kind": "legacy-bug", "reason": "fixed long ago", "ref": "B-01"}]
    rep = pa.compare(results(tmp=tmp_path), "legacy", exs)
    assert rep["unapproved"] == []
    assert [e["match"] for e in rep["stale_exceptions"]] == ["S-01"]    # S-01 is at parity
    md = pa.summary_md(rep)
    assert "Parity: passed" in md and "Stale exceptions" in md and "approved-change (Q-07)" in md


def test_exception_validation(tmp_path):
    p = tmp_path / "ex.yaml"
    p.write_text("exceptions:\n  - match: S-02\n    kind: because\n")
    errs = "\n".join(pa.load_exceptions(str(p))[1])
    assert "kind must be one of" in errs and "missing reason" in errs and "missing ref" in errs


def test_project_prefix_and_retries(tmp_path):
    p = tmp_path / "r.xml"
    p.write_text("<testsuites><testsuite>"
                 f'<testcase classname="specs/a.spec.ts" name="[new] › {SAME}"><failure/></testcase>'
                 f'<testcase classname="specs/a.spec.ts" name="[new] › {SAME}"/>'
                 "</testsuite></testsuites>")
    assert pa.read_junit(str(p)) == {f"specs/a.spec.ts :: {SAME}": "failed"}


def test_story_coverage(tmp_path):
    req = {"epics": [{"features": [{"stories": [
        {"id": "S-01", "title": "Sign up"}, {"id": "S-02", "title": "Post"}, {"id": "S-09", "title": "Untested"},
        {"id": "S-10", "title": "Bundled add-on", "scope": "out"}]}]}]}
    path = tmp_path / "req.json"
    path.write_text(json.dumps(req))
    rep = pa.compare(results(tmp=tmp_path), "legacy", [], pa.in_scope_stories(str(path)))
    assert rep["coverage"] == {"stories": 3, "tested": 2, "preserved": 1, "untested": ["S-09 Untested"]}


def test_cli_compare_exit_codes(tmp_path):
    (tmp_path / "l.xml").write_text(junit({SAME: "passed"}))
    (tmp_path / "n.xml").write_text(junit({SAME: "passed"}))
    (tmp_path / "bad.xml").write_text(junit({SAME: "failed"}))
    run = lambda *a: subprocess.run([sys.executable, str(TOOL), "compare", *a], capture_output=True, text=True,
                                    cwd=tmp_path)
    ok = run("--result", "legacy=l.xml", "--result", "new=n.xml", "--summary", "s.md")
    assert ok.returncode == 0 and "Parity: passed" in (tmp_path / "s.md").read_text()
    assert run("--result", "legacy=l.xml", "--result", "new=bad.xml").returncode == 1


def test_init_copies_templates_without_overwriting(tmp_path):
    (tmp_path / "e2e").mkdir()
    (tmp_path / "e2e/targets.json").write_text("{}")
    r = subprocess.run([sys.executable, str(TOOL), "init", "--dir", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 0
    assert (tmp_path / "e2e/targets.json").read_text() == "{}"
    for f in ("playwright.config.ts", "e2e/fixtures.ts", "e2e/drivers/driver.ts", "e2e/drivers/index.ts",
              "e2e/parity-exceptions.yaml"):
        assert (tmp_path / f).is_file(), f

    config = (tmp_path / "playwright.config.ts").read_text()
    assert "process.env[t.baseURLEnv]" in config                        # per-environment address override
    template = Path(TOOL).parents[1] / "templates/e2e/targets.json"
    assert json.loads(template.read_text())["targets"]["legacy"]["baseURLEnv"]


def test_run_with_one_target_reports_it_instead_of_comparing(tmp_path):
    (tmp_path / "e2e").mkdir()
    (tmp_path / "e2e/targets.json").write_text(json.dumps({"baseline": "legacy", "targets": {"legacy": {}, "new": {}}}))
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    npx = bin_dir / "npx"                                              # stands in for `npx playwright test`
    npx.write_text(f"""#!{sys.executable}
import os
cases = os.environ.get("FAKE_CASES", "passed").split(",")
xml = "".join(f'<testcase classname="specs/a.spec.ts" name="[S-0{{i}}] t">' + ("<failure/>" if c == "failed" else "") + "</testcase>"
              for i, c in enumerate(cases))
open(os.environ["PLAYWRIGHT_JUNIT_OUTPUT_FILE"], "w").write(f"<testsuites><testsuite>{{xml}}</testsuite></testsuites>")
""")
    npx.chmod(0o755)
    env = {**__import__("os").environ, "PATH": f"{bin_dir}:{__import__('os').environ['PATH']}"}
    run = lambda cases: subprocess.run([sys.executable, str(TOOL), "run", "--targets", "legacy"], cwd=tmp_path,
                                       capture_output=True, text=True, env={**env, "FAKE_CASES": cases})
    ok = run("passed,passed")
    assert ok.returncode == 0, ok.stdout + ok.stderr
    assert '"passed": 2' in ok.stdout and "compare needs" not in ok.stdout + ok.stderr
    bad = run("passed,failed")
    assert bad.returncode == 1 and "failed: specs/a.spec.ts :: [S-01] t" in bad.stdout


def test_run_resolves_npx_through_which_for_windows(tmp_path, monkeypatch):
    (tmp_path / "e2e").mkdir()
    (tmp_path / "e2e/targets.json").write_text(json.dumps({"targets": {"legacy": {}}}))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pa.shutil, "which", lambda name: r"C:\nodejs\npx.CMD" if name == "npx" else None)
    seen = []
    def fake_run(argv, **kw):
        seen.append(argv[0])
        Path(kw["env"]["PLAYWRIGHT_JUNIT_OUTPUT_FILE"]).write_text(
            "<testsuites><testsuite><testcase classname='a' name='[S-01] t'/></testsuite></testsuites>")
    monkeypatch.setattr(pa.subprocess, "run", fake_run)
    assert pa.main(["run", "--targets", "legacy", "--no-reset"]) == 0
    assert seen == [r"C:\nodejs\npx.CMD"]


def test_compare_args_keep_windows_paths(monkeypatch):
    monkeypatch.setattr(pa.os, "name", "nt")
    args = pa.split_args(r'--summary D:\a\repo\repo/parity-summary.md --requirements "D:\a\my repo/requirements.json"')
    assert args == ["--summary", r"D:\a\repo\repo/parity-summary.md", "--requirements", r"D:\a\my repo/requirements.json"]
    monkeypatch.setattr(pa.os, "name", "posix")
    assert pa.split_args("--summary '/tmp/a b/s.md'") == ["--summary", "/tmp/a b/s.md"]


def test_setup_failure_is_broken_not_regression(tmp_path):
    p = tmp_path / "new.xml"
    p.write_text("<testsuites><testsuite>"
                 f'<testcase classname="specs/a.spec.ts" name="{REG}"><failure message="x">Error: setup: cannot create order</failure></testcase>'
                 f'<testcase classname="specs/a.spec.ts" name="{SAME}"><failure message="x">Error: expect(received).toEqual</failure></testcase>'
                 "</testsuite></testsuites>")
    new = pa.read_junit(str(p))
    assert new == {f"specs/a.spec.ts :: {REG}": "setup-failed", f"specs/a.spec.ts :: {SAME}": "failed"}
    legacy = {k: "passed" for k in new}
    rows = by_story(pa.compare({"legacy": legacy, "new": new}, "legacy", []))
    assert rows["S-02"]["class"] == "broken"          # setup couldn't run on new: not a lost behavior
    assert rows["S-01"]["class"] == "regression"      # a failed assertion still is
    assert pa.classify("setup-failed", "passed") == "broken"
