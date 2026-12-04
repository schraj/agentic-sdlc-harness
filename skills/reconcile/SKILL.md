---
name: reconcile
description: Turn the knowledge base (code survey + ingested documents and tracker items) into a complete Epic -> Feature -> Story requirements set with discrepancies, business questions and suspected bugs, then publish it to the tracker. Use after kb-bootstrap, and whenever a legacy system's behavior must be written down before changing or rewriting it.
argument-hint: "[workspace path] [--publish owner/repo]"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/req_tool.py *)
---

# Requirements reconciliation

Goal: write down what the system actually does, completely enough that a new team (or a rewrite) could preserve it, and surface everything that needs a human decision. This is often the first time anyone has seen the system's behavior written down, so it is a deliverable in itself.

Read first: the format and rules `${CLAUDE_SKILL_DIR}/references/requirements-format.md`. Subagent brief: `${CLAUDE_SKILL_DIR}/references/story-brief.md`. Tool: `python3 ${CLAUDE_SKILL_DIR}/scripts/req_tool.py` (`-h` for all commands).

## Inputs

- The knowledge base at `<workspace>/knowledge/` (from `kb-bootstrap`, plus `doc-ingest` if documents exist). Use it to orient.
- The code: claim a clone with `workspace.py claim --item reconcile`. This work is read-only: stay at the KB's surveyed commit, don't branch, release when done.
- **The KB is a map, not the territory:** confirm every behavior against the code before it becomes a story, and cite the code. KB errors you find go into a new record under `knowledge/records/` (see the KB contract), not into the entries; the main agent then revises the subject's knowledge file and cites the record.

## Steps

### 1. Plan (main agent)
- Draft epics and features: epics follow users' goals, not how the code is layered.
- Write the **roles table** (every kind of user and the system itself, and how the system identifies each).
- List every entry point from the survey and every requirement in the ingested documents (or their ids). Assign each to exactly one part.
- **Pre-assign app-wide concerns** (login and passwords, shared email, logging, error handling, configuration) to one part, so they're written once.
- Leftover entry points are a missing feature, dead code, or **reachable but out of scope** (see the format rules). Say which.

### 2. Write stories per part (subagents in parallel)
Brief each subagent from `story-brief.md`. Parts are written to `requirements/parts/<part>.json`.

### 3. Merge (main agent, or one fresh subagent when the set is large)
For more than about 100 stories, brief one subagent with this section and the parts' returns, so the main agent's context stays free for verify and publish.
- `req_tool.py merge requirements/parts/*.json -o requirements/requirements.json --renumber` gives questions, bugs and discrepancies one sequence and rewrites every mention, including in text.
- Resolve crossings: for each one the parts returned, confirm the owning part covered it, or add it. Record it in `coverage.crossings` with `resolved`, a one-line `resolution`, and `owner_items` (the ids that cover it).
- **Sweep patterns across parts:** run each signature the parts returned across the whole repository, not just that part's entry points.
- `req_tool.py dupes requirements/requirements.json` lists same-kind pairs first; fold true duplicates with `req_tool.py fold <file> <keep> <drop>` (moves evidence and links, rewrites every mention). A bug and a question about the same code are usually both wanted.
- After folding, `req_tool.py renumber <file>` closes gaps (refused once published).

### 4. Verify (main agent, or a fresh subagent per epic)
- **Consistency:** facts shared by several stories (messages, limits, which role sees what) must agree. Fix contradictions against the code.
- **Re-read the code for every high-severity bug and every low-confidence story.** Check bug preconditions against what ships (configuration, database objects, request validation, reachability). Recalibrate severity; turn possible-design-choices into questions.
- `req_tool.py validate requirements/requirements.json --repo <clone> --kb <kb>` checks structure, references, roles and coverage, and that every evidence ref resolves to a real file and line. Fix all errors. Explain or fix every warning.

### 5. Close out
- Render: `req_tool.py render requirements/requirements.json -o requirements/requirements.md`.
- Keep `requirements/parts/` with a one-line README saying their side-item IDs are pre-merge, or delete them; don't leave them unexplained.
- Commit the KB, release the clone.

### 5a. Targeted review (later runs)
- When requirements already exist, don't reconcile again. Per part: read its stories against the code and the running system, split stories that are more than one thing a user does or sees (or have more than about five criteria), fix wrong ones, add missing ones. The original id keeps the first piece; new pieces and new stories get the next free ids of their feature; side items get the next free numbers after the published ones.
- Record per part how many stories were reviewed, unchanged, changed, split, added and found wrong.
- Publish the changed set; `publish` patches only issues whose title or body changed and creates the new ones.

### 6. Publish (when asked, or when the workflow says so)
- `req_tool.py publish <file> --repo owner/repo --dry-run` first; show the user the counts. Then without `--dry-run`.
- Publishing is idempotent and writes `requirements.published.json`; after that, IDs never change (merge refuses to renumber).
- Labels: `req:epic|feature|story|question|bug|discrepancy|out-of-scope`; `current-part` on questions with `current_part: true`. Stories are sub-issues of features, features of epics.

### 7. Report
Counts (epics, features, stories, questions, bugs, discrepancies), coverage (entry points and document requirements covered), high-priority questions, high-severity bugs, and areas with low-confidence stories.

## Quality bar

- Completeness beats elegance. A missing behavior is worse than an awkwardly worded one.
- Never smooth over oddities. If the code does something strange, the story says so and links a bug or question.
- Don't invent intent. `so_that` stays empty rather than guessed; inferences are marked `(inferred)`.
- Keep secrets and personal data out of stories, issues and evidence.
