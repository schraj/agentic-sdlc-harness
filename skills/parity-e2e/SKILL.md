---
name: parity-e2e
description: Pin a legacy system's behavior with a Playwright E2E suite derived from the requirements, and run the same suite against the legacy and the new system to prove equivalence; every difference is a defect or an approved, documented change. Use when rewriting or replacing a system, after reconcile has produced requirements.
argument-hint: "init | write [epic or story ids] | run [--targets legacy,new] | triage"
allowed-tools: Bash(uv run ${CLAUDE_SKILL_DIR}/scripts/parity.py *)
---

# Parity E2E

The suite is the executable form of the requirements: it passes on the legacy system first, then keeps the rewrite honest. Specs are written once; a driver per target knows how to drive each UI.

Read first: `${CLAUDE_SKILL_DIR}/references/parity-contract.md` (layout, spec and driver rules, outcome classes, exceptions). Tool: `uv run ${CLAUDE_SKILL_DIR}/scripts/parity.py` (`-h` for all commands).

## `init` — once, in the new system's repository

1. `parity.py init` copies `playwright.config.ts`, `e2e/fixtures.ts`, `e2e/drivers/`, the `targets.json` and exceptions templates, and the checks of the new application alone (`playwright.checks.config.ts`, `e2e/checks/`: an accessibility scan of the pages listed in `e2e/checks/pages.ts`, outside the comparison; run it with `npx playwright test -c playwright.checks.config.ts`). Run it from the skill's `scripts/`: a copy of the script alone (as `ci/` has it) has no templates beside it and fails unless given `--templates <the skill's templates folder>`. Then `npm i -D @playwright/test @axe-core/playwright` and `npx playwright install chromium`.
2. Fill `e2e/targets.json`: the legacy system is the `baseline`; give each target its base URL, its test accounts per requirements role, and a `reset` command that restores the seed data. Passwords go in environment variables, never in the file.
3. Check that each target answers before writing anything.

## `write` — specs from requirements

1. **Plan coverage.** From `requirements/requirements.json`, take the in-scope stories for the requested epics or ids. **Where the project classes its criteria** (a `docs/criteria-classes.tsv`, as the brief describes), write comparison specs for the `required` criteria only: the other classes are not compared with legacy, and nothing may pin a `gap`. For each, decide how it's observable through the UI or its side effects (emails in the mail sink, files downloaded). A story that can't be tested end to end (pure scheduled job, internal calculation) is listed in the final report with the reason and left to unit tests; don't fake it through the UI.
2. **Driver first, on the legacy system.** Explore the legacy UI with Playwright (`npx playwright codegen <url>` or scripted page reads) and add domain actions and readers to `driver.ts` and the legacy driver. Name them for what the user is trying to do, not for the legacy screens, and keep drivers dumb (see the reference).
3. **Specs.** One `describe` per story, titled `[<story id>] <story title>`; one test per acceptance criterion or flow. Assert what the criterion states. Where the project classes its criteria, a spec asserts the `required` behavior as the business would state it, never an accident of how legacy is built (sort order from a language default, cookie values, reload behavior). Where it does not, specs pin what the legacy system does, including today's odd behavior.
4. **Prove on the baseline.** `parity.py run --targets legacy` (or `npx playwright test --project legacy`). Every spec must pass on the legacy system before it counts. A failure means the spec or driver is wrong, or the requirement is; re-read the code and the story, and report a story error as a new knowledge base record (`records/<number>-<slug>.md` with the catalogue header, see the kb-bootstrap contract), fix the story in the requirements and republish it, instead of bending the spec.
5. **Write each other target's driver against its own UI**, once that UI exists; the interface constrains what the new system must let users do, not how its screens look. **Bring it up the same way** before reading any result as a difference: run the suite on it and, for every failure, open the trace or error context. A failure that's a timeout or a missing element is almost always the driver (different routes, classes or accessible names); fix the driver, not the spec. Only a failed assertion on a value is a candidate difference.
6. **Setup never depends on behavior another story tests.** If a spec needs a shipped order, it must not rely on checkout to produce it; that's the checkout story's job. Otherwise one approved change shows up as regressions in unrelated stories. When a rule needs data the seed lacks, add a `given…` setup action to the driver (see the reference) and implement it on every target, rather than leaving the rule to unit tests on the new side only.
7. **Specs written ahead of the new system go in `e2e/pending/`**, outside the default test directory, so the new system's `e2e` job stays green until each story is built. Prove them on the baseline with `E2E_PENDING=1 parity.py run --targets legacy` (the config then includes `e2e/pending/`). The change that implements a story moves its `describe` block into `e2e/specs/` and implements the driver methods it needs on the new target. A pending test passes the comparison only while `e2e/pending-allowed.yaml` names it by its full title, with a reason and the reviewer's approving review (see the reference); remove the entry when the spec moves.
8. Parallel subagents can write specs per epic: brief each with the reference, the driver interface, and its story ids; they add driver methods in their own files and the main agent merges `driver.ts`. Specs must create their own data with `uniq()` so they don't collide.

## `run` — compare targets

`parity.py run` resets each target, runs the suite once per target with JUnit output to `reports/parity/<target>.xml`, then runs `compare`. Add `--compare-args "--requirements <path> --summary <file>"` for story coverage and a markdown report (in CI, `$GITHUB_STEP_SUMMARY`). The new target's JUnit report is valid test evidence for the `contract` skill's gate.

## `triage` — every difference gets a decision

For each non-parity result:
- **regression** (legacy passes, new fails): fix the new system. Only if the business decided the behavior should change is it an `approved-change` exception, with the decision as `difference`.
- **divergence** (legacy fails, new passes): the spec doesn't match legacy, so it was never proven on the baseline. Find out why: usually a flaky or reset problem on the legacy side.
- **broken** (both fail): fix the spec, driver or environment first; nothing else in the run is trustworthy until broken tests are fixed. A failure whose error starts `setup:` is broken on that target even if the other passes.
- **not run**: the baseline skipped or lacked the test; run it there.
- Known legacy bug fixed in the new system: the spec asserts the correct behavior, so legacy fails it and it shows as a divergence; list it as `legacy-bug` with the bug id and the legacy file and line that establish the defect. No spec pins the defect on legacy. Every exception entry names one test by its full title and carries the URL of the reviewer's approving review; its author does not approve it.

Parity proves that behavior was preserved, not that the new UI is good; usability needs its own review.

Never edit a spec to make the new system pass unless the story itself was wrong (then fix the story too). Remove exceptions the report lists as stale.

## Report

Stories in scope, stories with specs, stories preserved (parity or approved), untested stories with reasons; where criteria are classed, the `required` criteria at each of three levels (shown on both targets, held by a test on the new target only, not tested); regressions, approved differences by kind, and stale exceptions.
