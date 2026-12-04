import json
import os
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INGEST = ROOT / "skills" / "doc-ingest" / "scripts" / "ingest.py"
STATS = ROOT / "skills" / "kb-bootstrap" / "scripts" / "kb_stats.py"


def run(script, *args, env=None):
    return subprocess.run([sys.executable, str(script), *args], capture_output=True, text=True,
                          env={**os.environ, **(env or {})}, stdin=subprocess.DEVNULL)


def fake_converter(tmp_path, output="CONVERTED {name}"):
    conv = tmp_path / "conv.py"
    conv.write_text(f"import sys; print({output!r}.format(name=sys.argv[1].split('/')[-1]))")
    return {"INGEST_CONVERTER": f"{sys.executable} {conv}"}


def test_files_keep_folder_structure_honor_excludes_and_record_everything(tmp_path):
    repo = tmp_path / "repo"
    for d in ("Specifications", "Test Plans", "Code/Web"):
        (repo / d).mkdir(parents=True)
    (repo / "Specifications" / "SPEC1.docx").write_bytes(b"PK fake")
    (repo / "Test Plans" / "SPEC1.docx").write_bytes(b"PK fake")          # same name, different folder
    (repo / "Code" / "Web" / "Default.aspx").write_text("<%@ Page %>")
    (repo / "README.md").write_text("# Hello\n")
    (repo / "LICENSE").write_text("Apache License\n")                  # extensionless text
    (repo / "logo.png").write_bytes(b"\x89PNG\x00\x00")
    kb = tmp_path / "kb"
    r = run(INGEST, "files", "--kb", str(kb), "--origin", "repo-docs", "--root", str(repo), "--exclude", "Code",
            str(repo), env=fake_converter(tmp_path))
    assert r.returncode == 0, r.stderr + r.stdout
    assert json.loads(r.stdout) == {"converted": 2, "copied": 2, "skipped": 1}
    assert (kb / "sources/md/repo-docs/Specifications/SPEC1.docx.md").exists()
    assert (kb / "sources/md/repo-docs/Test Plans/SPEC1.docx.md").exists()
    assert not (kb / "sources/raw/repo-docs/Code").exists()
    items = json.loads((kb / "sources/manifest.json").read_text())["items"]
    assert items["sources/raw/repo-docs/LICENSE"]["status"] == "copied"
    assert items["sources/raw/repo-docs/logo.png"]["status"] == "skipped"


def test_wordml_is_extracted_and_markup_output_is_suspect(tmp_path):
    wordml = ('<?xml version="1.0"?><?mso-application progid="Word.Document"?><w:wordDocument>'
              '<w:body><w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>Field List</w:t></w:r></w:p>'
              '<w:p><w:r><w:t>Table Customer &amp; orders</w:t></w:r></w:p></w:body></w:wordDocument>')
    (tmp_path / "dd.doc").write_text(wordml)
    (tmp_path / "other.pdf").write_bytes(b"%PDF")
    kb = tmp_path / "kb"
    markup = "<?xml version='1.0'?>" + "<x>a</x>" * 100
    r = run(INGEST, "files", "--kb", str(kb), "--origin", "o", str(tmp_path / "dd.doc"), str(tmp_path / "other.pdf"),
            env=fake_converter(tmp_path, markup))
    assert r.returncode == 1                                             # suspect needs a human/agent look
    items = json.loads((kb / "sources/manifest.json").read_text())["items"]
    assert items["sources/raw/o/dd.doc"]["status"] == "converted"
    md = (kb / "sources/md/o/dd.doc.md").read_text()
    assert "# Field List" in md and "Table Customer & orders" in md
    assert items["sources/raw/o/other.pdf"]["status"] == "suspect"
    r = run(INGEST, "mark", "--kb", str(kb), "--item", "sources/raw/o/other.pdf", "--status", "summarized",
            "--note", "hand summary", "--md", "sources/md/o/other.summary.md")
    assert r.returncode == 0
    assert json.loads((kb / "sources/manifest.json").read_text())["items"]["sources/raw/o/other.pdf"]["status"] == "summarized"


