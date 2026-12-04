#!/usr/bin/env python3
"""Ingest existing documentation and tracker items into the knowledge base, raw + markdown.

  ingest.py files --kb KB --origin NAME [--root DIR] [--exclude GLOB ...] PATH [PATH ...]
  ingest.py github-issues --kb KB --repo OWNER/REPO     issues and pull requests, with comments
  ingest.py mark --kb KB --item RAW_REF --status STATUS --note TEXT [--md MD_PATH]
  ingest.py docx-annotations FILE                      colour/highlight/strike runs and comments in a .docx
  ingest.py similar --kb KB [--threshold 0.85]          families of near-duplicate converted documents

files: raw originals go to KB/sources/raw/<origin>/<path relative to --root> unchanged; markdown goes to
KB/sources/md/<origin>/ with a provenance header. Paths keep their folder structure relative to --root
(default: the common parent of the given paths). Every item lands in KB/sources/manifest.json with one of
these statuses, so nothing is dropped silently:

  converted | copied | suspect | summarized | skipped-irrelevant | skipped | failed

`suspect` means a converter produced output that looks like markup rather than text (e.g. Word 2003 XML
echoed back); review those by hand and `mark` them. Embedded base64 images are removed from the markdown
(counted in the manifest), and likely secrets (passwords, connection strings) are redacted from the
markdown copy (counted in the manifest). Raw files are never modified.

Server-side page templates (.aspx, .jsp, .php, .cshtml, …) have their server blocks stripped and are
converted as HTML, so help pages written as templates arrive as prose rather than markup.

Conversion runs MarkItDown once for the whole batch through uv. $INGEST_CONVERTER (a command taking one file
path and printing markdown) replaces it, file by file.
"""
from __future__ import annotations

import argparse
import difflib
import fnmatch
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import zipfile
from datetime import date
from pathlib import Path

TEXT = {".md", ".markdown", ".txt", ".text", ".log"}
CONVERT = {".docx", ".doc", ".pdf", ".xlsx", ".xls", ".pptx", ".ppt", ".html", ".htm", ".rtf", ".csv",
           ".json", ".xml", ".msg", ".epub"}
# Server-side page templates: help pages and static content often live in them. Their markup is HTML plus
# server blocks, so strip the blocks and convert as HTML instead of copying markup verbatim.
TEMPLATES = {".aspx", ".ascx", ".master", ".asp", ".cshtml", ".vbhtml", ".jsp", ".jspx", ".php", ".erb",
             ".ejs", ".hbs", ".mustache", ".vm", ".ftl", ".xhtml", ".shtml"}
SERVER_BLOCK_RE = re.compile(r"<%.*?%>|<\?php.*?\?>|<#.*?#>|\{\{!--.*?--\}\}", re.S)
SKIP_DIRS = {".git", "node_modules", "bin", "obj", "packages"}
STATUSES = ("converted", "copied", "suspect", "summarized", "skipped-irrelevant", "skipped", "failed")

SECRET_PATTERNS = [
    # key=value / key: value forms, including inside connection strings
    re.compile(r"(?i)\b(password|passwd|pwd|secret|api[_-]?key|access[_-]?key|token)\b(\s*[:=]\s*)([^\s;\"'<>|]{3,})"),
]
IMAGE_RE = re.compile(r"!\[[^\]]*\]\(data:image/[^)]{20,}\)|data:image/[a-z+]+;base64,[A-Za-z0-9+/=]{40,}")

BATCH_CONVERTER = r'''
import json, sys
from markitdown import MarkItDown
md = MarkItDown()
for path in sys.argv[1:]:
    try:
        out = md.convert(path).text_content
        print(json.dumps({"path": path, "ok": True, "text": out}))
    except Exception as e:  # report and continue
        print(json.dumps({"path": path, "ok": False, "error": f"{type(e).__name__}: {e}"[:300]}))
'''


def provenance(source: str, ref: str, conf: str = "high", by: str = "doc-ingest") -> str:
    d = date.today().isoformat()
    return (f"---\nsource: {source}\nref: {ref}\ncaptured: {d}\nlast_verified: {d}\n"
            f"verified_by: {by}\nconfidence: {conf}\n---\n\n")


