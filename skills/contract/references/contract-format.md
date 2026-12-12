# Contract, evidence manifest and risk rules

Files under `.agent/` in the code repo. Each work item has a contract, `.agent/contracts/<item>.yaml`, and an evidence manifest, `.agent/evidence/<item>.yaml`; the file name is the contract's `item` (`GH#42` → `GH#42.yaml`) and the gate refuses any other. They travel with the PR that works the item and stay in the repository afterwards, so two branches never write the same file. The risk rules are repository-wide and owned by humans.

**Which contracts a PR is gated on:** those the branch adds or changes since its merge base with the base branch (`evidence_gate.py contracts --base <base>` lists them). A contract that reached the branch by merging the base is not among them. A contract the branch changes counts only when it reopens the item: compared with the merge base's version of the file, its parsed criteria gain or change at least one criterion id, and the branch's evidence file gains an entry for that id. A comment, a title, a mode change or an evidence entry for an unchanged criterion is not a work item. A PR that adds no contract and reopens none fails the gate; a fix that reopens an earlier item adds a criterion with its failing test to that item's contract, and the test to its evidence, so it is gated on it. A contract renamed to a new item id is an added contract, even when it cites only tests that existed before: the gate cannot tell that from new work, so the reviewer judges it.

## `.agent/contracts/<item>.yaml` — the Definition of Done

Written before implementation and reviewed according to its tier.

```yaml
item: GH#42                      # the work item: tracker id (GH#n, ADO#n, …) or a requirements story id
stories: [S-02.01.03]            # optional: requirements.json stories this item changes or must preserve
title: Customers can cancel an order before it ships
tier: standard                   # light | standard | full
tier_reason: >-                  # why this tier: scope, code areas touched, data or auth impact
  New action on an existing page; reuses the existing refund flow unchanged; no auth or schema change.
criteria:
  - id: AC1                      # unique within the contract; never reused for a different criterion
    text: When a customer cancels an order, it disappears from their open orders and from the warehouse pick list.
    tests:                       # the test plan for this criterion
      - kind: e2e                # unit | integration | e2e | manual
        plan: Cancel as the customer, then check both lists as the customer and as a warehouse clerk.
    evidence: [test]             # evidence kinds the PR must show for this criterion: test | artifact | note
  - id: AC2
    text: Cancelling sends the existing confirmation email to the customer only.
    tests:
      - kind: integration
        plan: Mail sink receives exactly one message to the customer.
    evidence: [test]
out_of_scope:                    # optional: what this item deliberately does not change
  - Restoring a cancelled order.
design: [A11, A12]                 # docs/system-design.md statements this contract enforces (design-gated builds)
design_approval: "#99"            # design PR with an APPROVED review by a design approver; replaces contract-approved for full tier
# full tier only (required there):
rollback: How to undo the change in production, including data.
data_checks:
  - Row counts per status before and after the migration match the report in the PR.
```

Rules:
- **Criteria are observable outcomes**, written so a test can pass or fail on them. Seed them from the story's acceptance criteria when the item comes from requirements; add the ones the change itself introduces.
- **Preserve what exists.** When the change touches behavior covered by existing stories, add a criterion that the unchanged behavior still holds (regression criterion), with a test.
- `evidence` lists the kinds required; the gate also applies the tier minimum below.
- Changing the contract after review is allowed but visible in the PR diff; for full tier, re-request sign-off.

## Tiers

| Tier | Typical scope | Contract must have | Evidence minimum per criterion | Human review |
|---|---|---|---|---|
| light | copy, config, low-risk fixes | criteria + tests | any one item (a note is enough) | none up front; visible with the PR |
| standard | normal features and fixes | criteria + tests + evidence kinds | at least one `test` or `artifact` | quick review of the contract |
| full | auth, money, data migrations, regulated or safety-critical paths | all of the above + `rollback` + `data_checks` | at least one passing `test` | explicit sign-off: the `contract-approved` PR label, added by a human |

The agent proposes the tier and its reason; a human may raise or lower it. When unsure between two tiers, propose the higher one. The gate refuses a tier lower than the risk rules require for the files the PR changes.

## `.agent/evidence/<item>.yaml` — the proof

Filled in after implementation, before the PR is marked ready. One entry per contract criterion, same ids.

```yaml
contract: GH#42                  # must equal the contract's item
criteria:
  - id: AC1
    evidence:
      - test: e2e/orders/cancel.spec.ts::customer cancels an open order
      - artifact: .agent/artifacts/ac1-pick-list.png
  - id: AC2
    evidence:
      - test: tests/test_mail.py::test_cancel_sends_one_confirmation
      - note: Template text unchanged; only the trigger is new.
```

Evidence kinds:
- **`test: <path>::<name>`** — a test in this repository. `<path>` must exist. In CI the gate looks `<name>` up in the run's JUnit reports, not in the source, so a title built at run time (a parameterized case, a template literal) counts as the report writes it; it requires a **passing** result there, so a test that was skipped, failed or never ran is not evidence. A name that matches a family of cases (parameterized cases match by their base name) passes only when every case in it passed: one skipped case is enough to refuse it. For a test inside a describe block or class, use the innermost title. Locally, with `--no-results`, the gate can only check that `<path>` contains `<name>`.
- **`artifact: <path>`** — a file committed with the PR (screenshot, report, query output). Keep artifacts small; never include secrets or personal data.
- **`note: <text>`** — a short human-readable argument. Enough for light tier only.
- Any item may add `ci_run: <id or URL>` for traceability; the gate does not check it.

## `.agent/risk.yaml` — minimum tier by path (optional, human-owned)

```yaml
rules:
  - paths: ["src/Auth/**", "**/*Login*", "**/Web.config"]
    min_tier: full
    why: authentication and site configuration
  - paths: ["db/migrations/**"]
    min_tier: full
    why: data migrations
  - paths: ["src/**"]
    min_tier: standard
```

Globs match against repo-relative paths of the files the PR changes (`**` crosses directories). The highest matching `min_tier` wins. Agents must not edit this file; the gate fails a PR that changes it unless the tier is full and signed off.
