#!/usr/bin/env python3
"""Validate, merge, check, render and publish requirements.json (see references/requirements-format.md).

  req_tool.py validate FILE [--repo CLONE] [--kb KB]   structure + references; with --repo/--kb also resolves
                                                       every evidence ref (file exists, line in range)
  req_tool.py merge PART [PART ...] -o FILE [--renumber]
                                                       combine subagent parts; --renumber gives questions, bugs and
                                                       discrepancies one sequence and rewrites every mention
  req_tool.py dupes FILE                               likely duplicates, same-kind pairs first
  req_tool.py fold FILE KEEP DROP                      merge DROP into KEEP and rewrite every mention
  req_tool.py renumber FILE                            close gaps in Q/B/D numbering (refused after publish)
  req_tool.py render FILE [-o requirements.md]
  req_tool.py publish FILE --repo OWNER/REPO [--dry-run] [--delay 1.0]

publish creates GitHub issues labelled req:<kind>, links stories under features under epics as sub-issues,
and is idempotent: every body carries `<!-- req-id: X -->`, and existing issues are updated, not duplicated.
After a real publish it writes FILE's sibling `*.published.json`; merge --renumber refuses to run after that,
because published IDs must never change. Uses the gh CLI ($GH_BIN overrides it, for tests).
"""
from __future__ import annotations

import argparse
import difflib
import json
import os
import re
import subprocess
import sys
import time
from datetime import date
from pathlib import Path

CONF = ("high", "medium", "low")
KINDS = ("code", "doc", "tracker", "db", "system")
BASIS = ("code", "doc", "both", "db", "tracker", "system")
LABELS = {
    "epic": ("5319e7", "Requirements: epic"), "feature": ("1d76db", "Requirements: feature"),
    "story": ("0e8a16", "Requirements: user story"), "question": ("fbca04", "Open question for the business"),
    "bug": ("d73a4a", "Suspected bug found during reconciliation"),
    "discrepancy": ("e99695", "Code and documentation disagree"),
    "out-of-scope": ("cccccc", "Reachable in the system but not part of its own scope"),
}
SIDE = (("questions", "question", "Q"), ("suspected_bugs", "bug", "B"), ("discrepancies", "discrepancy", "D"))
# path[:lines][@sha] where lines is "12", "12-30" or a list like "17,27-45,82-96"
CODE_REF = re.compile(r"^(?P<path>[^@#:]+?)(?::(?P<lines>\d+(?:-\d+)?(?:\s*,\s*\d+(?:-\d+)?)*))?(?:@(?P<sha>[0-9a-fA-F]{6,40}))?$")


def stories(doc):
    for e in doc.get("epics", []):
        for f in e.get("features", []):
            for s in f.get("stories", []):
                yield s


def as_list(v):
    return v if isinstance(v, list) else [v] if v else []


def basis_of(s: dict) -> list[str]:
    """Declared basis, or derived from the evidence kinds."""
    if s.get("basis"):
        return as_list(s["basis"])
    kinds = {e.get("kind") for e in s.get("evidence") or []}
    if {"code", "doc"} <= kinds:
        return ["both"]
    return sorted(k for k in kinds if k)