# ------------------------------------------------------------------ conversion helpers
def is_wordml(path: Path) -> bool:
    try:
        head = path.read_bytes()[:4000].decode("utf-8", errors="ignore")
    except OSError:
        return False
    return "<?xml" in head and ("w:wordDocument" in head or 'progid="Word.Document"' in head)


def wordml_to_text(path: Path) -> str:
    """Word 2003 XML (.doc/.xml saved as XML): paragraphs of w:t text; tables as rows of cells."""
    import html
    xml = path.read_text(encoding="utf-8", errors="replace")

    def para_text(p: str) -> str:
        return re.sub(r"<[^>]+>", "", "".join(re.findall(r"<w:t(?: [^>]*)?>(.*?)</w:t>", p, re.S)))

    out = []
    for block in re.findall(r"<w:tbl>.*?</w:tbl>|<w:p[ >].*?</w:p>", xml, re.S):
        if block.startswith("<w:tbl>"):  # tables become markdown tables, first row as header
            rows = [[" ".join(para_text(p) for p in re.findall(r"<w:p[ >].*?</w:p>", c, re.S)).replace("|", "/").strip()
                     for c in re.findall(r"<w:tc>.*?</w:tc>", r, re.S)]
                    for r in re.findall(r"<w:tr[ >].*?</w:tr>", block, re.S)]
            rows = [r for r in rows if any(r)]
            if rows:
                width = max(len(r) for r in rows)
                rows = [r + [""] * (width - len(r)) for r in rows]
                out.append("\n".join(["| " + " | ".join(rows[0]) + " |", "|" + "---|" * width]
                                     + ["| " + " | ".join(r) + " |" for r in rows[1:]]))
            continue
        text = para_text(block)
        style = re.search(r'<w:pStyle w:val="([^"]+)"', block)
        level = re.match(r"(?i)heading(\d)", style.group(1)) if style else None
        out.append(("#" * int(level.group(1)) + " " + text) if level and text.strip() else text)
    return html.unescape("\n\n".join(t for t in out if t.strip()))


def looks_like_markup(text: str) -> bool:
    s = text.lstrip()
    if s.startswith("<?xml") or s.startswith("<w:"):
        return True
    tags = len(re.findall(r"<[A-Za-z/][^>]{0,200}>", text))
    words = len(re.findall(r"[A-Za-z]{3,}", re.sub(r"<[^>]+>", " ", text)))
    return tags > 50 and tags > words


def sniff_text(path: Path) -> bool:
    try:
        data = path.read_bytes()[:8192]
        data.decode("utf-8")
        return b"\x00" not in data
    except (UnicodeDecodeError, OSError):
        return False


def clean(text: str) -> tuple[str, int, int]:
    """Drop embedded base64 images and redact likely secrets. Returns (text, images_dropped, redactions)."""
    images = 0

    def _img(_m):
        nonlocal images
        images += 1
        return f"[image {images} omitted]"

    text = IMAGE_RE.sub(_img, text)
    redactions = 0

    def _secret(m):
        nonlocal redactions
        # "key=value" is always a setting; "key: value" only when the value looks like a credential,
        # so prose such as "Password: must be 12 characters" survives.
        if "=" in m.group(2) or re.search(r"[\d!@#$%^&*()+\[\]{}]", m.group(3)):
            redactions += 1
            return m.group(1) + m.group(2) + "[REDACTED]"
        return m.group(0)

    for pat in SECRET_PATTERNS:
        text = pat.sub(_secret, text)
    return text, images, redactions


