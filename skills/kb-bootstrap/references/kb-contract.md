# Knowledge base contract

The knowledge base (KB) belongs to the agents. Its format and organization are theirs to choose and change. This contract fixes only the few things other skills and people depend on.

## Required

1. **`INDEX.md` at the root.** The entry point: what the system is, how the KB is organized, and where to look for what. Keep it current whenever structure changes.
2. **The catalogue header on every file** (any markdown file other than `README.md`, `TOC.md` and `subjects.md`; `INDEX.md` included):

   ```yaml
   ---
   kind: record | knowledge         # record: research on one item, never edited later; knowledge: revised as you learn
   subject: <one entry of subjects.md>
   applies_to:                      # code paths it is about (globs, relative to the code repo), as for decision records
     - src/Web/Orders/**
   source:                          # what it was derived from: path:line@commit, commit, GH#n, owner/repo#n, page URL + date
     - src/Web/Orders/Cancel.aspx.cs:109-119@a1b2c3d
   model: claude-opus-5-5           # the model that produced the file
   # knowledge files only:
   aspect: feature                  # overview | architecture | feature | data | access | rules | integration | operations | quality | oddities | tests | requirements | sources
   true_at: a1b2c3d                 # the commit of the code it was true at
   consolidates:                    # the records it draws on (KB paths); [] when there are none yet
     - records/GH-42-refund-rounding.md
   # optional, kept from the first contract: captured, last_verified, verified_by, confidence
   ---
   ```

   - **`subjects.md`** at the root lists the application's parts, one bullet each (`` - `slug`: what it covers``). It is changed only by a commit whose message says why.
   - **One knowledge file per subject and aspect.** When a new record adds to a subject, revise that subject's knowledge file and add the record to its `consolidates`; do not start a second file.
   - **Records** live in `records/` (or `sources/` for ingested material), one new file per item, named by its number: `<number>[-slug].md` (an issue `GH-42-…`, a bug `B-07-…`, a work item `wi-abc-…`, a tracker number `00042.md`). They are not edited by later work; a correction is a new record.
   - Every assertion carries a citation (file and line, commit, issue, or the page of the running application), or says plainly that it is not based on a fact.
3. **`sources/`** holds ingested material: `sources/raw/` verbatim originals (never edited), `sources/md/` markdown conversions with their own provenance header pointing at the raw file.
4. **`inbox/`** for learnings written after bootstrap (see Concurrency).

Suggested (not required) layout for authored entries: `areas/`, `features/`, `cross-cutting/`. Skills look there first.

## Rules for every agent

- **Assume staleness.** Use the KB to orient, then confirm against code, data and running systems before acting on anything. When you confirm or correct an entry, update `last_verified` (or write a correction to `inbox/`).
- **Never delete history silently.** Corrections say what changed and why.
- **No secrets.** Never copy credentials, keys, connection strings with passwords, or personal data into the KB.

## The catalogue check

`python3 ${CLAUDE_SKILL_DIR}/scripts/kb_catalogue.py <kb> --code <legacy clone> --write-toc` checks every header, lists subjects with more than one knowledge file of an aspect and records that no knowledge file cites, checks that every `applies_to` pattern matches a file in the code, and writes `TOC.md` from the headers. **Run it before every push of the knowledge base**; it exits 1 on any finding. Never edit `TOC.md` by hand.

## Concurrency

Several clones and worktrees write at once, so after the bootstrap the KB is **append-only**:

- Agents add new **records** (`records/<number>-<slug>.md`) during normal work. A record is never edited afterwards.
- Revising a knowledge file is done by one agent at a time (the main session): it merges the new records into the subject's knowledge file, cites them in `consolidates`, resolves contradictions in favour of the most recently *verified* source, and bumps `true_at`.
- `inbox/` is kept only for compatibility with the first contract; new learnings go to `records/`.
- Commit and push KB changes in small commits; on conflict, rebase and keep both sides' inbox files.

## Staleness metric

Share of entries with `last_verified` within the last N days (default 30). `kb_stats.py` in the kb-bootstrap skill reports it (first-contract fields; optional now). The catalogue check above is the gate.
