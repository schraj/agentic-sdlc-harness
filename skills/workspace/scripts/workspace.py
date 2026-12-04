#!/usr/bin/env python3
"""Workspace for one project: N build clones, ephemeral worktrees, and the knowledge base clone.

Layout:
  <root>/<name>-workspace/
    workspace.json        manifest (repo, kb repo, clones)
    build-1/ .. build-N/  full clones; all implementation happens here
    worktrees/<item>/     ephemeral worktrees off a build clone, for busy periods
    knowledge/            clone of the agent-only knowledge base repo
    .locks/<slot>/        who holds a build clone or worktree (atomic mkdir)

Commands:
  init     --name P --repo URL [--kb-repo URL] [--clones 3] [--root DIR]
  status   [--ws DIR]
  claim    --item ID [--agent NAME] [--ws DIR]   lock a free build clone (or make a worktree if all are busy)
  release  --item ID [--ws DIR]                  unlock; remove the worktree if the item had one
  root     [--ws DIR]                            print the workspace root (found from cwd if --ws omitted)

Root defaults to $AGENTIC_WORKSPACES, else ~/agentic-workspaces. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

MANIFEST = "workspace.json"


def git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed in {cwd}:\n{r.stderr.strip()}")
    return r.stdout.strip()


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def find_ws(explicit: str | None) -> Path:
    if explicit:
        ws = Path(explicit).expanduser().resolve()
    else:
        ws = Path.cwd().resolve()
        while not (ws / MANIFEST).exists():
            if ws.parent == ws:
                raise SystemExit("Not inside a workspace (no workspace.json found); pass --ws.")
            ws = ws.parent
    if not (ws / MANIFEST).exists():
        raise SystemExit(f"{ws} has no {MANIFEST}")
    return ws


def load(ws: Path) -> dict:
    return json.loads((ws / MANIFEST).read_text())


def save(ws: Path, m: dict) -> None:
    (ws / MANIFEST).write_text(json.dumps(m, indent=2) + "\n")


# ---------------------------------------------------------------- init
def _fix_empty(d: Path) -> bool:
    """A clone of an empty remote has an unborn HEAD on whatever init.defaultBranch is.
    Point HEAD at main and give it a commit identity so the first commit lands on main.
    Returns True if the remote was empty."""
    if not (d / ".git").exists():
        return False
    empty = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], cwd=d,
                           capture_output=True).returncode != 0
    if empty:
        git("symbolic-ref", "HEAD", "refs/heads/main", cwd=d)
    if subprocess.run(["git", "config", "user.name"], cwd=d, capture_output=True).returncode != 0:
        # the agent's commit identity: AGENTIC_GIT_NAME / AGENTIC_GIT_EMAIL (e.g. your GitHub App's bot login)
        git("config", "user.name", os.environ.get("AGENTIC_GIT_NAME", "agentic-sdlc"), cwd=d)
        git("config", "user.email", os.environ.get("AGENTIC_GIT_EMAIL", "agentic-sdlc@localhost"), cwd=d)
    return empty


def cmd_init(a) -> None:
    root = Path(a.root or os.environ.get("AGENTIC_WORKSPACES") or "~/agentic-workspaces").expanduser()
    ws = root / f"{a.name}-workspace"
    ws.mkdir(parents=True, exist_ok=True)
    (ws / ".locks").mkdir(exist_ok=True)
    (ws / "worktrees").mkdir(exist_ok=True)
    m = load(ws) if (ws / MANIFEST).exists() else {"name": a.name, "repo": a.repo, "created": now()}
    if m["repo"] != a.repo:
        raise SystemExit(f"{ws} already belongs to {m['repo']}")

    clones = []
    for i in range(1, a.clones + 1):
        d = ws / f"build-{i}"
        if not (d / ".git").exists():
            git("clone", "--quiet", a.repo, str(d))
        _fix_empty(d)
        clones.append(d.name)
    m["clones"] = clones

    kb = ws / "knowledge"
    if a.kb_repo:
        if not (kb / ".git").exists():
            git("clone", "--quiet", a.kb_repo, str(kb))
            if _fix_empty(kb):
                (kb / "README.md").write_text(
                    f"# Knowledge base: {a.name}\n\nAgent-owned. Every entry carries a provenance header "
                    "(see the kb-bootstrap skill's references/kb-contract.md). Treat all of it as possibly stale.\n")
                (kb / "records").mkdir(exist_ok=True)
                (kb / "records" / ".gitkeep").write_text("")
                git("add", "README.md", "records/.gitkeep", cwd=kb)
                git("commit", "--quiet", "-m", "Initialize knowledge base", cwd=kb)
                git("push", "--quiet", "-u", "origin", "main", cwd=kb)
        m["kb_repo"] = a.kb_repo
    elif not (kb / ".git").exists():
        kb.mkdir(exist_ok=True)
        git("init", "--quiet", "-b", "main", cwd=kb)
        (kb / "README.md").write_text(
            f"# Knowledge base: {a.name}\n\nAgent-owned. Humans don't edit or review this repo directly.\n"
            "Every entry carries a provenance header (see the kb-bootstrap skill's references/kb-contract.md). Treat all of it as possibly stale.\n"
        )
        (kb / "records").mkdir(exist_ok=True)
        (kb / "records" / ".gitkeep").write_text("")
        git("add", "README.md", "records/.gitkeep", cwd=kb)
        git("-c", "user.name=agentic-sdlc", "-c", "user.email=agentic-sdlc@localhost",
            "commit", "--quiet", "-m", "Initialize knowledge base", cwd=kb)
        m["kb_repo"] = None  # local only until a remote is added
    save(ws, m)
    print(ws)


# ---------------------------------------------------------------- status
def lock_info(ws: Path, slot: str) -> dict | None:
    f = ws / ".locks" / slot / "owner.json"
    return json.loads(f.read_text()) if f.exists() else None


def cmd_status(a) -> None:
    ws = find_ws(a.ws)
    m = load(ws)
    rows = []
    for slot in m["clones"] + sorted(p.name for p in (ws / "worktrees").iterdir() if p.is_dir()):
        path = ws / slot if slot in m["clones"] else ws / "worktrees" / slot
        branch = git("rev-parse", "--abbrev-ref", "HEAD", cwd=path)
        dirty = bool(git("status", "--porcelain", cwd=path))
        owner = lock_info(ws, slot)
        rows.append({"slot": slot, "path": str(path), "branch": branch, "dirty": dirty,
                     "item": owner and owner["item"], "agent": owner and owner["agent"]})
    print(json.dumps({"workspace": str(ws), "repo": m["repo"], "kb_repo": m.get("kb_repo"), "slots": rows}, indent=2))


# ---------------------------------------------------------------- claim / release
def _try_lock(ws: Path, slot: str, item: str, agent: str, kind: str) -> bool:
    d = ws / ".locks" / slot
    try:
        d.mkdir()  # atomic: only one claimant succeeds
    except FileExistsError:
        return False
    (d / "owner.json").write_text(json.dumps({"item": item, "agent": agent, "kind": kind, "since": now()}))
    return True


def _held_by(ws: Path, item: str) -> str | None:
    for d in (ws / ".locks").iterdir():
        info = lock_info(ws, d.name)
        if info and info["item"] == item:
            return d.name
    return None


def cmd_claim(a) -> None:
    ws = find_ws(a.ws)
    m = load(ws)
    held = _held_by(ws, a.item)
    if held:  # idempotent: the same item gets its existing slot back
        print(ws / held if held in m["clones"] else ws / "worktrees" / held)
        return
    for slot in m["clones"]:
        if _try_lock(ws, slot, a.item, a.agent, "clone"):
            print(ws / slot)
            return
    # all clones busy: ephemeral worktree off the first clone, on a branch named for the item
    slot = "wt-" + "".join(c if c.isalnum() or c in "-_" else "-" for c in a.item)
    if not _try_lock(ws, slot, a.item, a.agent, "worktree"):
        raise SystemExit(f"could not lock {slot}")
    base = ws / m["clones"][0]
    git("fetch", "--quiet", "origin", cwd=base)
    default = git("symbolic-ref", "--short", "refs/remotes/origin/HEAD", cwd=base)
    path = ws / "worktrees" / slot
    git("worktree", "add", "--quiet", "-b", f"item/{slot[3:]}", str(path), default, cwd=base)
    print(path)


def cmd_release(a) -> None:
    ws = find_ws(a.ws)
    m = load(ws)
    slot = _held_by(ws, a.item)
    if not slot:
        raise SystemExit(f"{a.item} holds no slot")
    info = lock_info(ws, slot)
    if info["kind"] == "worktree":
        path = ws / "worktrees" / slot
        if git("status", "--porcelain", cwd=path) and not a.force:
            raise SystemExit(f"{path} has uncommitted changes; commit/push first or pass --force")
        git("worktree", "remove", "--force", str(path), cwd=ws / m["clones"][0])
    shutil.rmtree(ws / ".locks" / slot)
    print(f"released {slot}")


def cmd_root(a) -> None:
    print(find_ws(a.ws))


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--name", required=True)
    p.add_argument("--repo", required=True)
    p.add_argument("--kb-repo")
    p.add_argument("--clones", type=int, default=3)
    p.add_argument("--root")
    p.set_defaults(fn=cmd_init)
    for name, fn in (("status", cmd_status), ("root", cmd_root)):
        p = sub.add_parser(name)
        p.add_argument("--ws")
        p.set_defaults(fn=fn)
    p = sub.add_parser("claim")
    p.add_argument("--item", required=True)
    p.add_argument("--agent", default=os.environ.get("USER", "agent"))
    p.add_argument("--ws")
    p.set_defaults(fn=cmd_claim)
    p = sub.add_parser("release")
    p.add_argument("--item", required=True)
    p.add_argument("--force", action="store_true")
    p.add_argument("--ws")
    p.set_defaults(fn=cmd_release)
    a = ap.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