def test_server_page_templates_are_stripped_and_converted_as_html(tmp_path):
    page = ('<%@ Page Language="C#" %>\n<asp:Content runat="server"><h1>Help</h1>'
            '<p>Widgets can be renamed.</p><% if (x) { %><p>More</p><% } %></asp:Content>')
    (tmp_path / "Help.aspx").write_text(page)
    echo = tmp_path / "echo.py"                                       # converter that shows what it was given
    echo.write_text("import sys, pathlib; p = pathlib.Path(sys.argv[1]); print(p.suffix, p.read_text())")
    kb = tmp_path / "kb"
    r = run(INGEST, "files", "--kb", str(kb), "--origin", "o", str(tmp_path / "Help.aspx"),
            env={"INGEST_CONVERTER": f"{sys.executable} {echo}"})
    assert r.returncode == 0, r.stderr + r.stdout
    item = json.loads((kb / "sources/manifest.json").read_text())["items"]["sources/raw/o/Help.aspx"]
    assert item["status"] == "converted" and "template" in item["note"]
    md = (kb / "sources/md/o/Help.aspx.md").read_text()
    assert ".html" in md and "Widgets can be renamed." in md and "<%" not in md
    assert (kb / "sources/raw/o/Help.aspx").read_text() == page        # raw original untouched


def test_images_dropped_and_secrets_redacted_but_prose_kept(tmp_path):
    doc = ("Login with admin / Password: Sup3r!secret\n"
           "Server=db;User Id=sa;Password=hunter2;\n"
           "Password: must be at least 12 characters.\n"
           "![fig](data:image/png;base64," + "A" * 200 + ")\n")
    (tmp_path / "manual.txt").write_text(doc)
    kb = tmp_path / "kb"
    assert run(INGEST, "files", "--kb", str(kb), "--origin", "o", str(tmp_path / "manual.txt")).returncode == 0
    md = (kb / "sources/md/o/manual.txt.md").read_text()
    assert "Sup3r!secret" not in md and "hunter2" not in md
    assert "Password: must be at least 12 characters." in md
    assert "[image 1 omitted]" in md and "base64" not in md
    item = json.loads((kb / "sources/manifest.json").read_text())["items"]["sources/raw/o/manual.txt"]
    assert item["redactions"] == 2 and item["images_dropped"] == 1
    assert "hunter2" in (kb / "sources/raw/o/manual.txt").read_text()     # raw untouched


def test_ingest_failure_is_reported_not_dropped(tmp_path):
    (tmp_path / "bad.pdf").write_bytes(b"%PDF")
    kb = tmp_path / "kb"
    r = run(INGEST, "files", "--kb", str(kb), "--origin", "x", str(tmp_path / "bad.pdf"), env={"INGEST_CONVERTER": "false"})
    assert r.returncode == 1
    assert json.loads((kb / "sources/manifest.json").read_text())["items"]["sources/raw/x/bad.pdf"]["status"] == "failed"


def test_github_ingests_issues_and_pull_requests_per_repository(tmp_path):
    issue = {"number": 1, "title": "Bug", "body": "b", "labels": [], "state": "CLOSED", "createdAt": "2020-01-01T00:00:00Z",
             "author": {"login": "a"}, "comments": []}
    pr = {"number": 2, "title": "Add rename button", "body": "approved by the product owner", "labels": [],
          "state": "MERGED", "createdAt": "2020-02-01T00:00:00Z", "mergedAt": "2020-02-03T00:00:00Z",
          "author": {"login": "a"}, "comments": [], "reviews": [], "files": [{"path": "web/widget.aspx", "additions": 3, "deletions": 1}]}
    fake = tmp_path / "gh.py"
    fake.write_text(f"import json, sys; print(json.dumps({[issue]!r} if sys.argv[1] == 'issue' else {[pr]!r}))")
    kb = tmp_path / "kb"
    for repo in ("org/app", "upstream/app"):                            # two repositories must not collide
        r = run(INGEST, "github-issues", "--kb", str(kb), "--repo", repo, env={"INGEST_GH": f"{sys.executable} {fake}"})
        assert r.returncode == 0, r.stderr + r.stdout
        assert json.loads(r.stdout) == {"issues": 1, "pull_requests": 1}
    items = json.loads((kb / "sources/manifest.json").read_text())["items"]
    assert {"GH#1 (org/app)", "GH#2 (org/app)", "GH#1 (upstream/app)", "GH#2 (upstream/app)"} <= set(items)
    md = (kb / "sources/md/github/upstream--app/pr-00002.md").read_text()
    assert "pull request" in md and "MERGED 2020-02-03" in md and "`web/widget.aspx`" in md and "approved by" in md
    assert (kb / "sources/raw/github/org--app/pulls.json").exists()


