#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
"""Check contracts and evidence manifests, and gate a PR on them (see references/contract-format.md).

One contract and one evidence manifest per work item: .agent/contracts/<item>.yaml and .agent/evidence/<item>.yaml,
the file name equal to the contract's `item`. --item ITEM names both; --contract PATH names a contract file, and its
evidence is the file of the same name under .agent/evidence/ unless --evidence says otherwise.

  evidence_gate.py check-contract (--item ITEM | --contract PATH)
  evidence_gate.py tier [--base REF | --changed FILE ...] [--risk .agent/risk.yaml]
                                                       minimum tier the changed files require
  evidence_gate.py scaffold (--item ITEM | --contract PATH) [--evidence PATH]
                                                       evidence skeleton, one entry per criterion
  evidence_gate.py contracts --base REF                the contracts the branch adds or changes since the merge base
                                                       (a changed one only with a criterion and its evidence)
  evidence_gate.py gate [--item ITEM | --contract PATH] [--evidence PATH] [--risk …] [--junit GLOB ...]
                        [--no-results] [--base REF | --changed FILE ...] [--signoff LOGIN] [--summary FILE]

gate with --base and no --item or --contract gates every contract the branch adds or changes since the merge base
with `base`, and fails when there is none: a pull request that adds or changes no contract has no work item. A
changed contract counts only when it gains or changes a criterion and the evidence file gains an entry for that
criterion: touching an old contract is no work item.
contracts fails the same way. gate fails (exit 1) when a contract is invalid or its file name is not its item,
a criterion has no evidence or less than its tier and its own `evidence` list require, a cited test file or
artifact doesn't exist, a cited test has no passing result in the JUnit reports (every case of a parametrised
family must pass; with --no-results the title is only looked for in the source instead), the tier is below what
.agent/risk.yaml requires for the changed files, or a full-tier contract has no human sign-off (--signoff, the
login that added the `contract-approved` label; the CI action supplies it). --summary appends a markdown table
per contract (e.g. to $GITHUB_STEP_SUMMARY). Paths are relative to the current directory, which should be the repo root.
"""
from __future__ import annotations

import argparse
import glob
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

TIERS = ("light", "standard", "full")
KINDS = ("test", "artifact", "note")
TEST_KINDS = ("unit", "integration", "e2e", "manual")
RISK_FILE = ".agent/risk.yaml"
CONTRACTS_DIR = ".agent/contracts"
EVIDENCE_DIR = ".agent/evidence"


def load(path: str) -> dict:
    p = Path(path)
    if not p.is_file():
        raise SystemExit(f"{path}: not found")
    doc = yaml.safe_load(p.read_text(encoding="utf-8"))
    if not isinstance(doc, dict):
        raise SystemExit(f"{path}: expected a mapping at the top level")
    return doc


# ---------------------------------------------------------------- contract

def check_contract(c: dict) -> list[str]:
    errs = []
    for key in ("item", "title", "tier", "tier_reason", "criteria"):
        if not c.get(key):
            errs.append(f"contract: missing {key}")
    tier = c.get("tier")
    if tier and tier not in TIERS:
        errs.append(f"contract: tier must be one of {', '.join(TIERS)}, not {tier!r}")
    if tier == "full":
        for key in ("rollback", "data_checks"):
            if not c.get(key):
                errs.append(f"contract: full tier needs {key}")
    seen = set()
    for i, cr in enumerate(c.get("criteria") or []):
        cid = cr.get("id") if isinstance(cr, dict) else None
        where = f"criterion {cid or f'#{i + 1}'}"
        if not cid:
            errs.append(f"{where}: missing id")
            continue
        if cid in seen:
            errs.append(f"{where}: duplicate id")
        seen.add(cid)
        if not str(cr.get("text") or "").strip():
            errs.append(f"{where}: missing text")
        tests = cr.get("tests") or []
        if not tests:
            errs.append(f"{where}: no test plan")
        for t in tests:
            if not isinstance(t, dict) or t.get("kind") not in TEST_KINDS or not t.get("plan"):
                errs.append(f"{where}: each test needs kind ({'|'.join(TEST_KINDS)}) and plan")
        bad = [k for k in cr.get("evidence") or [] if k not in KINDS]
        if bad:
            errs.append(f"{where}: unknown evidence kinds {bad}")
        if tier in ("standard", "full") and not cr.get("evidence"):
            errs.append(f"{where}: {tier} tier needs the evidence kinds this criterion requires")
    return errs