# ------------------------------------------------------------------ validate
def validate(doc: dict) -> tuple[list[str], list[str]]:
    errs: list[str] = []
    warns: list[str] = []
    ids: dict[str, str] = {}

    def reg(i, kind, where):
        if not isinstance(i, str) or not i:
            errs.append(f"{where}: missing id")
        elif i in ids:
            errs.append(f"{where}: duplicate id {i} (also a {ids[i]})")
        else:
            ids[i] = kind

    def need(obj, keys, where):
        for k in keys:
            if obj.get(k) in (None, "", []):
                errs.append(f"{where}: missing {k}")

    def evidence(obj, where):
        ev = obj.get("evidence") or []
        if not ev:
            errs.append(f"{where}: no evidence")
        for e in ev:
            if e.get("kind") not in KINDS or not e.get("ref"):
                errs.append(f"{where}: bad evidence {e}")

    def one_of(obj, key, allowed, where):
        for v in as_list(obj.get(key)):
            if v not in allowed:
                errs.append(f"{where}: {key} '{v}' not in {'|'.join(allowed)}")

    need(doc, ("system", "code_commit", "generated", "epics"), "root")
    roles = {r.get("name") for r in doc.get("roles", [])}
    if not roles:
        warns.append("root: no roles table; contracts and E2E generation need canonical role names")
    for e in doc.get("epics", []):
        reg(e.get("id"), "epic", "epic")
        need(e, ("title", "features"), e.get("id", "epic"))
        for f in e.get("features", []):
            reg(f.get("id"), "feature", "feature")
            need(f, ("title", "stories"), f.get("id", "feature"))
            for s in f.get("stories", []):
                sid = s.get("id", "story")
                reg(s.get("id"), "story", "story")
                need(s, ("title", "role", "want", "acceptance_criteria", "confidence"), sid)
                evidence(s, sid)
                one_of(s, "confidence", CONF, sid)
                one_of(s, "basis", BASIS, sid)
                one_of(s, "scope", ("in", "out"), sid)
                if s.get("confidence") == "high" and any("(inferred)" in c for c in s.get("acceptance_criteria", [])):
                    warns.append(f"{sid}: has (inferred) criteria but confidence high")
                if roles:
                    for r in as_list(s.get("role")):
                        if r not in roles:
                            errs.append(f"{sid}: role '{r}' is not in the roles table")
    for key, kind, _p in SIDE:
        req = {"question": ("question", "context"), "bug": ("title", "behavior", "expected", "severity"),
               "discrepancy": ("summary", "code_behavior", "documented_behavior")}[kind]
        for x in doc.get(key, []):
            reg(x.get("id"), kind, kind)
            need(x, req, x.get("id", kind))
            evidence(x, x.get("id", kind))
            if kind == "bug":
                one_of(x, "severity", CONF, x.get("id"))
            if kind == "question":
                one_of(x, "priority", CONF, x.get("id"))
    for s in stories(doc):
        for k, kind in (("questions", "question"), ("discrepancies", "discrepancy"), ("bugs", "bug")):
            for r in (s.get("related") or {}).get(k, []):
                if ids.get(r) != kind:
                    errs.append(f"{s['id']}: related {k} {r} does not exist")
    for q in doc.get("questions", []):
        for r in q.get("blocks", []):
            if ids.get(r) != "story":
                errs.append(f"{q['id']}: blocks unknown story {r}")
    cov = doc.get("coverage") or {}
    for key in ("entry_points", "documents"):
        for c in cov.get(key, []):
            for r in c.get("covered_by", []):
                if r not in ids:
                    errs.append(f"coverage.{key} {c.get('ref')}: covered_by unknown id {r}")
            if not c.get("covered_by") and not c.get("note"):
                warns.append(f"coverage.{key} {c.get('ref')}: not covered and no note explaining why")
    for c in cov.get("crossings", []):
        if not c.get("resolved"):
            warns.append(f"coverage.crossings: unresolved {c.get('from')} -> {c.get('to')}: {c.get('note', '')}")
        for r in c.get("owner_items", []):
            if r not in ids:
                errs.append(f"coverage.crossings {c.get('from')} -> {c.get('to')}: owner item {r} does not exist")
    return errs, warns


