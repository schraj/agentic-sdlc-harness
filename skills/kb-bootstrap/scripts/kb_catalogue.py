#!/usr/bin/env python3
"""Knowledge base catalogue: check every file's header, find duplicate knowledge files and
uncited records, and build TOC.md from the headers.

Usage:
  kb_catalogue.py <kb dir> [--code <legacy clone>] [--write-toc] [--json]

Header (YAML front matter, see references/kb-contract.md):
  kind: record | knowledge
  subject: <one entry of subjects.md>
  applies_to: [code path patterns]          # globs, relative to the code repo
  source: [what it was derived from]        # path:line@commit, commit, GH#n, owner/repo#n, page URL
  model: <model id that produced it>
  knowledge only:
    aspect: <one of ASPECTS>                # one knowledge file per (subject, aspect)
    true_at: <commit of the code it was true at>
    consolidates: [records it draws on]     # KB-relative paths; may be empty ([]) when none exist yet

Checks (exit 1 if any fails):
  - every .md outside sources/raw, except README.md / TOC.md / subjects.md, has a valid header;
  - subjects.md exists and every subject used is listed in it;
  - at most one knowledge file per (subject, aspect);
  - every record is cited by the `consolidates` of some knowledge file;
  - every `consolidates` entry exists and is a record;
  - with --code: every applies_to pattern matches at least one file in the code clone.
Standard library only.
"""
from __future__ import annotations

import argparse
import fnmatch
import json
import re
import subprocess
import sys
from pathlib import Path

EXEMPT = {"README.md", "TOC.md", "subjects.md"}
KINDS = {"record", "knowledge"}
ASPECTS = {"overview", "architecture", "feature", "data", "access", "rules", "integration",
           "operations", "quality", "oddities", "tests", "requirements", "sources"}
RECORD_NAME = re.compile(r"^(\d+|[A-Za-z][A-Za-z0-9]*-[A-Za-z0-9.]+)(-[A-Za-z0-9.-]+)?\.md$")


def header(text: str) -> dict | None:
    """Leading '---' block as a flat dict: scalars, `[]`, and simple '- item' lists."""
    m = re.match(r"\A---\s*\n(.*?)\n---\s*(\n|\Z)", text, re.S)
    if not m:
        return None
    out, key = {}, None
    for line in m.group(1).splitlines():
        if re.match(r"^\s*#", line) or not line.strip():
            continue
        kv = re.match(r"^([A-Za-z_]+):\s*(.*?)\s*(\s#.*)?$", line)
        if kv and not line.startswith((" ", "\t")):
            key, val = kv.group(1), kv.group(2)
            out[key] = [] if val in ("", "[]") else val
        elif key is not None and re.match(r"^\s*-\s+", line):
            if not isinstance(out[key], list):
                out[key] = [out[key]]
            out[key].append(re.sub(r"^\s*-\s+", "", line).strip().strip('"').strip("'"))
    return out


def as_list(v) -> list[str]:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def subjects(kb: Path) -> list[str] | None:
    f = kb / "subjects.md"
    if not f.exists():
        return None
    # one subject per bullet: "- `slug`: description" or "- slug: description"
    return re.findall(r"^-\s+`?([a-z0-9][a-z0-9-]*)`?\s*[:—-]", f.read_text(), re.M)


def code_files(code: Path) -> list[str]:
    r = subprocess.run(["git", "ls-files"], cwd=code, capture_output=True, text=True)
    if r.returncode == 0:
        return r.stdout.splitlines()
    return [str(p.relative_to(code)) for p in code.rglob("*") if p.is_file()]


def matches(pattern: str, files: list[str]) -> bool:
    pat = pattern.split("@")[0].split(":")[0].rstrip("/")
    if any(ch in pat for ch in "*?["):
        return any(fnmatch.fnmatch(f, pat) for f in files)
    return any(f == pat or f.startswith(pat + "/") for f in files)