def check_file_name(path: str, c: dict) -> list[str]:
    """The file name is the item: .agent/contracts/<item>.yaml."""
    name = Path(path).name
    if c.get("item") and name != f"{c['item']}.yaml":
        return [f"contract: file name {name} does not match item {c['item']!r} (expected {c['item']}.yaml)"]
    return []


def evidence_path(contract_path: str) -> str:
    return str(Path(EVIDENCE_DIR) / Path(contract_path).name)


# ---------------------------------------------------------------- risk rules

def glob_re(pattern: str) -> re.Pattern:
    out, i = "", 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out, i = out + "(?:.*/)?", i + 3
        elif pattern.startswith("**", i):
            out, i = out + ".*", i + 2
        elif pattern[i] == "*":
            out, i = out + "[^/]*", i + 1
        elif pattern[i] == "?":
            out, i = out + "[^/]", i + 1
        else:
            out, i = out + re.escape(pattern[i]), i + 1
    return re.compile(out + r"\Z")


def required_tier(risk: dict, files: list[str]) -> tuple[str, list[str]]:
    """Highest min_tier over the rules matching any changed file, with the reasons."""
    best, why = "light", []
    for rule in risk.get("rules") or []:
        tier = rule.get("min_tier")
        if tier not in TIERS:
            raise SystemExit(f"{RISK_FILE}: min_tier must be one of {', '.join(TIERS)}")
        pats = [glob_re(p) for p in rule.get("paths") or []]
        hits = [f for f in files if any(p.match(f) for p in pats)]
        if not hits:
            continue
        reason = f"{tier}: {', '.join(hits[:3])}{' …' if len(hits) > 3 else ''}"
        if rule.get("why"):
            reason += f" ({rule['why']})"
        if TIERS.index(tier) > TIERS.index(best):
            best, why = tier, [reason]
        elif tier == best and tier != "light":
            why.append(reason)
    return best, why