def resolve_refs(doc: dict, repo: Path | None, kb: Path | None) -> list[str]:
    """Check that code refs point at real files and lines (at the cited commit when given) and that
    document refs exist in the KB. Returns errors."""
    errs, cache = [], {}

    def line_count(path: str, sha: str | None) -> int | None:
        key = (path, sha)
        if key not in cache:
            if sha:
                r = subprocess.run(["git", "-C", str(repo), "show", f"{sha}:{path}"], capture_output=True)
                cache[key] = r.stdout.count(b"\n") + (1 if r.stdout and not r.stdout.endswith(b"\n") else 0) if r.returncode == 0 else None
            else:
                f = repo / path
                cache[key] = f.read_bytes().count(b"\n") + 1 if f.is_file() else None
        return cache[key]

    items = list(stories(doc)) + [x for key, _k, _p in SIDE for x in doc.get(key, [])]
    for it in items:
        for e in it.get("evidence") or []:
            ref, kind = e.get("ref", ""), e.get("kind")
            if kind == "code" and repo:
                m = CODE_REF.match(ref.strip())
                if not m:
                    errs.append(f"{it['id']}: unparseable code ref '{ref}'")
                    continue
                n = line_count(m["path"].strip(), m["sha"])
                if n is None:
                    errs.append(f"{it['id']}: '{m['path']}' not found" + (f" at {m['sha']}" if m["sha"] else ""))
                elif m["lines"]:
                    last = max(int(x) for x in re.findall(r"\d+", m["lines"]))
                    if last > n:
                        errs.append(f"{it['id']}: line {last} beyond end of {m['path']} ({n} lines)")
            elif kind == "doc" and kb and ref.startswith("sources/"):
                errs += _doc_ref_errors(it["id"], ref, kb)
            elif kind == "db" and not re.match(r"^db:[^#\s]+#\S+", ref):
                errs.append(f"{it['id']}: db ref '{ref}' should look like db:<source>#<schema.object>")
    return errs


def _doc_ref_errors(item_id: str, ref: str, kb: Path) -> list[str]:
    """sources/... path must exist; a '#<requirement id>' suffix must occur in the document."""
    path, _, anchor = ref.partition("#")
    f = kb / path
    if not f.exists():
        return [f"{item_id}: document '{path}' not in the KB"]
    if anchor and anchor.strip() not in f.read_text(encoding="utf-8", errors="replace"):
        return [f"{item_id}: '{anchor}' does not occur in {path}"]
    return []


def check_coverage_docs(doc: dict, kb: Path) -> list[str]:
    return [e for c in (doc.get("coverage") or {}).get("documents", [])
            if str(c.get("ref", "")).startswith("sources/") for e in _doc_ref_errors("coverage", c["ref"], kb)]


# ------------------------------------------------------------------ merge
def _rewrite(obj, mapping: dict[str, str]):
    """Replace whole-word ID mentions in every string, list and dict value."""
    if not mapping:
        return obj
    pat = re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(mapping, key=len, reverse=True)) + r")\b")

    def walk(x):
        if isinstance(x, str):
            return pat.sub(lambda m: mapping[m.group(1)], x)
        if isinstance(x, list):
            return [walk(v) for v in x]
        if isinstance(x, dict):
            return {k: walk(v) for k, v in x.items()}
        return x
    return walk(obj)


def _all_ids(doc):
    ids = []
    for e in doc.get("epics", []):
        ids.append(e["id"])
        for f in e.get("features", []):
            ids.append(f["id"])
            ids += [s["id"] for s in f.get("stories", [])]
    ids += [x["id"] for key, _k, _p in SIDE for x in doc.get(key, [])]
    return ids


def merge(parts: list[dict], renumber: bool) -> dict:
    commits = {p.get("code_commit") for p in parts}
    if len(commits) > 1:
        raise SystemExit(f"parts were written against different commits: {sorted(commits)}")
    counters = {p: 0 for _k, _kind, p in SIDE}
    out = {k: parts[0].get(k) for k in ("system", "code_commit", "generated")}
    out.update({"roles": [], "epics": [], **{k: [] for k, _kind, _p in SIDE},
                "coverage": {"entry_points": [], "documents": [], "crossings": []}})
    role_names = set()
    for part in parts:
        if renumber:  # each part's own Q/B/D ids map to the next numbers in one global sequence
            mapping = {}
            for key, _kind, prefix in SIDE:
                for x in part.get(key, []):
                    counters[prefix] += 1
                    mapping[x["id"]] = f"{prefix}-{counters[prefix]:02d}"
            part = _rewrite(part, mapping)
        for r in part.get("roles", []):
            if r.get("name") not in role_names:
                role_names.add(r.get("name"))
                out["roles"].append(r)
        out["epics"] += part.get("epics", [])
        for key, _kind, _p in SIDE:
            out[key] += part.get(key, [])
        for k in ("entry_points", "documents", "crossings"):
            out["coverage"][k] += (part.get("coverage") or {}).get(k, [])
    ids = _all_ids(out)
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        raise SystemExit(f"id collision across parts (give parts separate ranges, or --renumber for Q/B/D): {dup[:10]}")
    return out


