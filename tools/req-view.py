#!/usr/bin/env python3
"""Generate one self-contained HTML page showing a run's requirements as a tree.

Published as a reference from a working setup; it has not been run from this
repository as-is.

Usage: req-view.py <app-checkout> <out.html> [--repo owner/name] [--commit SHA]

Reads <app>/requirements/requirements.json (epics > features > stories, with
questions, suspected bugs and discrepancies) and the Playwright specs under
<app>/e2e/specs (to count the tests that name each story). With --repo it also
reads the issue list with `gh` so each item links to its issue. The page names
the commit of the checkout it was built from (with -dirty if the checkout has
changes); --commit gives it instead.

Treat the page as private: it carries whatever the requirements carry, which
for a legacy application usually includes its names and hosts.
"""
import html
import json
import re
import subprocess
import sys
from pathlib import Path

app = Path(sys.argv[1])
out = Path(sys.argv[2])
repo = sys.argv[sys.argv.index("--repo") + 1] if "--repo" in sys.argv else None
commit = sys.argv[sys.argv.index("--commit") + 1] if "--commit" in sys.argv else None
if not commit:
    def _git(*args):
        r = subprocess.run(["git", "-C", str(app), *args], capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else None
    commit = _git("rev-parse", "--short", "HEAD")
    if commit and _git("status", "--porcelain"):
        commit += "-dirty"
    commit = commit or "unknown (not a git checkout)"

req = json.loads((app / "requirements" / "requirements.json").read_text())

# ---- tests naming each story ------------------------------------------------
ID = re.compile(r"\[((?:S|B|Q|D)-[\d.]+)\]")
TEST = re.compile(r"^\s*test(?:\.describe)?\(\s*([`'\"])(.*)")
tests = {}  # story id -> {"both": n, "legacy": n, "new": n}
for spec in sorted((app / "e2e" / "specs").rglob("*.spec.ts")):
    story = None
    for line in spec.read_text(errors="replace").splitlines():
        m = TEST.match(line)
        if not m:
            continue
        title = m.group(2)
        ids = [i for i in ID.findall(title) if i.startswith("S-")]
        if "test.describe(" in line:
            story = ids[0] if ids else story
            continue
        for sid in ids or ([story] if story else []):
            t = tests.setdefault(sid, {"both": 0, "legacy": 0, "new": 0})
            if "@legacy-only" in title:
                t["legacy"] += 1
            elif "@new-only" in title:
                t["new"] += 1
            else:
                t["both"] += 1

# ---- issue links ---------------------------------------------------------------
issues = {}
if repo:
    raw = subprocess.run(
        ["gh", "issue", "list", "-R", repo, "--state", "all", "--limit", "2000",
         "--json", "number,title,state"],
        capture_output=True, text=True, check=True).stdout
    for i in json.loads(raw):
        m = re.match(r"\[((?:E|F|S|B|Q|D)-[\d.]+)\]", i["title"])
        if m:
            issues.setdefault(m.group(1), (i["number"], i["state"]))  # newest wins

questions = {q["id"]: q for q in req["questions"]}
bugs = {b["id"]: b for b in req["suspected_bugs"]}
q_by_story = {}
for q in req["questions"]:
    for sid in q.get("blocks", []):
        q_by_story.setdefault(sid, []).append(q["id"])

def e(x):
    if isinstance(x, (list, tuple)):
        x = ", ".join(str(i) for i in x)
    return html.escape(str(x))


def link(rid):
    if rid in issues:
        n, _ = issues[rid]
        return f'<a class="iss" href="https://github.com/{repo}/issues/{n}" target="_blank" rel="noopener">#{n}</a>'
    return ""


LEVELS = ["high", "medium", "low"]


def level(x):
    """Sort position of a priority or severity; unknown values sort last."""
    return LEVELS.index(x) if x in LEVELS else len(LEVELS)


def chip(text, kind):
    return f'<span class="chip {html.escape(str(kind), quote=True)}">{e(text)}</span>'


def question_html(qid):
    q = questions.get(qid)
    if not q:
        return f"<li>{e(qid)}</li>"
    opts = "".join(f"<li>{e(o)}</li>" for o in q.get("options", []))
    return (f'<li class="q"><b>{e(qid)}</b> {chip(q["priority"], "p-" + q["priority"])} {link(qid)} '
            f'{e(q["question"])}<div class="ctx">{e(q.get("context", ""))}</div>'
            f'<ul class="opts">{opts}</ul></li>')


def bug_html(bid):
    b = bugs.get(bid)
    if not b:
        return f"<li>{e(bid)}</li>"
    return (f'<li class="b"><b>{e(bid)}</b> {chip(b["severity"], "p-" + b["severity"])} {link(bid)} '
            f'{e(b["title"])}<div class="ctx"><i>Legacy does:</i> {e(b["behavior"])}<br>'
            f'<i>Expected:</i> {e(b["expected"])}</div></li>')


def story_html(s):
    sid = s["id"]
    rel = s.get("related") or {}
    qs = sorted(set(rel.get("questions", [])) | set(q_by_story.get(sid, [])))
    bs = rel.get("bugs", [])
    t = tests.get(sid)
    n_tests = sum(t.values()) if t else 0
    flags = []
    if s["scope"] != "in":
        flags.append("out")
    if qs:
        flags.append("hasq")
    if bs:
        flags.append("hasb")
    if not n_tests and s["scope"] == "in":
        flags.append("notest")
    if s["confidence"] != "high":
        flags.append("lowconf")
    chips = []
    if s["scope"] != "in":
        chips.append(chip("out of scope", "out"))
    if t:
        chips.append(chip(f'{t["both"]} both', "ok") if t["both"] else "")
        if t["legacy"] or t["new"]:
            chips.append(chip(f'{t["legacy"]} legacy-only / {t["new"]} new-only', "warn"))
    elif s["scope"] == "in":
        chips.append(chip("no test names it", "bad"))
    if qs:
        chips.append(chip(f"{len(qs)} question" + ("s" if len(qs) > 1 else ""), "q"))
    if bs:
        chips.append(chip(f"{len(bs)} legacy bug" + ("s" if len(bs) > 1 else ""), "b"))
    if s["confidence"] != "high":
        chips.append(chip(f'confidence {s["confidence"]}', "warn"))
    ac = "".join(f"<li>{e(a)}</li>" for a in s["acceptance_criteria"])
    so = f' so that {e(s["so_that"])}' if s.get("so_that") else ""
    extra = ""
    if qs:
        extra += '<h5>Questions</h5><ul class="rel">' + "".join(question_html(q) for q in qs) + "</ul>"
    if bs:
        extra += '<h5>Legacy bugs</h5><ul class="rel">' + "".join(bug_html(b) for b in bs) + "</ul>"
    ev = ", ".join(e(x["ref"]) for x in s.get("evidence", [])[:6])
    return (f'<details class="story" data-flags="{" ".join(flags)}">'
            f'<summary><span class="id">{e(sid)}</span> {e(s["title"])} {" ".join(c for c in chips if c)} {link(sid)}</summary>'
            f'<div class="body"><p>As <b>{e(s["role"])}</b>, I want to {e(s["want"])}{so}.</p>'
            f'<h5>Acceptance criteria</h5><ol>{ac}</ol>{extra}'
            f'<p class="ev">Evidence: {ev}</p></div></details>')


parts = []
n_story = n_in = n_tested = 0
for ep in req["epics"]:
    feats = []
    ep_n = 0
    for f in ep["features"]:
        ss = "".join(story_html(s) for s in f["stories"])
        ep_n += len(f["stories"])
        for s in f["stories"]:
            n_story += 1
            if s["scope"] == "in":
                n_in += 1
                n_tested += 1 if tests.get(s["id"]) else 0
        feats.append(f'<details class="feature"><summary><span class="id">{e(f["id"])}</span> {e(f["title"])} '
                     f'<span class="count">{len(f["stories"])}</span> {link(f["id"])}</summary>'
                     f'<p class="sum">{e(f.get("summary", ""))}</p>{ss}</details>')
    parts.append(f'<details class="epic"><summary><span class="id">{e(ep["id"])}</span> {e(ep["title"])} '
                 f'<span class="count">{len(ep["features"])} features, {ep_n} stories</span> {link(ep["id"])}</summary>'
                 f'<p class="sum">{e(ep.get("summary", ""))}</p>{"".join(feats)}</details>')

linked_q = {q for qs in q_by_story.values() for q in qs}
loose_q = [q["id"] for q in req["questions"] if q["id"] not in linked_q]
all_q = "".join(question_html(q["id"]) for q in sorted(
    req["questions"], key=lambda q: level(q.get("priority"))))
all_b = "".join(bug_html(b["id"]) for b in sorted(
    req["suspected_bugs"], key=lambda b: level(b.get("severity"))))
all_d = "".join(
    f'<li><b>{e(x["id"])}</b> {link(x["id"])} {e(x["summary"])}<div class="ctx"><i>Code:</i> {e(x["code_behavior"])}<br>'
    f'<i>Documented:</i> {e(x["documented_behavior"])}<br><i>Recommendation:</i> {e(x["recommendation"])}</div></li>'
    for x in req["discrepancies"])

page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Requirements tree</title>
<style>
:root {{ --bg:#fff; --fg:#1b1b1b; --mut:#666; --line:#ddd; --card:#f6f6f4; --acc:#1f5fbf;
  --ok:#1d6b34; --okb:#e3f3e7; --warn:#7a5200; --warnb:#fbefd0; --bad:#9b1c1c; --badb:#fbe3e3; --qb:#e6ecfa; }}
@media (prefers-color-scheme: dark) {{ :root {{ --bg:#17181a; --fg:#e8e8e6; --mut:#9a9a98; --line:#333; --card:#202225; --acc:#8ab4ff;
  --ok:#8fd6a3; --okb:#173322; --warn:#f0c674; --warnb:#3a2f12; --bad:#ff9a9a; --badb:#3d1a1a; --qb:#1c2740; }} }}
body {{ background:var(--bg); color:var(--fg); font:15px/1.5 -apple-system,Segoe UI,Helvetica,Arial,sans-serif; margin:0; }}
main {{ max-width:1000px; margin:0 auto; padding:16px; }}
h1 {{ font-size:22px; margin:8px 0 2px; }} .meta {{ color:var(--mut); font-size:13px; }}
.bar {{ position:sticky; top:0; background:var(--bg); padding:10px 0; border-bottom:1px solid var(--line); z-index:2;
  display:flex; flex-wrap:wrap; gap:8px; align-items:center; }}
.bar input[type=search] {{ flex:1 1 220px; padding:6px 8px; border:1px solid var(--line); border-radius:6px; background:var(--card); color:var(--fg); }}
.bar label {{ font-size:13px; white-space:nowrap; }} .bar button {{ font-size:13px; padding:4px 8px; }}
nav.tabs {{ display:flex; gap:4px; margin:12px 0; flex-wrap:wrap; }}
nav.tabs button {{ border:1px solid var(--line); background:var(--card); color:var(--fg); padding:6px 12px; border-radius:6px; cursor:pointer; }}
nav.tabs button.on {{ border-color:var(--acc); color:var(--acc); font-weight:600; }}
details {{ border-left:2px solid var(--line); margin:4px 0 4px 6px; padding-left:10px; }}
details.epic {{ border-left-color:var(--acc); margin-left:0; }}
summary {{ cursor:pointer; padding:3px 0; }} details.epic > summary {{ font-size:17px; font-weight:600; }}
details.feature > summary {{ font-weight:600; }}
.id {{ font-family:ui-monospace,Menlo,monospace; font-size:12px; color:var(--mut); margin-right:4px; }}
.count {{ color:var(--mut); font-size:12px; font-weight:400; }} .sum {{ color:var(--mut); margin:2px 0 6px; }}
.body {{ background:var(--card); border-radius:6px; padding:8px 12px; margin:4px 0 8px; }}
.body h5 {{ margin:8px 0 2px; font-size:13px; }} .body ol,.body ul {{ margin:2px 0; padding-left:22px; }}
.ev {{ color:var(--mut); font-size:12px; word-break:break-word; }}
.chip {{ font-size:11px; padding:1px 6px; border-radius:9px; margin-left:3px; white-space:nowrap; }}
.chip.ok {{ background:var(--okb); color:var(--ok); }} .chip.warn {{ background:var(--warnb); color:var(--warn); }}
.chip.bad,.chip.p-high {{ background:var(--badb); color:var(--bad); }} .chip.q {{ background:var(--qb); color:var(--acc); }}
.chip.b,.chip.p-medium {{ background:var(--warnb); color:var(--warn); }} .chip.out,.chip.p-low {{ background:var(--card); color:var(--mut); border:1px solid var(--line); }}
a.iss {{ font-size:12px; color:var(--acc); text-decoration:none; margin-left:4px; }}
.ctx {{ color:var(--mut); font-size:13px; margin:2px 0; }} ul.opts {{ font-size:13px; }}
ul.rel, ul.flat {{ list-style:none; padding-left:0; }} ul.rel li, ul.flat li {{ margin:6px 0; padding:6px 8px; border:1px solid var(--line); border-radius:6px; }}
.hide {{ display:none; }}
</style></head><body><main>
<h1>Requirements tree</h1>
<div class="meta">{e(req["system"])} · requirements generated {e(req["generated"])} · {len(req["epics"])} epics,
{n_story} stories ({n_in} in scope, {n_tested} named by at least one end-to-end test) · {len(req["questions"])} questions ·
{len(req["suspected_bugs"])} suspected legacy bugs · {len(req["discrepancies"])} discrepancies. Private: do not share.</div>
<nav class="tabs">
<button data-tab="tree" class="on">Tree</button><button data-tab="qs">Questions ({len(req["questions"])})</button>
<button data-tab="bugs">Legacy bugs ({len(req["suspected_bugs"])})</button><button data-tab="disc">Discrepancies ({len(req["discrepancies"])})</button>
</nav>
<section id="tree">
<div class="bar"><input type="search" id="find" placeholder="Search stories (id, title, text)">
<label><input type="checkbox" class="flt" value="hasq"> has a question</label>
<label><input type="checkbox" class="flt" value="hasb"> has a legacy bug</label>
<label><input type="checkbox" class="flt" value="notest"> no test names it</label>
<label><input type="checkbox" class="flt" value="lowconf"> lower confidence</label>
<button id="open">Expand to stories</button><button id="shut">Collapse</button><span id="shown" class="count"></span></div>
{"".join(parts)}
</section>
<section id="qs" class="hide"><p class="sum">Questions for the owner, highest priority first. The context gives the builders' assumption.
{len(loose_q)} are not tied to a story.</p><ul class="flat">{all_q}</ul></section>
<section id="bugs" class="hide"><p class="sum">Defects the builders suspect in the legacy application, most severe first.</p><ul class="flat">{all_b}</ul></section>
<section id="disc" class="hide"><p class="sum">Where the legacy documentation or owner notes disagree with what the code does.</p><ul class="flat">{all_d}</ul></section>
<footer class="meta">Built from {e(app.name)} at commit {e(commit)}</footer>
</main><script>
const $=s=>document.querySelectorAll(s);
$('nav.tabs button').forEach(b=>b.onclick=()=>{{$('nav.tabs button').forEach(x=>x.classList.toggle('on',x===b));
  ['tree','qs','bugs','disc'].forEach(id=>document.getElementById(id).classList.toggle('hide',id!==b.dataset.tab));}});
function apply(){{
  const q=document.getElementById('find').value.trim().toLowerCase();
  const need=[...$('.flt')].filter(c=>c.checked).map(c=>c.value); let n=0;
  $('details.story').forEach(s=>{{const f=s.dataset.flags.split(' ');
    const ok=need.every(x=>f.includes(x))&&(!q||s.textContent.toLowerCase().includes(q));
    s.classList.toggle('hide',!ok); if(ok)n++;}});
  $('details.feature').forEach(f=>f.classList.toggle('hide',!f.querySelector('details.story:not(.hide)')));
  $('details.epic').forEach(p=>p.classList.toggle('hide',!p.querySelector('details.feature:not(.hide)')));
  const filtering=q||need.length;
  if(filtering)$('details.epic,details.feature').forEach(d=>d.open=true);
  document.getElementById('shown').textContent=filtering?n+' stories shown':'';
}}
document.getElementById('find').oninput=apply; $('.flt').forEach(c=>c.onchange=apply);
document.getElementById('open').onclick=()=>$('details.epic,details.feature').forEach(d=>d.open=true);
document.getElementById('shut').onclick=()=>$('details').forEach(d=>d.open=false);
</script></body></html>
"""
out.write_text(page)
print(f"wrote {out} ({len(page)//1024} KB): {n_story} stories, {n_in} in scope, {n_tested} named by a test, "
      f"{len(issues)} issue links")