def scan(kb: Path, code: Path | None) -> dict:
    subj = subjects(kb)
    files = code_files(code) if code else None
    entries, problems = {}, {}
    for p in sorted(kb.rglob("*.md")):
        rel = p.relative_to(kb)
        if rel.parts[0].startswith(".") or rel.parts[:2] == ("sources", "raw") or str(rel) in EXEMPT:
            continue
        if rel.name in EXEMPT and len(rel.parts) > 1 and rel.parts[0] != "sources":
            continue  # a README inside a folder describes the folder, not knowledge
        text = p.read_text(encoding="utf-8", errors="replace")
        h = header(text)
        errs = []
        if h is None:
            problems[str(rel)] = ["no header"]
            continue
        kind = h.get("kind")
        if kind not in KINDS:
            errs.append(f"kind {kind!r} not record|knowledge" if kind else "missing kind")
        s = h.get("subject")
        if not s:
            errs.append("missing subject")
        elif subj is not None and s not in subj:
            errs.append(f"subject {s!r} not in subjects.md")
        if "applies_to" not in h:
            errs.append("missing applies_to")
        if not as_list(h.get("source")):
            errs.append("missing source")
        if not h.get("model"):
            errs.append("missing model")
        if kind == "knowledge":
            if h.get("aspect") not in ASPECTS:
                errs.append(f"aspect {h.get('aspect')!r} not one of {sorted(ASPECTS)}")
            if not h.get("true_at"):
                errs.append("missing true_at (commit the knowledge was true at)")
            if "consolidates" not in h:
                errs.append("missing consolidates")
        if kind == "record" and rel.parts[0] != "sources" and not RECORD_NAME.match(rel.name):
            errs.append("record not named by its number (<number>[-slug].md)")
        if files is not None:
            for pat in as_list(h.get("applies_to")):
                if not matches(pat, files):
                    errs.append(f"applies_to {pat!r} matches no file in the code")
        if errs:
            problems[str(rel)] = errs
        title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), rel.stem)
        entries[str(rel)] = {**h, "title": title}

    knowledge = {k: v for k, v in entries.items() if v.get("kind") == "knowledge"}
    records = {k for k, v in entries.items() if v.get("kind") == "record"}
    dup: dict[str, list[str]] = {}
    for k, v in knowledge.items():
        dup.setdefault(f"{v.get('subject')} / {v.get('aspect')}", []).append(k)
    duplicates = {key: sorted(v) for key, v in dup.items() if len(v) > 1}
    cited = set()
    for k, v in knowledge.items():
        for c in as_list(v.get("consolidates")):
            c = c.split("#")[0].strip()
            cited.add(c)
            if c not in entries:
                problems.setdefault(k, []).append(f"consolidates {c!r}: no such file")
            elif c not in records:
                problems.setdefault(k, []).append(f"consolidates {c!r}: not a record")
    uncited = sorted(records - cited)
    return {"subjects_md": subj is not None, "subjects": subj or [], "entries": entries,
            "problems": problems, "duplicates": duplicates, "uncited_records": uncited}


def toc(kb: Path, r: dict) -> str:
    out = ["# Table of contents", "",
           "Generated by `kb_catalogue.py --write-toc` from the files' headers. Do not edit by hand.", ""]
    by_subject: dict[str, list] = {}
    for path, h in r["entries"].items():
        by_subject.setdefault(h.get("subject") or "(no subject)", []).append((path, h))
    order = r["subjects"] + sorted(s for s in by_subject if s not in r["subjects"])
    for s in order:
        if s not in by_subject:
            continue
        out += [f"## {s}", "", "| File | Kind | Aspect | True at | Model |", "|---|---|---|---|---|"]
        for path, h in sorted(by_subject[s], key=lambda x: (x[1].get("kind") != "knowledge", x[0])):
            out.append(f"| [{h['title']}]({path}) | {h.get('kind', '?')} | {h.get('aspect', '')} | "
                       f"{h.get('true_at', '')} | {h.get('model', '?')} |")
        out.append("")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kb")
    ap.add_argument("--code", help="legacy code clone, to check applies_to patterns")
    ap.add_argument("--write-toc", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    kb = Path(a.kb)
    r = scan(kb, Path(a.code) if a.code else None)
    if a.write_toc:
        (kb / "TOC.md").write_text(toc(kb, r) + "\n")
    if a.json:
        print(json.dumps({k: v for k, v in r.items() if k != "entries"}, indent=2))
    else:
        n_k = sum(1 for h in r["entries"].values() if h.get("kind") == "knowledge")
        n_r = sum(1 for h in r["entries"].values() if h.get("kind") == "record")
        print(f"files {len(r['entries']) + sum(1 for p in r['problems'] if p not in r['entries'])}  "
              f"knowledge {n_k}  records {n_r}  subjects.md {'present' if r['subjects_md'] else 'MISSING'} "
              f"({len(r['subjects'])} subjects)")
        print(f"files with header problems: {len(r['problems'])}")
        for f, errs in r["problems"].items():
            print(f"  BAD {f}: {'; '.join(errs)}")
        print(f"subjects with more than one knowledge file of an aspect: {len(r['duplicates'])}")
        for k, v in r["duplicates"].items():
            print(f"  DUP {k}: {', '.join(v)}")
        print(f"records no knowledge file cites: {len(r['uncited_records'])}")
        for f in r["uncited_records"]:
            print(f"  UNCITED {f}")
    bad = r["problems"] or r["duplicates"] or r["uncited_records"] or not r["subjects_md"]
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
