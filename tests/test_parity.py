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


APPROVAL = "https://github.com/o/app/pull/5#pullrequestreview-50"


def full(title):
    """The full title of a test of junit(): what an exception names."""
    return f"specs/a.spec.ts :: {title}"


def test_exceptions_approve_and_go_stale(tmp_path):
    exs = [{"test": full(REG), "kind": "approved-change", "reason": "business changed it", "difference": "Q-07"},
           {"test": full(DIV), "kind": "legacy-bug", "reason": "legacy fails to list followers", "difference": "B-02"},
           {"test": full(BROKEN), "kind": "legacy-bug", "reason": "x", "difference": "B-09"},
           {"test": full(SAME), "kind": "legacy-bug", "reason": "fixed long ago", "difference": "B-01"}]
    rep = pa.compare(results(tmp=tmp_path), "legacy", exs)
    assert rep["unapproved"] == []
    assert [e["test"] for e in rep["stale_exceptions"]] == [full(SAME)]    # S-01 is at parity
    md = pa.summary_md(rep)
    assert "Parity: passed" in md and "Stale exceptions" in md and "approved-change (Q-07)" in md


def test_an_exception_excuses_one_test_named_by_its_full_title_never_a_story_or_a_fragment(tmp_path):
    for name in ("S-02", REG, "Post article", f"a.spec.ts :: {REG}"):
        ex = {"test": name, "kind": "approved-change", "reason": "r", "difference": "Q-07"}
        rep = pa.compare(results(tmp=tmp_path), "legacy", [ex])
        assert len(rep["unapproved"]) == 3 and rep["stale_exceptions"] == [ex], name
    # a second test of the same story is not excused by the first one's entry
    other = "[S-02] Post article › lists it on the home page"
    rep = pa.compare(results({**LEGACY, other: "passed"}, {**NEW, other: "failed"}, tmp_path), "legacy",
                     [{"test": full(REG), "kind": "approved-change", "reason": "r", "difference": "Q-07"}])
    assert [r["test"] for r in rep["unapproved"] if r["class"] == "regression"] == [full(other)]


def test_exception_validation(tmp_path):
    p = tmp_path / "ex.yaml"
    p.write_text("exceptions:\n  - test: S-02\n    kind: because\n")
    errs = "\n".join(pa.load_exceptions(str(p))[1])
    assert "kind must be one of" in errs and "missing reason" in errs and "missing difference" in errs
    assert "missing test (the full title" in errs and "missing approval" in errs
    entry = (f'  - test: "{full(REG)}"\n    kind: approved-change\n    difference: Q-07\n    reason: r\n'
             f"    approval: {APPROVAL}\n")
    p.write_text("exceptions:\n" + entry)
    assert pa.load_exceptions(str(p))[1] == []
    p.write_text("exceptions:\n" + entry + entry)
    assert pa.load_exceptions(str(p))[1] == [f"exception #2 ({full(REG)}): a second entry for the same test"]
    for approval in ("approved", "https://github.com/o/app/pull/5", "https://example.com/o/app/pull/5#pullrequestreview-50"):
        p.write_text("exceptions:\n" + entry.replace(APPROVAL, approval))
        assert "missing approval" in "\n".join(pa.load_exceptions(str(p))[1]), approval


# --- specs waiting in e2e/pending/: a test only the baseline ran, under pending/, passes the comparison only when the
# reviewer-approved allow-list names it. Each case writes a pair of JUnit reports and runs the comparison on them.

PENDING = "[S-09.01.01] A story › waits for its feature"
LIVE = "[S-09.01.02] Another story › runs on both"


def junit_files(cases):
    """cases: (spec file, title, failed) -> JUnit XML."""
    tcs = "".join(f'<testcase classname="{f}" name="{t}">' + ("<failure message='x'/>" if failed else "") + "</testcase>"
                  for f, t, failed in cases)
    return f'<testsuites><testsuite name="s">{tcs}</testsuite></testsuites>'