def _side_items(doc):
    return {x["id"]: (key, x) for key, _k, _p in SIDE for x in doc.get(key, [])}


def fold(doc: dict, keep: str, drop: str) -> dict:
    """Merge side item DROP into KEEP (same kind): evidence and story links move to KEEP, DROP's text is
    appended as a note, every mention of DROP is rewritten to KEEP, and lists are de-duplicated."""
    items = _side_items(doc)
    if keep not in items or drop not in items:
        raise SystemExit("fold works on questions, bugs and discrepancies; both ids must exist")
    (kkey, k), (dkey, d) = items[keep], items[drop]
    if kkey != dkey:
        raise SystemExit(f"{keep} and {drop} are different kinds")
    seen = {e["ref"] for e in k.get("evidence", [])}
    k["evidence"] = k.get("evidence", []) + [e for e in d.get("evidence", []) if e["ref"] not in seen]
    if kkey == "questions":
        k["blocks"] = list(dict.fromkeys(k.get("blocks", []) + d.get("blocks", [])))
    doc[dkey] = [x for x in doc[dkey] if x["id"] != drop]
    doc = _rewrite(doc, {drop: keep})
    for s in stories(doc):  # a story that linked both now lists KEEP twice
        for lst in (s.get("related") or {}).values():
            lst[:] = list(dict.fromkeys(lst))
    return doc


def renumber(doc: dict) -> dict:
    mapping = {}
    for key, _kind, prefix in SIDE:
        for n, x in enumerate(doc.get(key, []), 1):
            new = f"{prefix}-{n:02d}"
            if x["id"] != new:
                mapping[x["id"]] = new
    return _rewrite(doc, mapping)


# ------------------------------------------------------------------ dupes
def dupes(doc: dict, threshold: float = 0.75) -> list[tuple[str, str, str]]:
    items = [(x["id"], (x.get("title") or x.get("question") or x.get("summary") or "").lower(),
              {e["ref"].split("@")[0] for e in x.get("evidence") or [] if e.get("kind") == "code"})
             for key, _k, _p in SIDE for x in doc.get(key, [])]
    out = []
    for i, (a, ta, ra) in enumerate(items):
        for b, tb, rb in items[i + 1:]:
            ratio = difflib.SequenceMatcher(None, ta, tb).ratio()
            shared = ra & rb
            if ratio >= threshold or shared:
                out.append((a, b, f"title similarity {ratio:.2f}" + (f"; same code {sorted(shared)[0]}" if shared else "")))
    # same-kind pairs first (true duplicates); a bug and a question about the same code are usually both wanted
    return sorted(out, key=lambda t: (t[0][0] != t[1][0], -float(re.search(r"[\d.]+", t[2]).group())))


# ------------------------------------------------------------------ render
def _ev(items):
    return "; ".join(f"`{e['ref']}`" for e in items or [])


def story_md(s: dict) -> str:
    roles = " / ".join(as_list(s["role"]))
    lines = [f"**As** {roles}, **I can** {s['want']}" + (f", **so that** {s['so_that']}" if s.get("so_that") else "") + ".", "",
             "Acceptance criteria:"]
    lines += [f"- {c}" for c in s["acceptance_criteria"]]
    rel = s.get("related") or {}
    links = ", ".join(rel.get("questions", []) + rel.get("discrepancies", []) + rel.get("bugs", []))
    scope = " · **Out of scope (reachable)**" if s.get("scope") == "out" else ""
    lines += ["", f"Basis: {', '.join(basis_of(s))} · Confidence: {s['confidence']}{scope}" + (f" · Related: {links}" if links else ""),
              f"Evidence: {_ev(s.get('evidence'))}"]
    return "\n".join(lines)


