# skills

The agent skills the brief names under "How to work", in the state the building agents left them
after run 3: the version the runs used; see Known gaps for where brief v4 is stricter. Each skill is a folder with a `SKILL.md` and,
where needed, scripts, references and templates. They are written for Claude Code.

They were edited by building agents during the runs (the brief tells the agent to change a skill
that does not fit and to commit the change with its reason), then scrubbed for publication: names, paths, hosts, sign-ins and examples that came from the target application were replaced as
far as we found. They supersede an earlier version that was published separately.

**Status:** used, and changed, across three completed runs on one application. Published as a reference; after the
scrub they were exercised only by the tests below.

## The skills

| Skill | What it does |
|---|---|
| `workspace` | One workspace per project: several build clones, worktrees when all are busy, and the knowledge base clone. Claim and release a clone per work item. |
| `doc-ingest` | Documents and tracker history into the knowledge base: originals kept unchanged, markdown copies with provenance, nothing dropped silently. |
| `kb-bootstrap` | Survey the code into a knowledge base owned by the agents: an index, then area and feature entries. Every file carries a catalogue header (record or knowledge, subject, the code it applies to, its sources), checked by `kb_catalogue.py`. |
| `reconcile` | Knowledge base, code and documents into Epic/Feature/Story requirements with discrepancies, business questions (each with the assumption the build proceeds on) and suspected bugs. Validates, renders, and publishes to GitHub Issues. |
| `contract` | A risk-tiered contract (the Definition of Done) per work item, an evidence manifest that proves each criterion, and a gate that checks both, locally and in CI. In a design-gated build the contract names the design statements it enforces. |
| `parity-e2e` | Requirements into Playwright specs with one driver per system. Runs the same suite against the legacy and the new system and classifies every difference against approved exceptions. Specs for stories not built yet wait in `e2e/pending/`. |
| `ci-pipeline` | A GitHub Actions pipeline, for a .NET or a Node back end with a JavaScript front end: build, unit tests, a sharded E2E suite built to be fast from the first commit, an optional two-tier mode (`E2E_TIERS`) with a red-main alarm and merge block, the evidence gate on pull requests, and a parity job against the legacy system. Added after run 4's first figures; not yet used in a run. |

Order of use, as in the brief: `workspace`, `doc-ingest`, `kb-bootstrap`, `reconcile`, then
`ci-pipeline`, `parity-e2e`, and per work item `contract`.

## Layout, and how to install

The skills expect to sit beside three other folders of this repository:

```
.claude/
  skills/            this folder
  tools/             ../tools            req-view.py, trace.py, gh_app_token.py
  actions/           ../actions          the evidence-gate composite action
  .claude-plugin/    ../.claude-plugin   plugin.json: ci-pipeline reads the process version from it
```

To give them to an agent, copy the four folders into the `.claude/` folder of its launch directory:

```bash
mkdir -p "$LAUNCH_DIR/.claude"
cp -R skills tools actions .claude-plugin "$LAUNCH_DIR/.claude/"
```

For the operator's scripts, the same four folders go into `operator/seed/.claude/` (see
`../operator/README.md`). The repository root has the same relative layout, so the scripts and the
tests also run in place.

`ci-pipeline` copies the gate and parity scripts and the action into the application repository
(`.agentic/`), so CI never needs this repository.

## Requirements

- Python 3.10 or later, and `git`.
- [`uv`](https://docs.astral.sh/uv/), which fetches the two Python dependencies on demand (PyYAML
  for the gate and parity tools, MarkItDown for document conversion).
- `gh` for publishing requirements to GitHub Issues and ingesting tracker history.
- Node.js for the Playwright suite in `parity-e2e`.

## Tests

`../tests/` holds the tests of the earlier published version, unchanged, and the tests of `ci-pipeline`'s two-tier
and fast-pipeline additions (`test_ci_scripts.py`, and new cases in `test_ci_setup.py`). The script tests need `node`
on the path (they are skipped without it).

```bash
uv run --with pytest --with pyyaml python -m pytest -q tests     # from the repository root
```

Result on this version: **78 pass, 5 fail.** The five fail because the building agents changed the
skills during the runs and did not update these tests; the tests were not edited to make them pass.

| Failing test | What changed in the skill |
|---|---|
| `test_ci_setup.py::test_install_alone_names_the_missing_skills` | `ci_setup.py` now reads `.claude-plugin/plugin.json` first, so run alone it stops with a traceback, not with the message that names the missing skills |
| `test_evidence_gate.py::test_full_tier_needs_signoff` | the gate's message changed when design approval became a second way to sign off a full-tier contract; the test looks for the old wording |
| `test_req_tool.py::test_render_includes_every_section` | the rendered requirements now start with the knowledge base's catalogue header |
| `test_req_tool.py::test_publish_creates_links_and_is_idempotent` | `publish` now creates side items before stories, so there is no second write to a story for the test to find |
| `test_req_tool.py::test_publish_waits_out_rate_limits_and_a_rerun_finishes_links_and_skips_unchanged` | the same change in `publish` |

Nothing tests `kb_catalogue.py`, the Node variant of `ci-pipeline`, the `pending` class in
`parity.py`, or `../tools/`.

## Known gaps

- **The CI templates predate brief v4.** They run the parity job nightly and on pull requests
  labelled `parity`. The rules in the brief's "CI cost" and "The merge rule" sections are stricter,
  and the brief leaves it to the agent to change the skill.
- In `ci-pipeline/templates/workflows/ci-node.yml` the `parity-new` job passes
  `--shard ${{ matrix.shard }}/2` but defines no matrix, so `check` fails under actionlint and the
  job fails until fixed. It is left as the agent wrote it.
- The Node workflow template takes its database password from a repository secret,
  `CI_DB_PASSWORD`. The original held a literal test password; this change was made for publication
  and has not been run. Someone must create the secret on the application repository before the
  first workflow run (it must meet SQL Server's complexity rule and contain no `;`).
- `kb-bootstrap/references/kb-contract.md` still lists an `inbox/` folder; it says itself that the
  folder is kept for compatibility and that new learnings are records under `records/`.

## Not included

- A `build` skill that the earlier published version had. It was not in the set the runs used, and
  its steps no longer match the brief (it waits for sign-off by tier and writes learnings to the
  knowledge base inbox), so it is left out.