def compare_pending(tmp, allow_list, legacy_fails=False, exceptions="exceptions: []\n", no_pending=False):
    tmp.mkdir(parents=True, exist_ok=True)
    pending = [] if no_pending else [("pending/F-09.01-x.spec.ts", PENDING, legacy_fails)]
    (tmp / "legacy.xml").write_text(junit_files([("specs/F-09.01-x.spec.ts", LIVE, False), *pending]))
    (tmp / "new.xml").write_text(junit_files([("specs/F-09.01-x.spec.ts", LIVE, False)]))
    (tmp / "exceptions.yaml").write_text(exceptions)
    allowed = tmp / "pending-allowed.yaml"
    if allow_list is not None:
        allowed.write_text(allow_list)
    r = subprocess.run([sys.executable, str(TOOL), "compare", "--result", f"legacy={tmp}/legacy.xml", "--result",
                        f"new={tmp}/new.xml", "--baseline", "legacy", "--exceptions", f"{tmp}/exceptions.yaml",
                        "--pending-allowed", str(allowed)], capture_output=True, text=True, cwd=tmp)
    return r.returncode, r.stdout + r.stderr


def allow(test, extra=f"    reason: waits for the owner's decision\n    approval: {APPROVAL}\n"):
    return f'pending:\n  - test: "{test}"\n{extra}'


def test_a_pending_test_fails_when_there_is_no_allow_list(tmp_path):
    status, out = compare_pending(tmp_path, None)
    assert status == 1 and "**pending**" in out and "Traceback" not in out


def test_no_allow_list_file_passes_when_no_test_is_pending(tmp_path):
    status, out = compare_pending(tmp_path, None, no_pending=True)
    assert status == 0 and "1 parity · 0 pending" in out


def test_a_pending_test_the_allow_list_does_not_name_fails(tmp_path):
    assert compare_pending(tmp_path / "a", "pending: []\n")[0] == 1
    assert compare_pending(tmp_path / "b", allow("pending/F-09.01-x.spec.ts :: [S-09.01.01] A story › another test"))[0] == 1


def test_a_pending_test_the_allow_list_names_by_its_full_title_passes_and_is_not_counted_as_preserved(tmp_path):
    status, out = compare_pending(tmp_path, allow(f"pending/F-09.01-x.spec.ts :: {PENDING}"))
    assert status == 0 and "1 pending" in out and "pending, allowed: waits for the owner's decision" in out
    key = f"pending/F-09.01-x.spec.ts :: {PENDING}"
    stories = [{"id": "S-09.01.01", "title": "A story"}, {"id": "S-09.01.02", "title": "Another story"}]
    rep = pa.compare({"legacy": {f"specs/F-09.01-x.spec.ts :: {LIVE}": "passed", key: "passed"},
                      "new": {f"specs/F-09.01-x.spec.ts :: {LIVE}": "passed"}}, "legacy", [], stories,
                     [{"test": key, "reason": "r", "approval": APPROVAL}])
    assert rep["unapproved"] == [] and rep["stale_pending_allowed"] == []
    assert rep["coverage"] == {"stories": 2, "tested": 1, "preserved": 1, "untested": ["S-09.01.01 A story"]}


def test_a_pending_test_that_fails_on_the_baseline_still_fails_even_when_allowed(tmp_path):
    assert compare_pending(tmp_path, allow(f"pending/F-09.01-x.spec.ts :: {PENDING}"), legacy_fails=True)[0] == 1


def test_an_allow_list_entry_without_a_reason_or_a_review_url_or_naming_a_test_outside_pending_fails(tmp_path):
    status, out = compare_pending(tmp_path / "a", allow(f"pending/F-09.01-x.spec.ts :: {PENDING}", f"    approval: {APPROVAL}\n"))
    assert status == 1 and "pending allow-list #1" in out and "missing reason" in out
    assert compare_pending(tmp_path / "b", allow(f"pending/F-09.01-x.spec.ts :: {PENDING}", "    reason: r\n    approval: pending\n"))[0] == 1
    status, out = compare_pending(tmp_path / "c", allow(f"specs/F-09.01-x.spec.ts :: {LIVE}"))
    assert status == 1 and "pending allow-list #1" in out


def test_an_exception_does_not_excuse_a_pending_test_only_the_allow_list_can(tmp_path):
    exceptions = (f'exceptions:\n  - test: "pending/F-09.01-x.spec.ts :: {PENDING}"\n    kind: legacy-only\n'
                  f"    difference: D-01\n    reason: legacy only\n    approval: {APPROVAL}\n")
    status, out = compare_pending(tmp_path, "pending: []\n", exceptions=exceptions)
    assert status == 1 and "**pending**" in out and "Stale exceptions" in out