def render(doc: dict) -> str:
    n = sum(1 for _ in stories(doc))
    # the knowledge base catalogue header (kb-bootstrap references/kb-contract.md); set "applies_to" in
    # requirements.json to the in-scope code folders, otherwise the header says it applies to everything
    applies = doc.get("applies_to") or ["**"]
    out = ["---", "kind: knowledge", "subject: system", "applies_to:", *[f'  - "{a}"' for a in applies],
           "source:", "  - requirements/requirements.json", f"  - commit {doc['code_commit']}",
           f"model: {doc.get('model', 'claude-opus-5-5')}", "aspect: requirements", f"true_at: {doc['code_commit']}",
           *(["consolidates:", *[f"  - {r}" for r in doc["consolidates"]]] if doc.get("consolidates") else ["consolidates: []"]),
           f"last_verified: {date.today().isoformat()}", "---", "",
           f"# Requirements: {doc['system']}", "",
           f"Code at `{doc['code_commit']}` · generated {doc['generated']} · {len(doc['epics'])} epics, {n} stories, "
           f"{len(doc.get('questions', []))} questions, {len(doc.get('suspected_bugs', []))} suspected bugs, "
           f"{len(doc.get('discrepancies', []))} discrepancies", ""]
    if doc.get("roles"):
        out += ["## Roles", "", "| Role | How the system identifies it |", "|---|---|"]
        out += [f"| {r['name']} | {r.get('identified_by', '')} |" for r in doc["roles"]] + [""]
    for e in doc["epics"]:
        out += [f"## {e['id']} {e['title']}", "", e.get("summary", ""), ""]
        for f in e["features"]:
            out += [f"### {f['id']} {f['title']}", "", f.get("summary", ""), ""]
            for s in f["stories"]:
                out += [f"#### {s['id']} {s['title']}", "", story_md(s), ""]
    if doc.get("questions"):
        order = {"high": 0, "medium": 1, "low": 2}
        out += ["## Open questions", ""]
        for q in sorted(doc["questions"], key=lambda q: order.get(q.get("priority"), 3)):
            pri = f" ({q['priority']} priority)" if q.get("priority") else ""
            out += [f"### {q['id']} {q['question']}{pri}", "", q["context"]]
            if q.get("options"):
                out += ["", "Options: " + " / ".join(q["options"])]
            out += ["", f"Blocks: {', '.join(q.get('blocks', [])) or '—'} · Evidence: {_ev(q.get('evidence'))}", ""]
    if doc.get("suspected_bugs"):
        out += ["## Suspected bugs", ""]
        for b in sorted(doc["suspected_bugs"], key=lambda b: CONF.index(b["severity"]) if b.get("severity") in CONF else 3):
            out += [f"### {b['id']} {b['title']} ({b['severity']})", "", f"- Where: {b.get('where', '')}",
                    f"- Behavior: {b['behavior']}", f"- Expected: {b['expected']}"]
            if b.get("reproduction"):
                out.append(f"- Reproduce: {b['reproduction']}")
            out += [f"- Evidence: {_ev(b.get('evidence'))}", ""]
    if doc.get("discrepancies"):
        out += ["## Discrepancies (code vs documents)", ""]
        for d in doc["discrepancies"]:
            out += [f"### {d['id']} {d['summary']}", "", f"- Code: {d['code_behavior']}",
                    f"- Documents: {d['documented_behavior']}"]
            if d.get("recommendation"):
                out.append(f"- Recommendation: {d['recommendation']}")
            out += [f"- Evidence: {_ev(d.get('evidence'))}", ""]
    cov = doc.get("coverage") or {}
    if any(cov.get(k) for k in ("entry_points", "documents", "crossings")):
        out += ["## Coverage", ""]
        for key, title in (("entry_points", "Entry points"), ("documents", "Documents")):
            if cov.get(key):
                done = sum(1 for c in cov[key] if c.get("covered_by"))
                out += [f"### {title}: {done}/{len(cov[key])} covered", "", "| Ref | Covered by | Note |", "|---|---|---|"]
                out += [f"| `{c['ref']}` | {', '.join(c.get('covered_by', [])) or '—'} | {c.get('note', '')} |" for c in cov[key]] + [""]
        if cov.get("crossings"):
            out += ["### Cross-area items", ""]
            out += [f"- {'✔' if c.get('resolved') else '✖'} {c.get('from')} → {c.get('to')}: {c.get('note', '')}" for c in cov["crossings"]]
            out.append("")
    return "\n".join(out).rstrip() + "\n"