def git(*args) -> list[str]:
    r = subprocess.run(["git", *args], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit(f"git {' '.join(args)}: {r.stderr.strip()}")
    return r.stdout.split("\n")


def changed_files(base: str) -> list[str]:
    mb = git("merge-base", base, "HEAD")[0].strip()
    files = git("diff", "--name-only", mb) + git("ls-files", "--others", "--exclude-standard")
    return sorted({f for f in files if f})


def git_yaml(rev: str, path: str):
    """A YAML file as it is at `rev`, or None when it is not there or not YAML."""
    r = subprocess.run(["git", "show", f"{rev}:{path}"], capture_output=True, text=True)
    if r.returncode:
        return None
    try:
        return yaml.safe_load(r.stdout)
    except yaml.YAMLError:
        return None


def file_yaml(path: str):
    try:
        return yaml.safe_load(Path(path).read_text(encoding="utf-8")) if Path(path).is_file() else None
    except yaml.YAMLError:
        return None


def by_id(doc) -> dict:
    """The criteria of a contract or an evidence file by id."""
    crit = doc.get("criteria") if isinstance(doc, dict) else None
    return {str(c["id"]): c for c in crit or [] if isinstance(c, dict) and "id" in c}


def reopened(mb: str, contract: str) -> bool:
    """Whether the branch reopens a contract changed since the merge base: its parsed criteria gain or change at least
    one criterion id, and the branch's evidence file gains an entry for that id. A comment, a mode change, a title or
    an entry for an unchanged criterion is no work item. A contract the branch cannot parse counts (the gate says why)."""
    new = file_yaml(contract)
    if not isinstance(new, dict):
        return True
    old_c, new_c = by_id(git_yaml(mb, contract)), by_id(new)
    ids = {i for i, c in new_c.items() if old_c.get(i) != c}
    ev = evidence_path(contract)
    old_e, new_e = by_id(git_yaml(mb, ev)), by_id(file_yaml(ev))

    def entries(e: dict, i: str) -> list:
        items = (e.get(i) or {}).get("evidence")
        return items if isinstance(items, list) else []
    return any(any(x not in entries(old_e, i) for x in entries(new_e, i)) for i in ids)


def branch_contracts(base: str) -> list[str]:
    """The work items of the branch since the merge base with `base` (uncommitted files included): every contract it
    adds, and every contract it changes that it reopens (see `reopened`): a criterion added or changed, with an
    evidence entry for it. A contract only touched is no work item. A contract that came in by merging the base is not
    the branch's: it is not in the diff from the merge base. A contract renamed to a new item is added, whatever it
    cites: the reviewer judges whether that is new work."""
    mb = git("merge-base", base, "HEAD")[0].strip()

    def under(folder: str, flt: str) -> set[str]:
        files = git("diff", "--name-only", "--no-renames", f"--diff-filter={flt}", mb, "--", folder)
        if "A" in flt:
            files += git("ls-files", "--others", "--exclude-standard", "--", folder)
        return {f for f in files if f and Path(f).parent.as_posix() == folder and f.endswith(".yaml")}

    added, changed = under(CONTRACTS_DIR, "A"), under(CONTRACTS_DIR, "M")
    return sorted(added | {c for c in changed if reopened(mb, c)})


def no_contract(base: str) -> str:
    return (f"the branch adds or changes no contract under {CONTRACTS_DIR}/ since its merge base with {base}: "
            f"every pull request the gate runs on is a work item, with {CONTRACTS_DIR}/<item>.yaml (a changed contract "
            f"counts only when it gains or changes a criterion and {EVIDENCE_DIR}/<item>.yaml gains an entry for it)")


# ---------------------------------------------------------------- JUnit results

def junit_cases(patterns: list[str]) -> list[dict]:
    cases = []
    for pat in patterns:
        paths = sorted(glob.glob(pat, recursive=True))
        if not paths:
            raise SystemExit(f"--junit {pat}: no files match")
        for path in paths:
            for tc in ET.parse(path).getroot().iter("testcase"):
                status = "passed"
                for child, st in (("failure", "failed"), ("error", "failed"), ("skipped", "skipped")):
                    if tc.find(child) is not None:
                        status = st
                        break
                cases.append({"classname": tc.get("classname") or "", "name": tc.get("name") or "",
                              "file": tc.get("file") or "", "status": status})
    return cases


def name_matches(case_name: str, name: str) -> bool:
    """Exact, parameterized (name[..] / name(..)), nested title (… › name) or qualified (….name)."""
    n = case_name.strip()
    return (n == name or n.startswith(name + "[") or n.startswith(name + "(")
            or n.endswith(" › " + name) or n.endswith(" > " + name) or n.endswith("." + name))


SOURCE_SUFFIXES = (".ts", ".tsx", ".mts", ".cts", ".js", ".jsx", ".mjs", ".cjs", ".py", ".cs", ".java")


def path_matches(case: dict, path: str) -> bool:
    """Does a JUnit case come from this file? A file attribute or classname that carries a path or a source file's
    extension must name the file; only when neither does (a module or class name such as `tests.test_orders` or
    `App.Tests.OrdersTests`) does the file's stem decide. So `login.test.ts` in one report is never `login.spec.ts`."""
    named = False
    for attr in (case["file"], case["classname"]):
        a = attr.replace("\\", "/")
        if "/" in a or Path(a).suffix in SOURCE_SUFFIXES:
            named = True
            # on a folder boundary only: `mylogin.spec.ts` is not `login.spec.ts`
            if a and (path == a or path.endswith("/" + a) or a.endswith("/" + path)):
                return True
    if named:
        return False
    stem = Path(path).name.split(".")[0]
    return stem in case["classname"].split(".")


def test_result(cases: list[dict], path: str, name: str) -> str:
    """Over every case the cited name matches (a parametrised family included): failed if any failed,
    else skipped if any was skipped, else passed."""
    hits = [c for c in cases if name_matches(c["name"], name) and path_matches(c, path)]
    if not hits:
        return "no result"
    for status in ("failed", "skipped"):
        if any(c["status"] == status for c in hits):
            return status
    return "passed"


# ---------------------------------------------------------------- gate

def evidence_item(item) -> tuple[str, str]:
    if isinstance(item, dict):
        kinds = [k for k in KINDS if k in item]
        if len(kinds) == 1 and str(item[kinds[0]]).strip():
            return kinds[0], str(item[kinds[0]]).strip()
    return "", ""


def check_item(kind: str, value: str, cases: list[dict] | None) -> str | None:
    """None when the item holds up, else why not."""
    if kind == "artifact":
        return None if Path(value).is_file() else f"artifact {value} not found"
    if kind != "test":
        return None
    path, sep, name = value.partition("::")
    if not sep or not name.strip():
        return f"test {value!r}: write it as <path>::<test name>"
    path, name = path.strip(), name.strip()
    if not Path(path).is_file():
        return f"test file {path} not found"
    if cases is None:
        # No reports (--no-results, local use): the best we can do is find the title in the source.
        if name not in Path(path).read_text(encoding="utf-8", errors="replace"):
            return f"test {name!r} not found in {path}"
        return None
    # The reports decide: a title built at run time (parametrised, template literal) is found there, and an
    # invented one has no result.
    res = test_result(cases, path, name)
    return None if res == "passed" else f"test {value}: {res} in this run"


def gate(contract: dict, evidence: dict, *, cases: list[dict] | None, files: list[str] | None,
         risk: dict | None, signoff: str | None,
         design_approved_by: str | None = None) -> tuple[list[str], list[dict]]:
    errs = check_contract(contract)
    tier = contract.get("tier")
    if evidence.get("contract") != contract.get("item"):
        errs.append(f"evidence: contract is {evidence.get('contract')!r}, expected {contract.get('item')!r}")

    if files is not None and risk is not None:
        need, why = required_tier(risk, files)
        if tier in TIERS and TIERS.index(tier) < TIERS.index(need):
            errs.append(f"tier {tier} is below the {need} tier the changed files require: {'; '.join(why)}")
    if files is not None and RISK_FILE in files and not (tier == "full" and signoff):
        errs.append(f"{RISK_FILE} changed: needs a full-tier contract with human sign-off")
    # Sign-off for full tier: a human's contract-approved label, or (design-gated builds) the approved design:
    # the contract names the statements it enforces (`design`) and the design PR (`design_approval`), and the
    # gate is told (--design-approved-by) who approved that PR with a pull-request review in state APPROVED.
    # The CI action looks that review up; a label or a comment saying "approved" does not count.
    design_ok = bool(contract.get("design")) and bool(contract.get("design_approval")) and bool(design_approved_by)
    if tier == "full" and not signoff and not design_ok:
        errs.append("full tier: no sign-off (contract-approved label, or design + design_approval with an "
                    "APPROVED review on that PR by a design approver)")
    for legacy_key in ("architecture", "architecture_approval"):
        if legacy_key in contract:
            errs.append(f"contract field {legacy_key!r} was renamed: use 'design' / 'design_approval'")

    by_id = {}
    for e in evidence.get("criteria") or []:
        if isinstance(e, dict) and e.get("id"):
            if e["id"] in by_id:
                errs.append(f"evidence: duplicate entry for {e['id']}")
            by_id[e["id"]] = e
    crit_ids = [c.get("id") for c in contract.get("criteria") or [] if isinstance(c, dict)]
    for extra in sorted(set(by_id) - set(crit_ids)):
        errs.append(f"evidence: {extra} is not a contract criterion")

    rows = []
    for cr in contract.get("criteria") or []:
        if not isinstance(cr, dict) or not cr.get("id"):
            continue
        problems, good = [], []
        for item in (by_id.get(cr["id"]) or {}).get("evidence") or []:
            kind, value = evidence_item(item)
            if not kind:
                problems.append(f"unreadable evidence item {item!r}")
                continue
            why = check_item(kind, value, cases)
            if why:
                problems.append(why)
            else:
                good.append(kind)
        if not good:
            problems.append("no evidence")
        for kind in cr.get("evidence") or []:
            if good and kind not in good:
                problems.append(f"requires {kind} evidence")
        if tier == "standard" and good and not {"test", "artifact"} & set(good):
            problems.append("standard tier needs a test or artifact, not only notes")
        if tier == "full" and good and "test" not in good:
            problems.append("full tier needs a passing test")
        rows.append({"id": cr["id"], "text": str(cr.get("text", "")).strip(), "ok": not problems,
                     "evidence": good, "problems": problems})
        errs += [f"{cr['id']}: {p}" for p in problems]
    return errs, rows


def summary_md(contract: dict, rows: list[dict], errs: list[str], verified: bool) -> str:
    ok = not errs
    lines = [f"## Evidence gate: {'passed' if ok else 'FAILED'}", "",
             f"**{contract.get('item')}** {contract.get('title', '')} · tier **{contract.get('tier')}**"
             + ("" if verified else " · test results not checked (`--no-results`)"), "",
             "| Criterion | | Evidence | Problems |", "|---|---|---|---|"]
    for r in rows:
        text = r["text"].replace("|", "\\|").replace("\n", " ")
        lines.append(f"| **{r['id']}** {text[:120]} | {'✅' if r['ok'] else '❌'} | {', '.join(r['evidence']) or '—'} | "
                     + "<br>".join(p.replace("|", "\\|") for p in r["problems"]) + " |")
    row_ids = {r["id"] for r in rows}
    other = [e for e in errs if e.split(":")[0] not in row_ids]
    if other:
        lines += ["", "**Other problems**", ""] + [f"- {e}" for e in other]
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- CLI

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, *opts):
        p = sub.add_parser(name)
        if "contract" in opts:
            c = p.add_mutually_exclusive_group()
            c.add_argument("--item", help=f"the work item: {CONTRACTS_DIR}/<item>.yaml and {EVIDENCE_DIR}/<item>.yaml")
            c.add_argument("--contract", help=f"a contract file; its evidence defaults to {EVIDENCE_DIR}/<same name>")
        if "evidence" in opts:
            p.add_argument("--evidence")
        if "changes" in opts:
            p.add_argument("--risk", default=RISK_FILE)
            g = p.add_mutually_exclusive_group()
            g.add_argument("--base", help="base branch or commit; changed files are those since the merge base")
            g.add_argument("--changed", nargs="+", metavar="FILE", help="changed files, instead of --base")
        return p

    add("check-contract", "contract")
    add("tier", "changes")
    add("scaffold", "contract", "evidence")
    sub.add_parser("contracts").add_argument("--base", required=True, help="base branch or commit")
    g = add("gate", "contract", "evidence", "changes")
    g.add_argument("--junit", nargs="+", default=[], metavar="GLOB", help="JUnit XML reports from this run")
    g.add_argument("--no-results", action="store_true", help="don't require passing results (local, before tests ran)")
    g.add_argument("--signoff", help="login of the human who approved a full-tier contract")
    g.add_argument("--design-approved-by", help="login whose APPROVED review is on the contract's design_approval PR")
    g.add_argument("--summary", help="append a markdown summary to this file")
    a = ap.parse_args(argv)

    if a.cmd == "contracts":
        paths = branch_contracts(a.base)
        print("\n".join(paths) if paths else f"error: {no_contract(a.base)}")
        return 0 if paths else 1

    contract_path = (str(Path(CONTRACTS_DIR) / f"{a.item}.yaml") if getattr(a, "item", None)
                     else getattr(a, "contract", None))
    if a.cmd in ("check-contract", "scaffold") and not contract_path:
        ap.error(f"{a.cmd} needs --item or --contract")

    if a.cmd == "check-contract":
        c = load(contract_path)
        errs = check_file_name(contract_path, c) + check_contract(c)
        print("\n".join(errs) or "contract ok")
        return 1 if errs else 0

    files = None
    if a.cmd in ("tier", "gate"):
        files = a.changed if a.changed else changed_files(a.base) if a.base else None
    risk = load(a.risk) if a.cmd in ("tier", "gate") and Path(a.risk).is_file() else None

    if a.cmd == "tier":
        if files is None:
            ap.error("tier needs --base or --changed")
        need, why = required_tier(risk or {}, files)
        print(need + "".join(f"\n  {w}" for w in why) + ("" if risk else f"\n  (no {RISK_FILE})"))
        return 0

    if a.cmd == "scaffold":
        contract = load(contract_path)
        ev = a.evidence or evidence_path(contract_path)
        if Path(ev).exists():
            raise SystemExit(f"{ev} exists; edit it instead")
        skel = {"contract": contract.get("item"), "criteria": [
            {"id": c.get("id"), "evidence": [{k: "TODO"} for k in c.get("evidence") or ["test"]]}
            for c in contract.get("criteria") or [] if isinstance(c, dict)]}
        Path(ev).parent.mkdir(parents=True, exist_ok=True)
        Path(ev).write_text(yaml.safe_dump(skel, sort_keys=False, allow_unicode=True), encoding="utf-8")
        print(f"wrote {ev}")
        return 0

    if not a.junit and not a.no_results:
        ap.error("gate needs --junit reports, or --no-results to skip the result check")
    if contract_path:
        pairs = [(contract_path, a.evidence or evidence_path(contract_path))]
    elif a.base:
        pairs = [(p, evidence_path(p)) for p in branch_contracts(a.base)]
        if not pairs:
            msg = f"## Evidence gate: FAILED\n\n{no_contract(a.base)}\n"
            if a.summary:
                with open(a.summary, "a", encoding="utf-8") as f:
                    f.write(msg)
            print(msg + f"\nerror: {no_contract(a.base)}")
            return 1
    else:
        ap.error("gate needs --item or --contract, or --base to gate every contract the branch adds or changes")
    cases = None if a.no_results else junit_cases(a.junit)
    failed = False
    for cpath, epath in pairs:
        contract = load(cpath)
        errs, rows = gate(contract, load(epath), cases=cases, files=files, risk=risk, signoff=a.signoff,
                          design_approved_by=a.design_approved_by)
        errs = check_file_name(cpath, contract) + errs
        md = summary_md(contract, rows, errs, cases is not None)
        if a.summary:
            with open(a.summary, "a", encoding="utf-8") as f:
                f.write(md)
        print(md if not errs else md + "\n" + "\n".join(f"error: {e}" for e in errs))
        failed = failed or bool(errs)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
