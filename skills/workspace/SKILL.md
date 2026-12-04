---
name: workspace
description: Create or use a project workspace (several build clones, ephemeral worktrees, and the agent-only knowledge base clone), and claim/release a clone for a work item. Use when starting work on a new project, or before implementing any work item.
argument-hint: "init <name> <repo-url> [kb-repo-url] | claim <item> | release <item> | status"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/workspace.py *)
---

# Workspace

One workspace per project. Parallel agents never share a working tree: each work item gets its own build clone, or an ephemeral worktree when every clone is busy. The knowledge base lives in its own repo, cloned at `knowledge/`.

```
<root>/<name>-workspace/
  workspace.json      manifest
  build-1 … build-N/  full clones (N = 3 by default; 3–6 depending on activity)
  worktrees/          ephemeral worktrees, created only when all clones are busy
  knowledge/          agent-only knowledge base repo
```

Script: `python3 ${CLAUDE_SKILL_DIR}/scripts/workspace.py <command>`. Root is `$AGENTIC_WORKSPACES`, else `~/agentic-workspaces`.

## Set up a project

1. `init --name <name> --repo <code repo URL or path> [--kb-repo <kb repo URL>] [--clones N]`
   - Without `--kb-repo`, a local knowledge repo is initialized. Add a remote later (`git -C knowledge remote add origin …`) so other machines and agents share it.
   - Pick N from expected parallelism. Start at 3.
2. Report the printed workspace path to the user.
3. If the knowledge base is empty, the next step is the `kb-bootstrap` skill.

## Work on an item

1. `claim --item <work item id>` prints the directory to work in. Claiming is idempotent: the same item gets the same slot back.
2. Do all work for the item in that directory, on a branch named for the item.
3. When the PR is open and your changes are pushed: `release --item <id>`. A worktree with uncommitted changes refuses to release; push or discard first.

`status` shows every slot, its branch, whether it is dirty, and who holds it.

## Rules

- Never edit files in a clone you did not claim.
- Read the knowledge base at `knowledge/` to orient, then verify against the code and primary evidence before acting. It is a map, not the territory.
- Write learnings back to the knowledge base following its rules (see `kb-bootstrap`).