# ------------------------------------------------------------------ publish
class GH:
    def __init__(self, repo: str, dry: bool, delay: float):
        self.repo, self.dry, self.delay = repo, dry, delay
        self.bin = os.environ.get("GH_BIN", "gh")
        self.log: list[str] = []

    # GitHub's secondary limits (about 80 content-creating requests a minute, 500 an hour) answer 403/429 with
    # "rate limit"; a large publish crosses them, so wait and retry instead of stopping half-way.
    BACKOFF = [60, 120, 240, 480, 900, 900]

    def call(self, *args, input_json=None, mutate=True):
        if self.dry and mutate:
            self.log.append(" ".join(args))
            return {}
        kw = {"input": json.dumps(input_json)} if input_json is not None else {"stdin": subprocess.DEVNULL}
        waits = [float(x) for x in os.environ["REQ_PUBLISH_BACKOFF"].split(",")] if os.environ.get("REQ_PUBLISH_BACKOFF") \
            else self.BACKOFF
        for attempt in range(len(waits) + 1):
            r = subprocess.run([self.bin, *args], capture_output=True, text=True, **kw)
            limited = r.returncode != 0 and re.search(r"rate limit|abuse|HTTP 429|retry later", r.stderr, re.I)
            if not limited or attempt == len(waits):
                break
            print(f"rate limited; waiting {waits[attempt]:.0f}s (attempt {attempt + 1})", file=sys.stderr)
            time.sleep(waits[attempt])
        if r.returncode != 0:
            raise RuntimeError(f"gh {' '.join(args[:3])} failed: {r.stderr.strip()[:300]}")
        if mutate:
            self._pace()
        return json.loads(r.stdout) if r.stdout.strip() else {}

    PER_MIN, PER_HOUR = 70, 450  # proactive pacing under the secondary limits, instead of hitting them

    def _pace(self):
        if self.delay:
            time.sleep(self.delay)
        now = time.time()
        self._stamps = [t for t in getattr(self, "_stamps", []) if now - t < 3600] + [now]
        minute = [t for t in self._stamps if now - t < 60]
        if len(minute) >= self.PER_MIN:
            time.sleep(60 - (now - minute[0]) + 1)
        if len(self._stamps) >= self.PER_HOUR:
            wait = 3600 - (now - self._stamps[0]) + 1
            print(f"pacing: {len(self._stamps)} writes this hour; waiting {wait:.0f}s", file=sys.stderr)
            time.sleep(wait)

    def sub_issue_ids(self, number) -> set:
        """ids of the issues already linked under issue `number` (empty for issues not created yet)."""
        if self.dry and str(number).startswith("new:"):
            return set()
        r = self.call("api", f"repos/{self.repo}/issues/{number}/sub_issues?per_page=100", mutate=False)
        return {i.get("id") for i in r} if isinstance(r, list) else set()

    def existing(self) -> dict[str, dict]:
        """req-id -> {number, id} for issues already published (any state)."""
        found, page = {}, 1
        while True:
            batch = self.call("api", f"repos/{self.repo}/issues?state=all&per_page=100&page={page}", mutate=False)
            if not batch:
                return found
            for i in batch:
                m = re.search(r"<!-- req-id: (\S+) -->", i.get("body") or "")
                if m and "pull_request" not in i:
                    found[m.group(1)] = {"number": i["number"], "id": i["id"], "title": i.get("title"), "body": i.get("body")}
            if len(batch) < 100:
                return found
            page += 1


