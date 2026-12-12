"""tools/req-view.py and tools/trace.py on scratch repositories."""
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REQ_VIEW = ROOT / "tools" / "req-view.py"
TRACE = ROOT / "tools" / "trace.py"


def git(repo, *args):
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, check=True).stdout.strip()


def scratch_app(tmp_path):
    app = tmp_path / "app"
    (app / "requirements").mkdir(parents=True)
    (app / "e2e" / "specs").mkdir(parents=True)
    (app / "requirements" / "requirements.json").write_text(json.dumps(
        {"system": "Scratch", "generated": "2026-01-01", "epics": [], "questions": [],
         "suspected_bugs": [], "discrepancies": []}))
    git(app, "init", "-q")
    git(app, "add", "-A")
    git(app, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "scratch")
    return app


def req_view(app, out, *args):
    return subprocess.run([sys.executable, str(REQ_VIEW), str(app), str(out), *args], capture_output=True, text=True)


def test_req_view_page_names_the_commit_it_was_built_from(tmp_path):
    app = scratch_app(tmp_path)
    short = git(app, "rev-parse", "--short", "HEAD")
    r = req_view(app, tmp_path / "page.html")
    assert r.returncode == 0, r.stderr
    page = (tmp_path / "page.html").read_text()
    assert f"commit {short}<" in page

    (app / "requirements" / "notes.txt").write_text("uncommitted")
    req_view(app, tmp_path / "dirty.html")
    assert f"commit {short}-dirty<" in (tmp_path / "dirty.html").read_text()

    req_view(app, tmp_path / "given.html", "--commit", "abc1234")
    assert "commit abc1234<" in (tmp_path / "given.html").read_text()


DESIGN = """# System design

- **A1:** Sign-in locks after five failures.
- **S12:** Orders list newest first.
- **A2:** Totals include tax.
"""


def test_trace_check_form_names_a_statement_with_another_prefix(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "system-design.md").write_text(DESIGN)
    r = subprocess.run([sys.executable, str(TRACE), "--repo", str(tmp_path), "--check-form"], capture_output=True, text=True)
    assert r.returncode == 1
    assert "S12" in r.stdout + r.stderr and ":4" in r.stdout + r.stderr
    assert not (tmp_path / "docs" / "trace.md").exists()      # a check writes nothing

    (tmp_path / "docs" / "system-design.md").write_text(DESIGN.replace("S12", "A3"))
    r = subprocess.run([sys.executable, str(TRACE), "--repo", str(tmp_path), "--check-form"], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


def test_trace_check_form_fails_when_there_is_no_statement(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "system-design.md").write_text("# System design\n\nNo numbered statements here.\n")
    r = subprocess.run([sys.executable, str(TRACE), "--repo", str(tmp_path), "--check-form"], capture_output=True, text=True)
    assert r.returncode == 1
