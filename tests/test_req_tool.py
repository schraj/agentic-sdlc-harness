import copy
import json
import re
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "skills" / "reconcile" / "scripts" / "req_tool.py"
sys.path.insert(0, str(TOOL.parent))
import req_tool as rt  # noqa: E402

EV = [{"kind": "code", "ref": "Web/Orders.aspx.cs:42@abc123"}]
DOC = {
    "system": "Demo", "code_commit": "abc123", "generated": "2026-01-01",
    "epics": [{"id": "E-01", "title": "Ordering", "summary": "Place orders", "features": [
        {"id": "F-01.01", "title": "Place order", "summary": "", "stories": [
            {"id": "S-01.01.01", "title": "Submit order", "role": "Customer", "want": "submit a cart",
             "acceptance_criteria": ["When the cart is empty, Submit shows 'Cart is empty'."],
             "evidence": EV, "basis": "code", "confidence": "high",
             "related": {"questions": ["Q-01"], "bugs": ["B-01"]}}]}]}],
    "questions": [{"id": "Q-01", "question": "Should managers see all orders?", "context": "Today they do.",
                   "evidence": EV, "blocks": ["S-01.01.01"]}],
    "suspected_bugs": [{"id": "B-01", "title": "Crash on zero quantity", "where": "Orders page", "behavior": "500 error",
                        "expected": "validation message", "severity": "medium", "evidence": EV}],
    "discrepancies": [{"id": "D-01", "summary": "Tax", "code_behavior": "no tax", "documented_behavior": "8% tax", "evidence": EV}],
}


def test_valid_document_passes():
    errs, warns = rt.validate(DOC)
    assert errs == [] and any("no roles table" in w for w in warns)


def test_validation_catches_duplicates_dangling_refs_and_missing_evidence():
    bad = copy.deepcopy(DOC)
    s = bad["epics"][0]["features"][0]["stories"][0]
    s["related"]["questions"] = ["Q-99"]
    s["evidence"] = []
    bad["suspected_bugs"][0]["id"] = "Q-01"
    bad["questions"][0]["blocks"] = ["S-nope"]
    errs = "\n".join(rt.validate(bad)[0])
    assert "duplicate id Q-01" in errs
    assert "related questions Q-99 does not exist" in errs
    assert "S-01.01.01: no evidence" in errs
    assert "blocks unknown story S-nope" in errs


def test_render_includes_every_section():
    md = rt.render(DOC)
    assert md.startswith("---\nsource: code, doc\nref: requirements/requirements.json")
    for needle in ("# Requirements: Demo", "#### S-01.01.01 Submit order", "'Cart is empty'",
                   "## Open questions", "## Suspected bugs", "## Discrepancies", "`Web/Orders.aspx.cs:42@abc123`"):
        assert needle in md


def _fake_gh(tmp_path, existing=None, subs=None, rate_limit_once=False):
    """A gh stand-in that records calls and returns plausible API responses."""
    log = tmp_path / "gh.log"
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"n": 100, "existing": existing or [], "subs": subs or {}, "limit": rate_limit_once}))
    script = tmp_path / "gh"
    script.write_text(f"""#!{sys.executable}
import json, sys
st = json.load(open({str(state)!r}))
args = sys.argv[1:]
data = sys.stdin.read() if "--input" in args else ""
open({str(log)!r}, "a").write(json.dumps({{"args": args, "input": data}}) + "\\n")
if args[:1] == ["api"] and args[1].endswith("/issues") and "POST" in args and st["limit"]:
    st["limit"] = False; json.dump(st, open({str(state)!r}, "w"))
    sys.stderr.write("HTTP 403: You have exceeded a secondary rate limit"); sys.exit(1)
if args[:1] == ["api"] and "/sub_issues?" in args[1]:
    print(json.dumps([{{"id": i}} for i in st["subs"].get(args[1].split("/")[-2], [])]))
elif args[:1] == ["api"] and "issues?state=all" in args[1]:
    print(json.dumps(st["existing"] if args[1].endswith("&page=1") else []))
elif args[:1] == ["api"] and args[1].endswith("/issues") and "POST" in args:
    st["n"] += 1; json.dump(st, open({str(state)!r}, "w"))
    print(json.dumps({{"number": st["n"], "id": 9000 + st["n"]}}))
else:
    print("{{}}")
""")
    script.chmod(0o755)
    return script, log


