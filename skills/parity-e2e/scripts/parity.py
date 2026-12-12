#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
"""Run one E2E suite against several targets and compare the results (see references/parity-contract.md).

  parity.py init [--dir .] [--templates DIR]    copy the Playwright config, fixtures, driver interface and
                                                 targets/exceptions templates (never overwrites); DIR is the
                                                 skill's templates folder, needed when this script is a copy
  parity.py run [--targets legacy,new] [--config e2e/targets.json] [--out reports/parity] [--no-reset]
                [--compare-args "…"] [-- PLAYWRIGHT ARGS]
                                                 per target: reset, then `npx playwright test --project <t>`
                                                 with JUnit to <out>/<t>.xml; then compare (one target:
                                                 report its counts, exit 1 unless every test passed)
  parity.py compare --result NAME=JUNIT ... [--baseline NAME] [--exceptions e2e/parity-exceptions.yaml]
                    [--pending-allowed e2e/pending-allowed.yaml]
                    [--requirements requirements.json] [--summary FILE] [--json FILE]

compare classifies every test (baseline vs each other target) as parity, regression (baseline passes, the
other fails or lacks it), divergence (baseline fails, the other passes), broken (both fail) or not run
(skipped or missing on the baseline). A test under pending/ that only the baseline ran is "pending"; it
passes only when the pending allow-list names it (a spec moved to pending/ does not drop out of the comparison
unnoticed). It exits 1 when any non-parity result is not approved in the exceptions file or, for pending, in the
allow-list, or when it compares no test at all. With --requirements it also lists in-scope stories that no test
covers. Test titles carry story ids in brackets, e.g. "[S-02.01.03] Customer cancels an order › hides it from the open list".
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
STORY_ID = re.compile(r"\[([A-Za-z]+-[\w.-]+)\]")
KINDS = ("legacy-bug", "approved-change", "legacy-only", "new-only")
APPROVAL = re.compile(r"^https://github\.com/[\w.-]+/[\w.-]+/pull/\d+#pullrequestreview-\d+$")
FAILING = ("regression", "divergence", "broken", "not run")
SETUP_ERROR = re.compile(r"\bError: setup:")


# ---------------------------------------------------------------- results

def read_junit(path: str) -> dict[str, str]:
    """test key -> passed | failed | setup-failed | skipped. Key: '<file> :: <title path>'; a leading project name
    is dropped. setup-failed: a driver setup action (`given…`) threw an error starting `setup:`."""
    out = {}
    for tc in ET.parse(path).getroot().iter("testcase"):
        name = re.sub(r"^\[[^\]]+\] › ", "", (tc.get("name") or "").strip())
        key = f"{(tc.get('classname') or tc.get('file') or '').replace(chr(92), '/')} :: {name}"  # Windows runners report back-slashed paths
        status = "passed"
        for child, st in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped")):
            el = tc.find(child)
            if el is not None:
                status = st
                if st == "failed" and SETUP_ERROR.search(f"{el.get('message') or ''}\n{el.text or ''}"):
                    status = "setup-failed"
                break
        if out.get(key) in ("failed", "setup-failed"):   # retries or duplicates: any failure wins
            continue
        out[key] = status
    return out


def classify(base: str | None, other: str | None) -> str:
    if "setup-failed" in (base, other):   # the precondition couldn't be created: nothing was compared
        return "broken"
    if base in (None, "skipped"):
        return "not run"
    if base == "passed":
        return "parity" if other == "passed" else "regression"
    return "divergence" if other == "passed" else "broken"


def stories_in(key: str) -> list[str]:
    return STORY_ID.findall(key)


def match_exception(exceptions: list[dict], key: str) -> dict | None:
    """An exception names exactly one test by its full title (`<spec file> :: <title path>`), never a story id or a
    fragment, so one entry can excuse one test only."""
    for ex in exceptions:
        if str(ex.get("test") or "") == key:
            return ex
    return None


def load_exceptions(path: str | None) -> tuple[list[dict], list[str]]:
    if not path or not Path(path).is_file():
        return [], []
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    exs, errs = doc.get("exceptions") or [], []
    seen = set()
    for i, ex in enumerate(exs):
        where = f"exception #{i + 1} ({ex.get('test')})"
        if not ex.get("test") or " :: " not in str(ex.get("test")):
            errs.append(f"{where}: missing test (the full title, '<spec file> :: <title path>')")
        elif ex["test"] in seen:
            errs.append(f"{where}: a second entry for the same test")
        seen.add(ex.get("test"))
        if ex.get("kind") not in KINDS:
            errs.append(f"{where}: kind must be one of {', '.join(KINDS)}")
        for k in ("reason", "difference"):
            if not str(ex.get(k) or "").strip():
                errs.append(f"{where}: missing {k}")
        if not APPROVAL.match(str(ex.get("approval") or "")):
            errs.append(f"{where}: missing approval (the URL of the reviewer's approving pull-request review)")
    return exs, errs


def load_pending_allowed(path: str | None) -> tuple[list[dict], list[str]]:
    """The pending allow-list: `pending: [{test, reason, approval}]`. A missing file allows nothing."""
    if not path or not Path(path).is_file():
        return [], []
    doc = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    entries, errs, seen = doc.get("pending") or [], [], set()
    for i, en in enumerate(entries):
        where = f"pending allow-list #{i + 1} ({en.get('test')})"
        if not str(en.get("test") or "").startswith("pending/") or " :: " not in str(en.get("test")):
            errs.append(f"{where}: missing test (the full title, 'pending/<spec file> :: <title path>')")
        elif en["test"] in seen:
            errs.append(f"{where}: a second entry for the same test")
        seen.add(en.get("test"))
        if not str(en.get("reason") or "").strip():
            errs.append(f"{where}: missing reason")
        if not APPROVAL.match(str(en.get("approval") or "")):
            errs.append(f"{where}: missing approval (the URL of the reviewer's approving pull-request review)")
    return entries, errs


def compare(results: dict[str, dict[str, str]], baseline: str, exceptions: list[dict],
            stories: list[dict] | None = None, pending_allowed: list[dict] | None = None) -> dict:
    others = [t for t in results if t != baseline]
    keys = sorted(set().union(*[set(r) for r in results.values()]))
    rows, used, used_allowed = [], set(), set()
    for key in keys:
        statuses = {t: results[t].get(key) for t in results}
        classes = {t: classify(statuses[baseline], statuses[t]) for t in others}
        worst = next((c for c in FAILING if c in classes.values()), "parity")
        # a spec in e2e/pending/ is proven on the baseline before the new system builds its story (class
        # "pending" while the baseline passes it; a baseline failure fails the run). It passes the compare only
        # when the allow-list names it: the reviewer approves each test that waits there.
        allowed = None
        if key.startswith("pending/") and all(statuses[t] is None for t in others):
            worst = "pending" if statuses[baseline] == "passed" else "broken"
            if worst == "pending":
                allowed = next((en for en in pending_allowed or [] if str(en.get("test") or "") == key), None)
                if allowed:
                    used_allowed.add(id(allowed))
        ex = match_exception(exceptions, key) if worst not in ("parity", "pending") else None
        if ex:
            used.add(id(ex))
        rows.append({"test": key, "stories": stories_in(key), "statuses": statuses, "class": worst,
                     "approved": ex, "allowed": allowed})
    stale = [ex for ex in exceptions if id(ex) not in used]
    report = {"baseline": baseline, "targets": list(results), "rows": rows,
              "counts": {c: sum(r["class"] == c for r in rows) for c in ("parity", "pending") + FAILING},
              "unapproved": [r for r in rows if r["class"] != "parity" and not r["approved"] and not r["allowed"]],
              "stale_exceptions": stale,
              "stale_pending_allowed": [en for en in pending_allowed or [] if id(en) not in used_allowed]}
    if stories is not None:
        tested = {s for r in rows for s in r["stories"]}
        ok = {s for r in rows if r["class"] == "parity" or r["approved"] for s in r["stories"]}
        # a story is "tested" only by a compared test, not by a pending one
        tested = {s for r in rows if r["class"] != "pending" for s in r["stories"]}
        report["coverage"] = {
            "stories": len(stories), "tested": sum(s["id"] in tested for s in stories),
            "preserved": sum(s["id"] in ok for s in stories),
            "untested": [f"{s['id']} {s.get('title', '')}".strip() for s in stories if s["id"] not in tested]}
    return report


def in_scope_stories(path: str, epics: list[str] | None = None, exclude: list[str] | None = None) -> list[dict]:
    """In-scope stories of the epics being built (all epics when `epics` is not given), minus `exclude`
    (story or feature ids recorded as not built)."""
    doc = json.loads(Path(path).read_text(encoding="utf-8"))
    ex = set(exclude or [])
    return [s for e in doc.get("epics", []) if not epics or e.get("id") in epics
            for f in e.get("features", []) if f.get("id") not in ex
            for s in f.get("stories", []) if s.get("scope", "in") != "out" and s.get("id") not in ex]


def summary_md(rep: dict) -> str:
    c, ok = rep["counts"], not rep["unapproved"] and bool(rep["rows"])
    approved = sum(1 for r in rep["rows"] if r["approved"])
    lines = [f"## Parity: {'passed' if ok else 'FAILED'}", "",
             f"Baseline **{rep['baseline']}** vs {', '.join(f'**{t}**' for t in rep['targets'] if t != rep['baseline'])}: "
             f"{len(rep['rows'])} tests · {c['parity']} parity · {c['pending']} pending · {c['regression']} regression · "
             f"{c['divergence']} divergence · {c['broken']} broken · {c['not run']} not run · {approved} approved", ""]
    if not rep["rows"]:
        lines += ["No test was compared: a comparison of nothing proves nothing, so it fails.", ""]
    diff = [r for r in rep["rows"] if r["class"] != "parity"]
    if diff:
        lines += ["| Test | " + " | ".join(rep["targets"]) + " | Class | Approved |",
                  "|---|" + "---|" * len(rep["targets"]) + "---|---|"]
        for r in diff:
            ex, al = r["approved"], r.get("allowed")
            why = (f"{ex['kind']} ({ex['difference']}): {ex['reason']}" if ex
                   else f"pending, allowed: {al['reason']}" if al else "no")
            lines.append(f"| {r['test'].replace('|', '/')} | " + " | ".join(r["statuses"][t] or "missing" for t in rep["targets"])
                         + f" | {'' if ex or al else '**'}{r['class']}{'' if ex or al else '**'} | " + why + " |")
    if rep["stale_exceptions"]:
        lines += ["", "**Stale exceptions** (no difference matches them any more; remove them):", ""]
        lines += [f"- `{ex.get('test')}` {ex.get('kind')} ({ex.get('difference')})" for ex in rep["stale_exceptions"]]
    if rep.get("stale_pending_allowed"):
        lines += ["", "**Stale pending allow-list entries** (no pending test matches them any more; remove them):", ""]
        lines += [f"- `{en.get('test')}`" for en in rep["stale_pending_allowed"]]
    cov = rep.get("coverage")
    if cov:
        lines += ["", f"**Stories:** {cov['stories']} in scope · {cov['tested']} tested · {cov['preserved']} preserved "
                      f"(parity or approved) · {len(cov['untested'])} untested"]
        lines += [f"- untested: {u}" for u in cov["untested"][:50]]
        if len(cov["untested"]) > 50:
            lines.append(f"- … {len(cov['untested']) - 50} more")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- CLI

def cmd_compare(a) -> int:
    results = {}
    for spec in a.result:
        name, sep, path = spec.partition("=")
        if not sep:
            raise SystemExit(f"--result {spec}: write it as NAME=JUNIT_PATH")
        if not Path(path).is_file():
            raise SystemExit(f"--result {spec}: {path} not found")
        results[name] = read_junit(path)
    if len(results) < 2:
        raise SystemExit("compare needs at least two --result targets")
    baseline = a.baseline or next(iter(results))
    if baseline not in results:
        raise SystemExit(f"baseline {baseline} has no --result")
    exceptions, errs = load_exceptions(a.exceptions)
    pending_allowed, perrs = load_pending_allowed(a.pending_allowed)
    errs += perrs
    if errs:
        print("\n".join(f"error: {e}" for e in errs))
        return 1
    split = lambda v: [x.strip() for x in (v or "").split(",") if x.strip()] or None  # noqa: E731
    stories = in_scope_stories(a.requirements, split(a.epics), split(a.exclude)) if a.requirements else None
    rep = compare(results, baseline, exceptions, stories, pending_allowed)
    md = summary_md(rep)
    if a.summary:
        with open(a.summary, "a", encoding="utf-8") as f:
            f.write(md)
    if a.json:
        Path(a.json).write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
    print(md)
    return 1 if rep["unapproved"] or not rep["rows"] else 0


def cmd_init(a) -> int:
    root = Path(a.dir)
    templates = Path(a.templates) if a.templates else TEMPLATES
    if not templates.is_dir() or not any(p.is_file() for p in templates.rglob("*")):
        print(f"parity.py init: no templates at {templates}. This copy of the script has no templates folder beside it: "
              "pass --templates <the parity-e2e skill's templates folder>", file=sys.stderr)
        return 1
    for src in sorted(templates.rglob("*")):
        if src.is_dir():
            continue
        dst = root / src.relative_to(templates)
        if dst.exists():
            print(f"exists, kept: {dst}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
        print(f"wrote {dst}")
    print("next: npm i -D @playwright/test @axe-core/playwright && npx playwright install chromium; fill e2e/targets.json and the drivers")
    return 0


def split_args(text: str) -> list[str]:
    """Split an argument string. On Windows, backslashes are path separators (e.g. CI workspace paths), not
    escapes, so split without POSIX escaping and drop the quotes that mode keeps."""
    if os.name != "nt":
        return shlex.split(text)
    return [t[1:-1] if len(t) > 1 and t[0] == t[-1] and t[0] in "\"'" else t for t in shlex.split(text, posix=False)]


def cmd_run(a) -> int:
    cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
    targets = a.targets.split(",") if a.targets else list(cfg["targets"])
    unknown = [t for t in targets if t not in cfg["targets"]]
    if unknown:
        raise SystemExit(f"unknown targets {unknown}; {a.config} has {list(cfg['targets'])}")
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    pw_args = [x for x in a.playwright if x != "--"]
    for t in targets:
        reset = cfg["targets"][t].get("reset")
        if reset and not a.no_reset:
            print(f"== {t}: reset: {reset}", flush=True)
            if subprocess.run(reset, shell=True).returncode:
                raise SystemExit(f"{t}: reset failed; not testing against unknown data")
        junit = (out / f"{t}.xml").resolve()
        env = dict(os.environ, PLAYWRIGHT_JUNIT_OUTPUT_FILE=str(junit), PLAYWRIGHT_JUNIT_OUTPUT_NAME=str(junit))
        print(f"== {t}: playwright", flush=True)
        # On Windows npx is npx.cmd, which CreateProcess won't find by its bare name; which() honours PATHEXT.
        npx = shutil.which("npx") or "npx"
        subprocess.run([npx, "playwright", "test", "--project", t, "--reporter", "list,junit", *pw_args], env=env)
        if not junit.is_file():
            raise SystemExit(f"{t}: no JUnit report at {junit}; did Playwright start?")
    if len(targets) == 1:
        # One target: proving the baseline (or bringing up one driver). Nothing to compare; every test must pass.
        res = read_junit(str(out / f"{targets[0]}.xml"))
        counts = {s: sum(1 for v in res.values() if v == s) for s in ("passed", "failed", "setup-failed", "skipped")}
        print(json.dumps({"target": targets[0], **counts}))
        for k, v in sorted(res.items()):
            if v != "passed":
                print(f"  {v}: {k}")
        return 0 if res and counts["passed"] == len(res) else 1
    baseline = cfg.get("baseline", targets[0])
    if baseline not in targets:
        raise SystemExit(f"baseline {baseline} was not run")
    args = ["compare", "--baseline", baseline, *[f"--result={t}={out / f'{t}.xml'}" for t in targets],
            *split_args(a.compare_args or "")]
    if Path("e2e/parity-exceptions.yaml").is_file() and "--exceptions" not in args:
        args += ["--exceptions", "e2e/parity-exceptions.yaml"]
    if Path("e2e/pending-allowed.yaml").is_file() and "--pending-allowed" not in args:
        args += ["--pending-allowed", "e2e/pending-allowed.yaml"]
    return main(args)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--dir", default=".")
    p.add_argument("--templates", help="the templates folder (default: the one beside this script's folder)")
    p = sub.add_parser("run")
    p.add_argument("--targets")
    p.add_argument("--config", default="e2e/targets.json")
    p.add_argument("--out", default="reports/parity")
    p.add_argument("--no-reset", action="store_true")
    p.add_argument("--compare-args", help="extra compare options, e.g. \"--requirements r.json --summary s.md\"")
    p.add_argument("playwright", nargs=argparse.REMAINDER)
    p = sub.add_parser("compare")
    p.add_argument("--result", action="append", default=[], metavar="NAME=JUNIT")
    p.add_argument("--baseline")
    p.add_argument("--exceptions", default="e2e/parity-exceptions.yaml")
    p.add_argument("--pending-allowed", default="e2e/pending-allowed.yaml",
                   help="the reviewer-approved list of tests that may wait in e2e/pending/ (missing: none may)")
    p.add_argument("--requirements")
    p.add_argument("--epics", help="comma-separated epic ids being built; only their stories count as in scope")
    p.add_argument("--exclude", help="comma-separated feature or story ids recorded as not built")
    p.add_argument("--summary", help="append the markdown report to this file")
    p.add_argument("--json", help="write the full report as JSON")
    a = ap.parse_args(argv)
    return {"init": cmd_init, "run": cmd_run, "compare": cmd_compare}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