def issue_body(kind: str, item: dict, parent: str | None, numbers: dict) -> str:
    ref = lambda r: f"#{numbers[r]['number']} ({r})" if r in numbers else r  # noqa: E731
    if kind == "story":
        body = story_md(item)
        rel = item.get("related") or {}
        linked = [ref(r) for r in rel.get("questions", []) + rel.get("discrepancies", []) + rel.get("bugs", [])]
        if linked:
            body += "\n\nLinked: " + ", ".join(linked)
    elif kind in ("epic", "feature"):
        body = item.get("summary", "")
    elif kind == "question":
        body = item["context"] + ("\n\nOptions:\n" + "\n".join(f"- {o}" for o in item["options"]) if item.get("options") else "")
        if item.get("assumption"):  # what the build proceeds on until the business answers
            body += f"\n\n**Assumption (the build proceeds on this):** {item['assumption']}"
        if item.get("priority"):
            body += f"\n\nPriority: {item['priority']}"
        if item.get("blocks"):
            # plain ids: side items are created before stories, so resolving these would force a second PATCH per item
            body += "\n\nBlocks: " + ", ".join(item["blocks"])
        body += f"\n\nEvidence: {_ev(item.get('evidence'))}"
    elif kind == "bug":
        body = (f"**Where:** {item.get('where', '')}\n\n**Behavior:** {item['behavior']}\n\n**Expected:** {item['expected']}\n\n"
                f"**Severity:** {item['severity']}" + (f"\n\n**Reproduce:** {item['reproduction']}" if item.get("reproduction") else "")
                + f"\n\nEvidence: {_ev(item.get('evidence'))}")
    else:  # discrepancy
        body = (f"**Code:** {item['code_behavior']}\n\n**Documents:** {item['documented_behavior']}"
                + (f"\n\n**Recommendation:** {item['recommendation']}" if item.get("recommendation") else "")
                + f"\n\nEvidence: {_ev(item.get('evidence'))}")
    if parent:
        body += f"\n\nParent: {ref(parent)}"
    return f"{body}\n\n<!-- req-id: {item['id']} -->"


def _title(item):
    return f"[{item['id']}] {item.get('title') or item.get('question') or item.get('summary')}"[:250]


def publish(doc: dict, gh: GH) -> dict:
    gh.call("label", "create", "current-part", "--repo", gh.repo, "--color", "1d76db", "--description",
            "Bears on the part being rebuilt now", "--force")
    for name, (color, desc) in LABELS.items():
        gh.call("label", "create", f"req:{name}", "--repo", gh.repo, "--color", color, "--description", desc, "--force")
    numbers = gh.existing()
    # Side items first: stories link to them, so creating them first lets every story body resolve on creation
    # and pass 2 has nothing to PATCH. (Before, ~3 mutations per issue crossed GitHub's ~500/hour content limit.)
    plan = [(kind, x, None) for key, kind, _p in SIDE for x in doc.get(key, [])]  # (kind, item, parent id)
    for e in doc["epics"]:
        plan.append(("epic", e, None))
        for f in e["features"]:
            plan.append(("feature", f, e["id"]))
            plan += [("story", s, f["id"]) for s in f["stories"]]

    stats = {"created": 0, "updated": 0, "linked": 0}
    # Pass 1 creates missing issues with as much of the final body as can be resolved yet (parents come first).
    # Pass 2 writes only titles/bodies that changed (forward references, edits) and links every child not yet
    # linked under its parent, so a re-run after an interruption finishes the job.
    for kind, item, parent in plan:
        if item["id"] not in numbers:
            labels = [f"req:{kind}"] + (["req:out-of-scope"] if item.get("scope") == "out" else []) \
                + (["current-part"] if item.get("current_part") else [])  # questions bearing on the part being built
            title, body = _title(item), issue_body(kind, item, parent, numbers)
            r = gh.call("api", f"repos/{gh.repo}/issues", "-X", "POST", "--input", "-",
                        input_json={"title": title, "body": body, "labels": labels})
            numbers[item["id"]] = {"number": r.get("number", f"new:{item['id']}"), "id": r.get("id"), "new": True,
                                   "title": title, "body": body}
            stats["created"] += 1
    linked: dict = {}
    for kind, item, parent in plan:
        n = numbers[item["id"]]
        title, body = _title(item), issue_body(kind, item, parent, numbers)
        if (n.get("title"), n.get("body")) != (title, body):
            gh.call("api", f"repos/{gh.repo}/issues/{n['number']}", "-X", "PATCH", "--input", "-",
                    input_json={"title": title, "body": body})
            if not n.get("new"):
                stats["updated"] += 1
        if parent:
            p = numbers[parent]
            if parent not in linked:
                linked[parent] = gh.sub_issue_ids(p["number"])
            if n.get("id") in linked[parent] and n.get("id") is not None:
                continue
            try:
                gh.call("api", f"repos/{gh.repo}/issues/{p['number']}/sub_issues", "-X", "POST",
                        "--input", "-", input_json={"sub_issue_id": n["id"]})
                linked[parent].add(n.get("id"))
                stats["linked"] += 1
            except RuntimeError as e:  # sub-issues unavailable: the "Parent:" line in the body still links them
                print(f"warning: sub-issue link {item['id']} -> {parent}: {e}", file=sys.stderr)
    return stats