def test_publish_creates_links_and_is_idempotent(tmp_path):
    f = tmp_path / "req.json"
    f.write_text(json.dumps(DOC))
    gh, log = _fake_gh(tmp_path)
    env = {**os.environ, "GH_BIN": str(gh)}
    r = subprocess.run([sys.executable, str(TOOL), "publish", str(f), "--repo", "o/r", "--delay", "0"],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    stats = json.loads(r.stdout.strip().splitlines()[-1])
    assert stats == {"created": 6, "updated": 0, "linked": 2}   # epic, feature, story, Q, B, D; story->feature, feature->epic
    calls = [json.loads(l) for l in log.read_text().splitlines()]
    story_patch = [c for c in calls if "PATCH" in c["args"] and "S-01.01.01" in c["input"]][0]
    body = json.loads(story_patch["input"])["body"]
    assert "<!-- req-id: S-01.01.01 -->" in body and "#104 (Q-01)" in body and "Parent: #102 (F-01.01)" in body

    # second run: everything already exists -> no creates, only updates, no new sub-issue links
    existing = [{"number": 101 + i, "id": 9101 + i, "body": f"x <!-- req-id: {rid} -->"}
                for i, rid in enumerate(["E-01", "F-01.01", "S-01.01.01", "Q-01", "B-01", "D-01"])]
    linked_already = {"101": [9102], "102": [9103]}                  # feature under epic, story under feature
    gh2, _ = _fake_gh(tmp_path / "second", existing, linked_already) if (tmp_path / "second").mkdir() is None else None
    r2 = subprocess.run([sys.executable, str(TOOL), "publish", str(f), "--repo", "o/r", "--delay", "0"],
                        capture_output=True, text=True, env={**os.environ, "GH_BIN": str(gh2)})
    assert json.loads(r2.stdout.strip().splitlines()[-1]) == {"created": 0, "updated": 6, "linked": 0}


def test_publish_waits_out_rate_limits_and_a_rerun_finishes_links_and_skips_unchanged(tmp_path):
    f = tmp_path / "req.json"
    f.write_text(json.dumps(DOC))
    (tmp_path / "a").mkdir()
    gh, log = _fake_gh(tmp_path / "a", rate_limit_once=True)
    env = {**os.environ, "GH_BIN": str(gh), "REQ_PUBLISH_BACKOFF": "0"}
    r = subprocess.run([sys.executable, str(TOOL), "publish", str(f), "--repo", "o/r", "--delay", "0"],
                       capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr
    assert "rate limited" in r.stderr and json.loads(r.stdout.strip().splitlines()[-1])["created"] == 6
    patched = [json.loads(l) for l in log.read_text().splitlines() if '"PATCH"' in l]
    assert len(patched) == 1                                          # only the story had a forward reference (Q-01)

    # interrupted earlier: all issues exist with final bodies, nothing linked yet -> rerun links, writes nothing else
    calls = [json.loads(l) for l in log.read_text().splitlines()]
    final = {}
    for c in calls:
        if c["input"]:
            d = json.loads(c["input"])
            if "body" in d:
                final[re.search(r"req-id: (\S+) -->", d["body"]).group(1)] = d
    ids = ["E-01", "F-01.01", "S-01.01.01", "Q-01", "B-01", "D-01"]
    existing = [{"number": 101 + i, "id": 9101 + i, "title": final[rid]["title"], "body": final[rid]["body"]}
                for i, rid in enumerate(ids)]
    (tmp_path / "b").mkdir()
    gh2, log2 = _fake_gh(tmp_path / "b", existing)
    r2 = subprocess.run([sys.executable, str(TOOL), "publish", str(f), "--repo", "o/r", "--delay", "0"],
                        capture_output=True, text=True, env={**os.environ, "GH_BIN": str(gh2)})
    assert json.loads(r2.stdout.strip().splitlines()[-1]) == {"created": 0, "updated": 0, "linked": 2}
    assert '"PATCH"' not in log2.read_text()


def test_publish_refuses_invalid_file(tmp_path):
    bad = copy.deepcopy(DOC)
    bad["epics"][0]["features"][0]["stories"][0]["evidence"] = []
    f = tmp_path / "req.json"
    f.write_text(json.dumps(bad))
    r = subprocess.run([sys.executable, str(TOOL), "publish", str(f), "--repo", "o/r", "--dry-run"], capture_output=True, text=True)
    assert r.returncode == 1 and "no evidence" in r.stdout


def test_roles_table_enforced_and_coverage_checked():
    doc = copy.deepcopy(DOC)
    doc["roles"] = [{"name": "Customer", "identified_by": "self-registered account"}]
    doc["coverage"] = {"entry_points": [{"ref": "Web/Orders.aspx", "covered_by": ["S-01.01.01"]},
                                        {"ref": "Web/Old.aspx"}, {"ref": "Web/X.aspx", "covered_by": ["S-nope"]}]}
    errs, warns = rt.validate(doc)
    assert errs == ["coverage.entry_points Web/X.aspx: covered_by unknown id S-nope"]
    assert any("Web/Old.aspx: not covered" in w for w in warns)
    doc["epics"][0]["features"][0]["stories"][0]["role"] = ["Customer", "Admin"]
    assert any("role 'Admin' is not in the roles table" in e for e in rt.validate(doc)[0])


def _part(prefix_story, q, b, text_mention):
    s = {"id": prefix_story, "title": "t", "role": "Customer", "want": "w", "acceptance_criteria": [f"see {b}"],
         "evidence": EV, "confidence": "high", "related": {"questions": [q], "bugs": [b]}}
    return {"system": "Demo", "code_commit": "abc123", "generated": "2026-01-01",
            "epics": [{"id": "E-" + prefix_story[-2:], "title": "e", "features": [{"id": "F-" + prefix_story[-2:], "title": "f", "stories": [s]}]}],
            "questions": [{"id": q, "question": "?", "context": text_mention, "evidence": EV, "blocks": [prefix_story]}],
            "suspected_bugs": [{"id": b, "title": "bug", "behavior": "x", "expected": "y", "severity": "low", "evidence": EV}]}


def test_merge_renumbers_side_items_and_rewrites_every_mention():
    a = _part("S-01", "Q-01", "B-01", "related to B-01")
    b = _part("S-02", "Q-01", "B-01", "same as B-01 in part b")     # same local ids in another part
    out = rt.merge([a, b], renumber=True)
    assert [q["id"] for q in out["questions"]] == ["Q-01", "Q-02"]
    assert [x["id"] for x in out["suspected_bugs"]] == ["B-01", "B-02"]
    s2 = out["epics"][1]["features"][0]["stories"][0]
    assert s2["related"] == {"questions": ["Q-02"], "bugs": ["B-02"]} and s2["acceptance_criteria"] == ["see B-02"]
    assert out["questions"][1]["context"] == "same as B-02 in part b"
    assert rt.validate(out)[0] == []


def test_merge_without_renumber_refuses_collisions_and_published_files(tmp_path):
    a, b = _part("S-01", "Q-01", "B-01", ""), _part("S-02", "Q-01", "B-01", "")
    import pytest
    with pytest.raises(SystemExit, match="id collision"):
        rt.merge([a, b], renumber=False)
    pa, pb, out = tmp_path / "a.json", tmp_path / "b.json", tmp_path / "requirements.json"
    pa.write_text(json.dumps(a)); pb.write_text(json.dumps(b))
    rt.marker(out).write_text("{}")
    r = subprocess.run([sys.executable, str(TOOL), "merge", str(pa), str(pb), "-o", str(out), "--renumber"],
                       capture_output=True, text=True)
    assert r.returncode != 0 and "must not be renumbered" in r.stderr


def test_resolve_refs_against_git_commit(tmp_path):
    repo = tmp_path / "repo"
    (repo / "Web").mkdir(parents=True)
    (repo / "Web" / "Orders.aspx.cs").write_text("\n".join(f"line {i}" for i in range(1, 51)) + "\n")
    subprocess.run(["git", "init", "-q"], cwd=repo, check=True)
    subprocess.run(["git", "add", "."], cwd=repo, check=True)
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x"], cwd=repo, check=True)
    sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=repo, capture_output=True, text=True).stdout.strip()
    kb = tmp_path / "kb"
    (kb / "sources/md").mkdir(parents=True)
    (kb / "sources/md/uc.md").write_text("x")
    doc = copy.deepcopy(DOC)
    s = doc["epics"][0]["features"][0]["stories"][0]
    s["evidence"] = [{"kind": "code", "ref": f"Web/Orders.aspx.cs:42@{sha[:7]}"}, {"kind": "doc", "ref": "sources/md/uc.md"},
                     {"kind": "code", "ref": f"Web/Orders.aspx.cs:3,10-12,40-50@{sha[:7]}"}]
    doc["suspected_bugs"][0]["evidence"] = [{"kind": "code", "ref": f"Web/Orders.aspx.cs:900@{sha[:7]}"},
                                            {"kind": "code", "ref": "Web/Missing.cs:1"}, {"kind": "db", "ref": "dbo.Proc"}]
    doc["questions"][0]["evidence"] = [{"kind": "doc", "ref": "sources/md/gone.md"}]
    errs = rt.resolve_refs(doc, repo, kb)
    assert len(errs) == 5, errs     # incl. D-01, whose fixture ref cites a commit that isn't in this repo
    assert any(e.startswith("D-01: 'Web/Orders.aspx.cs' not found at abc123") for e in errs)
    assert any("line 900 beyond end" in e for e in errs) and any("Missing.cs' not found" in e for e in errs)
    assert any("db ref 'dbo.Proc'" in e for e in errs) and any("gone.md' not in the KB" in e for e in errs)


def test_dupes_flags_similar_titles_and_shared_code():
    doc = copy.deepcopy(DOC)
    doc["suspected_bugs"].append({"id": "B-02", "title": "Crash on zero quantities", "behavior": "x", "expected": "y",
                                  "severity": "low", "evidence": [{"kind": "code", "ref": "Other.cs:1@abc123"}]})
    pairs = rt.dupes(doc)
    assert ("B-01", "B-02") in [(a, b) for a, b, _ in pairs]
    # Q-01, B-01 and D-01 also share a code file in the fixture
    assert any(set((a, b)) == {"Q-01", "B-01"} and "same code" in why for a, b, why in pairs)


def test_fold_moves_links_and_rewrites_mentions_then_renumber_closes_gaps(tmp_path):
    doc = copy.deepcopy(DOC)
    doc["suspected_bugs"].append({"id": "B-02", "title": "Crash on zero qty", "behavior": "x (see B-01)", "expected": "y",
                                  "severity": "low", "evidence": [{"kind": "code", "ref": "Other.cs:1@abc123"}]})
    doc["suspected_bugs"].append({"id": "B-03", "title": "Another", "behavior": "x", "expected": "y", "severity": "low", "evidence": EV})
    s = doc["epics"][0]["features"][0]["stories"][0]
    s["related"]["bugs"] = ["B-01", "B-02"]
    s["acceptance_criteria"].append("Zero quantity crashes (B-02).")
    out = rt.fold(doc, "B-01", "B-02")
    assert [b["id"] for b in out["suspected_bugs"]] == ["B-01", "B-03"]
    assert {e["ref"] for e in out["suspected_bugs"][0]["evidence"]} == {EV[0]["ref"], "Other.cs:1@abc123"}
    st = out["epics"][0]["features"][0]["stories"][0]
    assert st["related"]["bugs"] == ["B-01"] and st["acceptance_criteria"][-1] == "Zero quantity crashes (B-01)."
    ren = rt.renumber(out)
    assert [b["id"] for b in ren["suspected_bugs"]] == ["B-01", "B-02"]
    assert rt.validate(ren)[0] == []


def test_validate_warns_inferred_high_and_checks_doc_anchor(tmp_path):
    doc = copy.deepcopy(DOC)
    doc["epics"][0]["features"][0]["stories"][0]["acceptance_criteria"].append("(inferred) Emails are unique.")
    assert any("(inferred) criteria but confidence high" in w for w in rt.validate(doc)[1])
    kb = tmp_path / "kb"
    (kb / "sources/md").mkdir(parents=True)
    (kb / "sources/md/reqs.md").write_text("| REQ 18 | cancel an order |")
    doc["coverage"] = {"documents": [{"ref": "sources/md/reqs.md#REQ 18", "covered_by": ["S-01.01.01"]},
                                     {"ref": "sources/md/reqs.md#REQ 99", "covered_by": ["S-01.01.01"]}]}
    errs = rt.check_coverage_docs(doc, kb)
    assert errs == ["coverage: 'REQ 99' does not occur in sources/md/reqs.md"]