def test_an_allow_list_entry_no_pending_test_matches_is_reported_as_stale(tmp_path):
    status, out = compare_pending(tmp_path, allow(f"pending/F-09.01-x.spec.ts :: {PENDING}"), no_pending=True)
    assert status == 0 and "Stale pending allow-list entries" in out


def test_run_passes_the_allow_list_to_the_comparison_when_the_file_exists(tmp_path, monkeypatch):
    (tmp_path / "e2e").mkdir()
    (tmp_path / "e2e/targets.json").write_text(json.dumps({"targets": {"legacy": {}, "new": {}}}))
    (tmp_path / "e2e/pending-allowed.yaml").write_text(allow(f"pending/F-09.01-x.spec.ts :: {PENDING}"))
    out = tmp_path / "reports/parity"
    out.mkdir(parents=True)

    def fake_playwright(cmd, env=None, **kw):
        t = cmd[cmd.index("--project") + 1]
        pending = [("pending/F-09.01-x.spec.ts", PENDING, False)] if t == "legacy" else []
        Path(env["PLAYWRIGHT_JUNIT_OUTPUT_FILE"]).write_text(junit_files([("specs/F-09.01-x.spec.ts", LIVE, False), *pending]))
        return subprocess.CompletedProcess(cmd, 0)
    monkeypatch.setattr(pa.subprocess, "run", fake_playwright)
    monkeypatch.chdir(tmp_path)
    assert pa.main(["run"]) == 0                                        # the allow-list was read: the pending test is allowed
    (tmp_path / "e2e/pending-allowed.yaml").unlink()
    assert pa.main(["run"]) == 1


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


def test_a_comparison_of_no_tests_fails(tmp_path):
    (tmp_path / "l.xml").write_text(junit({}))
    (tmp_path / "n.xml").write_text(junit({}))
    (tmp_path / "one.xml").write_text(junit({SAME: "passed"}))
    run = lambda *a: subprocess.run([sys.executable, str(TOOL), "compare", *a], capture_output=True, text=True,
                                    cwd=tmp_path)
    empty = run("--result", "legacy=l.xml", "--result", "new=n.xml", "--summary", "s.md")
    assert empty.returncode == 1 and "No test was compared" in empty.stdout
    assert "Parity: FAILED" in (tmp_path / "s.md").read_text()
    assert run("--result", "legacy=one.xml", "--result", "new=one.xml").returncode == 0      # one test in parity passes


def test_init_copies_templates_without_overwriting(tmp_path):
    (tmp_path / "e2e").mkdir()
    (tmp_path / "e2e/targets.json").write_text("{}")
    r = subprocess.run([sys.executable, str(TOOL), "init", "--dir", str(tmp_path)], capture_output=True, text=True)
    assert r.returncode == 0
    assert (tmp_path / "e2e/targets.json").read_text() == "{}"
    for f in ("playwright.config.ts", "e2e/fixtures.ts", "e2e/drivers/driver.ts", "e2e/drivers/index.ts",
              "e2e/parity-exceptions.yaml", "e2e/pending-allowed.yaml"):
        assert (tmp_path / f).is_file(), f

    config = (tmp_path / "playwright.config.ts").read_text()
    assert "process.env[t.baseURLEnv]" in config                        # per-environment address override
    template = Path(TOOL).parents[1] / "templates/e2e/targets.json"
    assert json.loads(template.read_text())["targets"]["legacy"]["baseURLEnv"]


def test_init_from_a_copy_of_the_script_alone_fails_until_given_the_templates(tmp_path):
    # ci_setup.py vendors the script without its templates folder: init must not write nothing and pass
    alone = tmp_path / "ci" / "parity.py"
    alone.parent.mkdir()
    alone.write_text(TOOL.read_text())
    out = tmp_path / "app"
    r = subprocess.run([sys.executable, str(alone), "init", "--dir", str(out)], capture_output=True, text=True)
    assert r.returncode == 1
    assert "--templates" in r.stderr
    assert not (out / "playwright.config.ts").exists()
    r = subprocess.run([sys.executable, str(alone), "init", "--dir", str(out), "--templates", str(TOOL.parents[1] / "templates")],
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert (out / "playwright.config.ts").is_file() and (out / "e2e/fixtures.ts").is_file()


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
