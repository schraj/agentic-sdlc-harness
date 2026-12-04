import json
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "workspace" / "scripts" / "workspace.py"


def run(*args, cwd=None):
    r = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise AssertionError(r.stderr or r.stdout)
    return r.stdout.strip()


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)


@pytest.fixture
def origin(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    git("init", "-q", "-b", "main", cwd=src)
    (src / "app.txt").write_text("hello\n")
    git("add", ".", cwd=src)
    git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init", cwd=src)
    bare = tmp_path / "origin.git"
    git("clone", "-q", "--bare", str(src), str(bare), cwd=tmp_path)
    return bare


def test_init_creates_clones_and_local_kb(tmp_path, origin):
    ws = Path(run("init", "--name", "demo", "--repo", str(origin), "--clones", "2", "--root", str(tmp_path / "w")))
    assert (ws / "build-1" / "app.txt").exists() and (ws / "build-2" / "app.txt").exists()
    assert (ws / "knowledge" / ".git").exists()
    m = json.loads((ws / "workspace.json").read_text())
    assert m["clones"] == ["build-1", "build-2"] and m["kb_repo"] is None
    # re-running init is safe
    assert Path(run("init", "--name", "demo", "--repo", str(origin), "--clones", "2", "--root", str(tmp_path / "w"))) == ws


def test_claim_is_exclusive_idempotent_and_falls_back_to_worktree(tmp_path, origin):
    ws = Path(run("init", "--name", "demo", "--repo", str(origin), "--clones", "1", "--root", str(tmp_path / "w")))
    first = run("claim", "--item", "GH-1", "--ws", str(ws))
    assert first.endswith("build-1")
    assert run("claim", "--item", "GH-1", "--ws", str(ws)) == first        # same item, same slot
    second = Path(run("claim", "--item", "GH-2", "--ws", str(ws)))          # clone busy -> worktree
    assert second.parent.name == "worktrees" and (second / "app.txt").exists()
    status = json.loads(run("status", "--ws", str(ws)))
    held = {s["slot"]: s["item"] for s in status["slots"]}
    assert held == {"build-1": "GH-1", second.name: "GH-2"}
    run("release", "--item", "GH-2", "--ws", str(ws))
    assert not second.exists()
    run("release", "--item", "GH-1", "--ws", str(ws))
    assert run("claim", "--item", "GH-3", "--ws", str(ws)).endswith("build-1")


def test_release_refuses_dirty_worktree(tmp_path, origin):
    ws = Path(run("init", "--name", "demo", "--repo", str(origin), "--clones", "1", "--root", str(tmp_path / "w")))
    run("claim", "--item", "A", "--ws", str(ws))
    wt = Path(run("claim", "--item", "B", "--ws", str(ws)))
    (wt / "new.txt").write_text("x")
    with pytest.raises(AssertionError, match="uncommitted"):
        run("release", "--item", "B", "--ws", str(ws))


def test_workspace_found_from_inside(tmp_path, origin):
    ws = Path(run("init", "--name", "demo", "--repo", str(origin), "--clones", "1", "--root", str(tmp_path / "w")))
    assert Path(run("root", cwd=ws / "build-1")) == ws