def marker(file: Path) -> Path:
    return file.with_suffix(".published.json")


# ------------------------------------------------------------------ cli
def _report(doc, errs, warns):
    for e in errs:
        print(f"ERROR {e}")
    for w in warns:
        print(f"WARN  {w}")
    n = sum(1 for _ in stories(doc))
    print(f"{'INVALID' if errs else 'OK'}: {len(doc.get('epics', []))} epics, {n} stories, "
          f"{len(doc.get('questions', []))} questions, {len(doc.get('suspected_bugs', []))} bugs, "
          f"{len(doc.get('discrepancies', []))} discrepancies; {len(warns)} warnings")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("validate")
    p.add_argument("file")
    p.add_argument("--repo", help="code clone, to resolve code refs")
    p.add_argument("--kb", help="knowledge base, to resolve sources/... refs")
    p = sub.add_parser("merge")
    p.add_argument("parts", nargs="+")
    p.add_argument("-o", "--out", required=True)
    p.add_argument("--renumber", action="store_true")
    p = sub.add_parser("dupes")
    p.add_argument("file")
    p = sub.add_parser("fold")
    p.add_argument("file")
    p.add_argument("keep")
    p.add_argument("drop")
    p = sub.add_parser("renumber")
    p.add_argument("file")
    p = sub.add_parser("render")
    p.add_argument("file")
    p.add_argument("-o", "--out")
    p = sub.add_parser("publish")
    p.add_argument("file")
    p.add_argument("--repo", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--delay", type=float, default=1.0)
    a = ap.parse_args(argv)

    if a.cmd == "merge":
        out = Path(a.out)
        if a.renumber and marker(out).exists():
            raise SystemExit(f"{out} has been published ({marker(out)}); published IDs must not be renumbered")
        doc = merge([json.loads(Path(p).read_text()) for p in a.parts], a.renumber)
        out.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        errs, warns = validate(doc)
        _report(doc, errs, warns)
        return 1 if errs else 0

    file = Path(a.file)
    doc = json.loads(file.read_text())
    errs, warns = validate(doc)
    if a.cmd == "validate":
        if a.repo or a.kb:
            errs += resolve_refs(doc, Path(a.repo) if a.repo else None, Path(a.kb) if a.kb else None)
        if a.kb:
            errs += check_coverage_docs(doc, Path(a.kb))
        _report(doc, errs, warns)
        return 1 if errs else 0
    if errs:
        _report(doc, errs, warns)
        return 1
    if a.cmd in ("fold", "renumber"):
        if a.cmd == "renumber" and marker(file).exists():
            raise SystemExit(f"{file} has been published; published IDs must not be renumbered")
        doc = fold(doc, a.keep, a.drop) if a.cmd == "fold" else renumber(doc)
        file.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        errs, warns = validate(doc)
        _report(doc, errs, warns)
        return 1 if errs else 0
    if a.cmd == "dupes":
        pairs = dupes(doc)
        for x, y, why in pairs:
            print(f"{x} ~ {y}: {why}")
        print(f"{len(pairs)} possible duplicate pairs")
        return 0
    if a.cmd == "render":
        text = render(doc)
        Path(a.out).write_text(text) if a.out else print(text)
        return 0
    gh = GH(a.repo, a.dry_run, 0 if a.dry_run else a.delay)
    stats = publish(doc, gh)
    if a.dry_run:
        print("\n".join(gh.log))
    else:
        marker(file).write_text(json.dumps({"repo": a.repo, "published": date.today().isoformat(), **stats}) + "\n")
    print(json.dumps(stats))
    return 0


if __name__ == "__main__":
    sys.exit(main())
