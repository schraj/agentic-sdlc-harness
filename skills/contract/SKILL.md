---
name: contract
description: Write a risk-tiered contract (the Definition of Done) for a work item before implementing it, and after implementing, fill the evidence manifest and run the evidence gate locally. Use when a work item is ready to be worked, and again before marking its PR ready for review.
argument-hint: "write <work item or story id> | evidence | gate"
allowed-tools: Bash(uv run ${CLAUDE_SKILL_DIR}/scripts/evidence_gate.py *)
---

# Contracts and the evidence gate

The contract makes "done" checkable: acceptance criteria, a test plan, and the evidence each criterion needs. The evidence manifest maps each criterion to proof. A CI gate fails the PR when any criterion has no acceptable proof, so reviewers judge the approach and the diff, not whether testing happened.

Each work item has its own two files: `.agent/contracts/<item>.yaml` and `.agent/evidence/<item>.yaml`, the file name equal to the contract's `item`. Contracts of earlier items stay where they are, so two branches never edit the same file and a merge of `main` brings no conflict. Read first: `${CLAUDE_SKILL_DIR}/references/contract-format.md` (file formats, tiers, evidence kinds). Tool: `uv run ${CLAUDE_SKILL_DIR}/scripts/evidence_gate.py` (`-h` for all commands; `uv` fetches its one dependency).

## `write` — before implementation

1. **Gather.** Read the work item and its comments. If it names requirements stories (or a requirements set exists at `<workspace>/knowledge/requirements/requirements.json`), read the stories it changes and the stories that touch the same code. Read the code the change will touch. When rewriting a legacy system, use its code for the business rules, not for the UI: design screens and flows from the stories, and don't port legacy markup, page structure or navigation.
2. **Criteria.** Write observable outcomes, one per criterion. Seed from the stories' acceptance criteria; add what the change introduces; add regression criteria for existing behavior the change could break. Each criterion gets a test plan (`unit`, `integration`, `e2e`, or `manual` only when nothing else is possible) and the evidence kinds it needs.
3. **Tier.** Propose `light`, `standard` or `full` with a one-paragraph `tier_reason` naming the scope and the code areas touched. Check `.agent/risk.yaml` if it exists: `evidence_gate.py tier --base <base branch>` prints the minimum tier for the files changed so far; you can't go below it. When unsure, propose the higher tier. Full tier also needs `rollback` and `data_checks`.
4. **Check.** `evidence_gate.py check-contract --item <item>` validates the contract and its file name. Fix every error.
5. **Review by tier.**
   - light: commit the contract with the work; no wait.
   - standard: post the contract (rendered as a list) on the work item and ask for a quick review. Start once it's acknowledged, or as the workflow says.
   - full: post it and **stop until a human signs off**. In the PR, sign-off is the `contract-approved` label added by a human. Never add that label yourself.
   - **Design-gated builds:** the one human approval is the design gate: an approving pull-request review by the operator on the design PR. Every contract, at every tier, lists the `docs/system-design.md` statements it enforces in `design: [A1, …]`, and its tests carry those numbers in their titles. Post it on the work item and proceed without waiting. For full tier, `design_approval: "#<PR>"` names the design PR; the CI gate looks up that PR's reviews and accepts an APPROVED review by a login in `design-approvers` in place of `contract-approved`. A contract that needs a decision the design does not cover still stops for a human.
6. Commit `.agent/contracts/<item>.yaml` as the first commit of the branch, so the PR diff shows it. A fix that reopens an earlier item adds a criterion to that item's contract and an entry for it to its evidence; it does not write new ones.

## `evidence` — after implementation

1. Run the tests locally with JUnit output (e.g. `pytest --junitxml=reports/junit.xml`, Playwright's `junit` reporter, `dotnet test --logger junit`).
2. `evidence_gate.py scaffold --item <item>` writes `.agent/evidence/<item>.yaml` with one entry per criterion (it refuses to overwrite). Fill each entry with the tests, artifacts or notes that prove it. Reference real tests by `path::name`; never cite a test that doesn't exercise the criterion.
3. `evidence_gate.py gate --junit 'reports/**/*.xml' --base <base branch>` runs the same checks as CI: it gates every contract the branch adds since its merge base with the base branch, and every one it reopens (a criterion added or changed, with an evidence entry for that criterion; a comment or a title is not a work item), and fails when there is none. To reopen an earlier item, add a criterion with the failing test to its contract and the test to its evidence in the same branch. Fix every failure by adding the missing test or proof, not by weakening the contract. If the contract was wrong, change it openly, say why in the PR, and for full tier ask for sign-off again.
4. Commit the manifest (and any artifacts) with the PR.

## `gate` — in CI

The `evidence-gate` GitHub Action (in this repository under `actions/evidence-gate/`) runs after the test jobs, on their JUnit reports, and writes a per-criterion table to the job summary. See `actions/evidence-gate/README.md`.

## Quality bar

- A criterion without a test plan is a wish, not a criterion.
- Evidence must exercise the criterion. A passing test that doesn't touch it is worse than a missing one: it hides the gap.
- Keep secrets and personal data out of contracts, notes and artifacts.