def run_converter(paths: list[Path]) -> dict[str, tuple[str | None, str]]:
    """path -> (markdown or None, error)."""
    results: dict[str, tuple[str | None, str]] = {}
    custom = os.environ.get("INGEST_CONVERTER")
    if custom:
        for p in paths:
            r = subprocess.run([*shlex.split(custom), str(p)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
            ok = r.returncode == 0 and r.stdout.strip()
            results[str(p)] = (r.stdout if ok else None, "" if ok else (r.stderr.strip() or "empty output")[-200:])
        return results
    if not paths:
        return results
    r = subprocess.run(["uv", "run", "--quiet", "--with", "markitdown[all]", "python", "-c", BATCH_CONVERTER,
                        *map(str, paths)], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    for line in r.stdout.splitlines():
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        results[d["path"]] = (d["text"] if d["ok"] and d["text"].strip() else None, d.get("error", "empty output"))
    for p in paths:
        results.setdefault(str(p), (None, f"converter crashed: {r.stderr.strip()[-200:]}"))
    return results


# ------------------------------------------------------------------ manifest
def load_manifest(kb: Path) -> dict:
    f = kb / "sources" / "manifest.json"
    return json.loads(f.read_text()) if f.exists() else {"items": {}}


def save_manifest(kb: Path, m: dict) -> None:
    f = kb / "sources" / "manifest.json"
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(m, indent=2, sort_keys=True) + "\n")


# ------------------------------------------------------------------ files
def iter_files(paths: list[str], excludes: list[str]):
    for p in map(Path, paths):
        files = sorted(f for f in p.rglob("*") if f.is_file()) if p.is_dir() else [p] if p.is_file() else []
        for f in files:
            parts = set(f.parts)
            if parts & SKIP_DIRS:
                continue
            if any(fnmatch.fnmatch(str(f), g) or fnmatch.fnmatch(f.name, g) or any(fnmatch.fnmatch(x, g) for x in f.parts)
                   for g in excludes):
                continue
            yield f


def cmd_files(a) -> int:
    kb = Path(a.kb)
    paths = [Path(p).resolve() for p in a.paths]
    root = Path(a.root).resolve() if a.root else Path(os.path.commonpath([p if p.is_dir() else p.parent for p in paths]))
    m = load_manifest(kb)
    counts = {s: 0 for s in STATUSES}
    plan = []  # (src, rel, raw_ref, kind)
    for f in iter_files([str(p) for p in paths], a.exclude or []):
        rel = f.resolve().relative_to(root)
        raw = kb / "sources" / "raw" / a.origin / rel
        raw.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, raw)
        ext = f.suffix.lower()
        kind = ("template" if ext in TEMPLATES
                else "text" if ext in TEXT or (ext not in CONVERT and sniff_text(f) and ext not in {".png", ".jpg", ".gif"})
                else "wordml" if ext in {".doc", ".xml"} and is_wordml(f)
                else "convert" if ext in CONVERT else "skip")
        plan.append((f, rel, str(raw.relative_to(kb)), kind))

    tmp = Path(tempfile.mkdtemp(prefix="ingest-"))
    as_html = {}  # template source -> stripped .html copy handed to the converter
    for i, (f, _, _, kind) in enumerate(plan):
        if kind == "template":
            h = tmp / f"{i}-{f.stem}.html"
            h.write_text(SERVER_BLOCK_RE.sub("", f.read_text(encoding="utf-8", errors="replace")), encoding="utf-8")
            as_html[f] = h
    converted = run_converter([f for f, _, _, k in plan if k == "convert"] + list(as_html.values()))
    shutil.rmtree(tmp, ignore_errors=True)
    for f, rel, raw_ref, kind in plan:
        if kind == "skip":
            m["items"][raw_ref] = {"status": "skipped", "note": f"unsupported type {f.suffix.lower() or '(none)'}; handle by hand and `mark`"}
            counts["skipped"] += 1
            continue
        if kind == "text":
            body, status, err = f.read_text(encoding="utf-8", errors="replace"), "copied", ""
        elif kind == "wordml":
            body, status, err = wordml_to_text(f), "converted", ""
        else:
            body, err = converted[str(as_html.get(f, f))]
            status = "converted"
        if body is None and kind == "template" and err == "empty output":
            # a page made only of controls and server code: nothing to read, not a conversion failure
            m["items"][raw_ref] = {"status": "skipped-irrelevant",
                                   "note": "server page template with no visible text after stripping server blocks"}
            counts["skipped-irrelevant"] += 1
            continue
        if body is None:
            m["items"][raw_ref] = {"status": "failed", "note": err}
            counts["failed"] += 1
            continue
        if looks_like_markup(body):
            status = "suspect"
        body, images, redactions = clean(body)
        md = kb / "sources" / "md" / a.origin / (str(rel) + ".md")
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(provenance("doc", raw_ref) + body, encoding="utf-8")
        item = {"status": status, "md": str(md.relative_to(kb)), "chars": len(body)}
        if kind == "wordml":
            item["note"] = "Word 2003 XML converted by text extraction (formatting lost)"
        if kind == "template":
            item["note"] = "server-side page template: server blocks stripped, converted as HTML"
        if status == "suspect":
            item["note"] = "output looks like markup, not text: review and convert by hand, then `mark`"
        if f.suffix.lower() == ".docx":
            try:
                rows, notes = docx_annotations(f)
                if rows or notes:
                    item["annotations"] = len(rows) + len(notes)  # step 5: review these with docx-annotations
            except (zipfile.BadZipFile, KeyError):
                pass
        if images:
            item["images_dropped"] = images
        if redactions:
            item["redactions"] = redactions
        m["items"][raw_ref] = item
        counts[status] += 1
    save_manifest(kb, m)
    print(json.dumps({k: v for k, v in counts.items() if v}))
    return 1 if counts["failed"] or counts["suspect"] else 0


def cmd_mark(a) -> int:
    kb = Path(a.kb)
    m = load_manifest(kb)
    if a.item not in m["items"]:
        raise SystemExit(f"{a.item} is not in the manifest")
    item = {"status": a.status, "note": a.note}
    if a.md:
        item["md"] = a.md
    m["items"][a.item] = item
    save_manifest(kb, m)
    print(json.dumps(item))
    return 0


# ------------------------------------------------------------------ github issues
def gh_json(*args: str):
    gh = shlex.split(os.environ.get("INGEST_GH", "gh"))  # override for tests
    r = subprocess.run([*gh, *args], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    if r.returncode != 0:
        raise SystemExit(f"gh {' '.join(args)} failed: {r.stderr.strip()}")
    return json.loads(r.stdout)


def issue_markdown(repo: str, i: dict, kind: str = "issue") -> str:
    labels = ", ".join(l["name"] for l in i.get("labels", [])) or "none"
    state = i["state"] + (f" {i['mergedAt'][:10]}" if i.get("mergedAt") else "")
    out = [f"# GH#{i['number']} ({'pull request' if kind == 'pr' else 'issue'}): {i['title']}", "",
           f"- State: {state}  ·  Labels: {labels}  ·  Opened {i['createdAt'][:10]} by {(i.get('author') or {}).get('login', '?')}",
           f"- URL: https://github.com/{repo}/{'pull' if kind == 'pr' else 'issues'}/{i['number']}", "",
           i.get("body") or "_(no description)_"]
    if i.get("files"):
        out += ["", "## Files changed", ""] + [f"- `{f['path']}` (+{f.get('additions', 0)} -{f.get('deletions', 0)})"
                                               for f in i["files"]]
    for c in i.get("comments", []):
        out += ["", f"## Comment by {(c.get('author') or {}).get('login', '?')} on {c['createdAt'][:10]}", "", c.get("body") or ""]
    for rv in i.get("reviews", []):
        if rv.get("body"):
            out += ["", f"## Review ({rv.get('state', '?')}) by {(rv.get('author') or {}).get('login', '?')}", "", rv["body"]]
    return "\n".join(out) + "\n"


def cmd_github_issues(a) -> int:
    """Issues and pull requests: merged PRs record behavior changes and who approved them."""
    kb = Path(a.kb)
    issues = gh_json("issue", "list", "--repo", a.repo, "--state", "all", "--limit", "5000",
                     "--json", "number,title,body,labels,state,createdAt,author,comments")
    prs = gh_json("pr", "list", "--repo", a.repo, "--state", "all", "--limit", "5000",
                  "--json", "number,title,body,labels,state,createdAt,mergedAt,author,comments,reviews,files")
    slug = a.repo.replace("/", "--")
    raw = kb / "sources" / "raw" / "github" / slug
    raw.mkdir(parents=True, exist_ok=True)
    (raw / "issues.json").write_text(json.dumps(issues, indent=2) + "\n")
    (raw / "pulls.json").write_text(json.dumps(prs, indent=2) + "\n")
    m = load_manifest(kb)
    outdir = kb / "sources" / "md" / "github" / slug
    outdir.mkdir(parents=True, exist_ok=True)
    for kind, items in (("issue", issues), ("pr", prs)):
        for i in items:
            md = outdir / f"{'pr-' if kind == 'pr' else ''}{i['number']:05d}.md"
            body, _, redactions = clean(issue_markdown(a.repo, i, kind))
            md.write_text(provenance("tracker", f"GH#{i['number']} ({a.repo})") + body, encoding="utf-8")
            item = {"status": "converted", "md": str(md.relative_to(kb)), "kind": kind}
            if redactions:
                item["redactions"] = redactions
            m["items"][f"GH#{i['number']} ({a.repo})"] = item
    save_manifest(kb, m)
    print(json.dumps({"issues": len(issues), "pull_requests": len(prs)}))
    return 0


# ------------------------------------------------------------------ docx annotations
def _run_text(run: str) -> str:
    """Run text, with symbol-font glyphs (check/cross marks etc.) shown as [Font U+XXXX], since they
    are private-use characters that converters drop."""
    font = re.search(r'<w:rFonts [^>]*w:ascii="([^"]+)"', run)
    out = []
    for sym in re.findall(r'<w:sym w:font="([^"]+)" w:char="([0-9A-Fa-f]+)"\s*/>', run):
        out.append(f"[{sym[0]} U+{sym[1].upper()}]")
    for t in re.findall(r"<w:t(?: [^>]*)?>(.*?)</w:t>", run, re.S):
        for ch in t:
            if ord(ch) == 0xF020:  # a space in symbol fonts
                out.append(" ")
            else:
                out.append(f"[{font.group(1) if font else 'symbol'} U+{ord(ch):04X}]" if 0xE000 <= ord(ch) <= 0xF8FF else ch)
    return "".join(out).strip()


def docx_annotations(path) -> tuple[list[tuple[int, str, str]], list[str]]:
    with zipfile.ZipFile(path) as z:
        doc = z.read("word/document.xml").decode("utf-8", errors="replace")
        comments = z.read("word/comments.xml").decode("utf-8", errors="replace") if "word/comments.xml" in z.namelist() else ""
    rows = []
    for para_i, para in enumerate(re.findall(r"<w:p[ >].*?</w:p>", doc, re.S), 1):
        for run in re.findall(r"<w:r[ >].*?</w:r>", para, re.S):
            text = _run_text(run)
            if not text:
                continue
            color = re.search(r'<w:color w:val="([0-9A-Fa-f]{6})"', run)
            hl = re.search(r'<w:highlight w:val="([^"]+)"', run)
            strike = re.search(r"<w:(?:d)?strike(?: w:val=\"(?:1|true|on)\")?\s*/>", run)
            marks = []
            if color and color.group(1).upper() not in ("000000", "auto"):
                marks.append(f"color #{color.group(1).upper()}")
            if hl:
                marks.append(f"highlight {hl.group(1)}")
            if strike:
                marks.append("strikethrough")
            if "[" in text and " U+" in text:
                marks.append("symbol glyph")
            if marks:
                rows.append((para_i, ", ".join(marks), text[:120]))
    notes = []
    for c in re.findall(r"<w:comment .*?</w:comment>", comments, re.S):
        who = re.search(r'w:author="([^"]*)"', c)
        notes.append(f"Comment ({who.group(1) if who else '?'}): " + " ".join(re.findall(r"<w:t(?: [^>]*)?>(.*?)</w:t>", c, re.S)))
    for kind in ("ins", "del"):
        n = len(re.findall(rf"<w:{kind} ", doc))
        if n:
            notes.append(f"Tracked changes: {n} {'insertions' if kind == 'ins' else 'deletions'}")
    return rows, notes


def cmd_docx_annotations(a) -> int:
    """Formatting that carries meaning: coloured, highlighted or struck-through runs, symbol glyphs,
    comments and tracked changes."""
    rows, notes = docx_annotations(a.file)
    print(f"# Annotations in {Path(a.file).name}\n")
    print("| Paragraph | Formatting | Text |\n|---|---|---|")
    for p, mk, t in rows:
        print(f"| {p} | {mk} | {t.replace('|', '/')} |")
    for n in notes:
        print(f"\n- {n}")
    return 0


# ------------------------------------------------------------------ near-duplicates
def cmd_similar(a) -> int:
    kb = Path(a.kb)
    docs = {}
    auto = {v["md"] for v in load_manifest(kb)["items"].values()
            if v.get("status") in ("converted", "copied") and v.get("md")}  # skip hand-written summaries
    for p in sorted((kb / "sources" / "md").rglob("*.md")):
        if auto and str(p.relative_to(kb)) not in auto:
            continue
        t = re.sub(r"\A---.*?---\s*", "", p.read_text(encoding="utf-8", errors="replace"), flags=re.S)
        docs[str(p.relative_to(kb))] = re.sub(r"\s+", " ", t)[:20000]
    names = list(docs)
    parent = {n: n for n in names}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, x in enumerate(names):
        for y in names[i + 1:]:
            lx, ly = len(docs[x]), len(docs[y])
            if not lx or not ly or min(lx, ly) / max(lx, ly) < a.threshold:
                continue
            sm = difflib.SequenceMatcher(None, docs[x], docs[y], autojunk=False)
            if sm.quick_ratio() >= a.threshold and sm.ratio() >= a.threshold:
                parent[find(y)] = find(x)
    families = {}
    for n in names:
        families.setdefault(find(n), []).append(n)
    groups = [g for g in families.values() if len(g) > 1]
    print(json.dumps({"families": groups}, indent=2))
    if a.diff:
        for g in groups:
            base = docs[g[0]].split(". ")
            for other in g[1:]:
                delta = [l for l in difflib.unified_diff(base, docs[other].split(". "), lineterm="", n=0)
                         if l[:1] in "+-" and not l.startswith(("+++", "---")) and l[1:].strip()]
                print(f"\n## {other} vs {g[0]}: {len(delta)} differing sentences")
                print("\n".join(d[:200] for d in delta[:40]))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("files")
    p.add_argument("--kb", required=True)
    p.add_argument("--origin", required=True, help="short name for where these came from, e.g. repo-docs, shared-drive")
    p.add_argument("--root", help="paths in the KB are relative to this (default: common parent of PATHs)")
    p.add_argument("--exclude", action="append", help="glob on path, file name or any folder name; repeatable")
    p.add_argument("paths", nargs="+")
    p.set_defaults(fn=cmd_files)
    p = sub.add_parser("github-issues")
    p.add_argument("--kb", required=True)
    p.add_argument("--repo", required=True)
    p.set_defaults(fn=cmd_github_issues)
    p = sub.add_parser("mark")
    p.add_argument("--kb", required=True)
    p.add_argument("--item", required=True, help="manifest key, e.g. sources/raw/repo-docs/x.vsd")
    p.add_argument("--status", required=True, choices=STATUSES)
    p.add_argument("--note", required=True)
    p.add_argument("--md", help="KB-relative path of a hand-written markdown summary")
    p.set_defaults(fn=cmd_mark)
    p = sub.add_parser("docx-annotations")
    p.add_argument("file")
    p.set_defaults(fn=cmd_docx_annotations)
    p = sub.add_parser("similar")
    p.add_argument("--kb", required=True)
    p.add_argument("--threshold", type=float, default=0.85)
    p.add_argument("--diff", action="store_true", help="also print how each member differs from the first")
    p.set_defaults(fn=cmd_similar)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