def test_docx_annotations_find_colour_coded_results(tmp_path):
    f = tmp_path / "results.docx"
    body = ('<w:document><w:body>'
            '<w:p><w:r><w:t>Step 1 login</w:t></w:r></w:p>'
            '<w:p><w:r><w:rPr><w:color w:val="00B050"/></w:rPr><w:t>Step 2 passes</w:t></w:r></w:p>'
            '<w:p><w:r><w:rPr><w:color w:val="FF0000"/></w:rPr><w:t>Step 3 fails</w:t></w:r></w:p>'
            '<w:p><w:r><w:rPr><w:strike/></w:rPr><w:t>old step</w:t></w:r></w:p>'
            '<w:p><w:r><w:rPr><w:rFonts w:ascii="Wingdings 2"/><w:color w:val="FF0000"/></w:rPr><w:t>\uf053</w:t></w:r></w:p>'
            '<w:p><w:r><w:sym w:font="Wingdings 2" w:char="F052"/></w:r></w:p>'
            '</w:body></w:document>')
    with zipfile.ZipFile(f, "w") as z:
        z.writestr("word/document.xml", body)
    out = run(INGEST, "docx-annotations", str(f)).stdout
    assert "color #00B050 | Step 2 passes" in out and "color #FF0000 | Step 3 fails" in out
    assert "strikethrough | old step" in out and "Step 1 login" not in out
    assert "color #FF0000, symbol glyph | [Wingdings 2 U+F053]" in out
    assert "symbol glyph | [Wingdings 2 U+F052]" in out


def test_similar_groups_near_duplicates(tmp_path):
    kb = tmp_path / "kb"
    d = kb / "sources/md/o"
    d.mkdir(parents=True)
    base = "The customer selects a store and a date range, then the system lists open orders. " * 30
    (d / "uc.md").write_text("---\nsource: doc\n---\n" + base)
    (d / "tc.md").write_text("---\nsource: doc\n---\n" + base + " Expected result: pass.")
    (d / "other.md").write_text("---\nsource: doc\n---\n" + "Completely different installation notes. " * 40)
    fam = json.loads(run(INGEST, "similar", "--kb", str(kb)).stdout)["families"]
    assert fam == [["sources/md/o/tc.md", "sources/md/o/uc.md"]] or fam == [["sources/md/o/uc.md", "sources/md/o/tc.md"]]


def test_kb_stats_flags_bad_headers_and_splits_sources_from_entries(tmp_path):
    kb = tmp_path / "kb"
    (kb / "features").mkdir(parents=True)
    (kb / "sources/md/o").mkdir(parents=True)
    (kb / "INDEX.md").write_text("# index, exempt\n")
    good = "---\nsource: code, doc\nref:\n  - a.cs:10@abc\n  - sources/md/x.md\ncaptured: 2026-10-01\nlast_verified: 2099-01-01\nverified_by: t\nconfidence: low\n---\nbody\n"
    (kb / "features" / "good.md").write_text(good)
    (kb / "sources/md/o/doc.md").write_text(good.replace("confidence: low", "confidence: high"))
    (kb / "features" / "none.md").write_text("no header\n")
    (kb / "features" / "bad.md").write_text(good.replace("confidence: low", "confidence: sure").replace("source: code, doc", "source: rumor"))
    r = run(STATS, str(kb), "--json")
    assert r.returncode == 1
    out = json.loads(r.stdout)
    assert out["entries"] == 3 and out["sources"] == 1 and out["valid"] == 1
    assert out["by_dir"] == {"features": 3}
    assert out["invalid"]["features/none.md"] == ["no provenance header"]
    assert any("unknown source" in e for e in out["invalid"]["features/bad.md"])


def test_kb_stats_flags_inbox_notes_not_named_per_contract(tmp_path):
    kb = tmp_path / "kb"
    (kb / "inbox").mkdir(parents=True)
    good = "---\nsource: code\nref: a.cs:1@abc\ncaptured: 2026-10-01\nlast_verified: 2026-10-01\nverified_by: t\nconfidence: low\n---\nnote\n"
    (kb / "inbox" / "2026-01-01-0900-build-1-topic.md").write_text(good)
    (kb / "inbox" / "part-b-notes.md").write_text(good)
    out = json.loads(run(STATS, str(kb), "--json").stdout)
    assert list(out["invalid"]) == ["inbox/part-b-notes.md"]
    assert "inbox name" in out["invalid"]["inbox/part-b-notes.md"][0]


def test_template_with_no_visible_text_is_skipped_not_failed(tmp_path):
    (tmp_path / "Grid.aspx").write_text('<%@ Page Language="C#" %>\n<asp:GridView runat="server" ID="g" />')
    empty = tmp_path / "empty.py"                                     # converter that finds no text
    empty.write_text("pass")
    kb = tmp_path / "kb"
    r = run(INGEST, "files", "--kb", str(kb), "--origin", "o", str(tmp_path / "Grid.aspx"),
            env={"INGEST_CONVERTER": f"{sys.executable} {empty}"})
    assert r.returncode == 0, r.stderr + r.stdout
    item = json.loads((kb / "sources/manifest.json").read_text())["items"]["sources/raw/o/Grid.aspx"]
    assert item["status"] == "skipped-irrelevant" and "no visible text" in item["note"]
