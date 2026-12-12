---
name: ci-pipeline
description: Install and wire the CI/CD pipeline (GitHub Actions) into a .NET + JavaScript-frontend application repository - build, unit tests, a sharded E2E suite that is fast from the first commit, an optional two-tier mode with a red-main alarm, the evidence gate on PRs, the parity job against the legacy system, the merge gates (design-change check, reviewer approval of exceptions and pending specs, merge check), and a gated deploy - with the process tools vendored and pinned. Use when a new application repository is created, or to upgrade the vendored tools.
argument-hint: "install | check | upgrade"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/ci_setup.py *)
---

# CI/CD pipeline

The pipeline is one workflow, `.github/workflows/ci.yml` (two small ones beside it judge the merge rule; see "Merge gates"):

| Job | When | Does |
|---|---|---|
| checks | always | `ci/e2e-plan.mjs`: which E2E and legacy jobs this run starts (see "Two tiers"), and whether a pull request changes more than documents (see "Document pull requests"); `ci/test-switch-check.mjs`: no test switched off in the source (see "Reports and switched-off tests"); on a PR, `ci/design-change-check.mjs`: every commit that changes the design is logged (see "Merge gates") |
| backend | not on a documents-only PR | restore, build, test (JUnit), publish |
| frontend | not on a documents-only PR | install, build, unit tests (JUnit) |
| e2e-full (1…N) | tiers off: always; on: main, nightly, manual, labelled PRs | the whole `new` suite once, in `E2E_SHARDS` shards, each building and starting its own app and data; an empty shard passes, and the first shard fails the run when the project `new` lists no tests at all |
| e2e-smoke | tiers on, PRs | the smoke set, the tests the work item's contract cites, the spec files the PR changes |
| e2e | PRs | the one E2E check to require: the planned E2E jobs passed; tiers on: main is not red |
| main-red | tiers on, main | opens, updates or closes the `BROKEN: main is red` item |
| evidence-gate | PRs | the `contract` skill's gate, on each contract the PR adds or changes (none fails), over every JUnit report from this run |
| parity-legacy, parity | schedule, manual, label `parity`/`parity-full`, a PR that changes the suite; with `LEGACY_EVERY_PR`, every PR (but documents only) and every push to main | legacy up (`ci/legacy-up.sh` or the composite action), the legacy suite in shards; `parity` first checks the reviewer's approval of every exception and pending allowance (`ci/check-exception-approvals.py`), then compares the legacy reports with `e2e-full`'s |
| deploy | push to main, `DEPLOY_ENABLED` = true | `ci/deploy.sh` behind the `production` environment's reviewers |

## Reports and switched-off tests

A test switched off checks nothing and passes every job. Two shipped checks refuse it; they are gates like the ones under "Merge gates".

- **`ci/junit-check.mjs`** runs after every test step, on that step's JUnit report: backend, frontend, `e2e-smoke`, each `e2e-full` shard and the accessibility scan, each `parity-legacy` shard. A skipped test, an inverted test (Playwright's `test.fail`, which passes because its check fails), a report with no test, or a missing report fails the job. A shard may be empty (`--allow-empty`): the first shard counts the whole suite, and the comparison fails when it compares no test (`parity.py compare` exits 1 on zero rows).
- **`ci/test-switch-check.mjs`** runs in the plan job, over every test file: `*.test.*`, `*.spec.*`, and scripts under a folder `test`, `tests`, `__tests__` or `e2e`, and C# files. It refuses the names `skip`, `only`, `todo`, `fixme`, `fail`, `fails`, `skipIf` and `runIf` as a member (`it.skip`, `ctx.skip()`, ``it[`fails`]``), as a key in braces (`const { fails } = it`, `{ skip: true }`), and as the type of a Playwright annotation; and `Skip =` in a C# attribute. Vitest's `it.fails` leaves no mark in a report, so only this check sees it. It reads text, not syntax: `assert.fail(…)`, a comment that names `it.skip`, or a variable called `skip` passed in a list is refused too. Throw instead, and name the variable otherwise.

## Document pull requests

A pull request whose every path is a document (`docs/`, `AGENTS.md`, `CLAUDE.md`, `FINAL-REPORT.md`; the same list as the merge rule's, `DOCUMENTS` in `ci/e2e-plan.mjs` and `UNREVIEWED_PATHS` in `ci/merge-check.mjs`: change both together) runs the `checks` job alone: the plan sets `code=false` and every other job is skipped. The merge rule then asks for `checks` alone; for any other pull request it asks for `backend`, `frontend`, `checks`, `e2e` and `evidence-gate`, so a code pull request whose jobs were skipped cannot merge. Paths are counted with removed files and a renamed file's old name: a code file moved under `docs/` is code. Pushes to `main` and the schedule always run everything.

- **Do not use workflow-level `paths` filters** for this: they leave no check run at all, and the rule could not tell "skipped" from "never ran".
- **A failed `checks` job stops the others** (they need its plan), so a design-log or switch-check failure shows first and alone.
- **Upgrading a repository** that had the jobs `e2e-plan` and `design-changes`: a pull request is judged by `main`'s copy of the rule, which still asks for `design-changes`. So it takes two gate pull requests: the first brings the `checks` job and the new `ci/merge-check.mjs` and keeps the old `design-changes` job; once it has merged, the second removes that job.

The gate and parity tools are **vendored** into `.agentic/` with the process version (`.agentic/VERSION`): CI never needs access to the plugin repository, and a run is reproducible from the commit alone. The pipeline scripts are copied into `ci/` and belong to the repository: edit them there.

Tool: `python3 ${CLAUDE_SKILL_DIR}/scripts/ci_setup.py` (`-h` for options).

## Fast from the first commit

Speed is built in at the scaffold, not retrofitted onto a finished suite. These hold in both modes; they are what makes the whole suite on every pull request affordable.

1. **Splittable start.** `ci/start-app.sh` takes a port and a database name (`APP_PORT`, `DB_NAME`) and records what it starts (`APP_PIDFILE`), so copies run side by side: shards, a local run beside a dev server, the culprit search. The suite then splits across jobs with nothing shared and nothing about the specs to prove.
2. **A test creates what it asserts on.** No assertion on the whole of a shared list, no reliance on rows another test left behind.
3. **Drivers read a page in one call,** never one browser round trip per row or cell.
4. **Drivers wait for the page, not the clock:** no fixed quiet period after each action; one shared helper (`e2e/drivers/settle.ts`), not a copy per driver.
5. **A time budget per test and per file** (`E2E_TEST_BUDGET_S`, `E2E_FILE_BUDGET_S`), reported on every run by `ci/time-budget.mjs`. Over budget is a ledger task, not something to live with.
6. **Tag the smoke set as specs are written** (` @smoke` at the end of the title): sign-in for each kind of user, one read and one write per area. Not afterwards.
7. **A suite runs once per event.** No two jobs run the same specs; parity reads `e2e-full`'s reports instead of running the new suite again.
8. **Fewer, fuller jobs.** Each job is billed rounded up to a minute and pays its own set-up; add a shard when a shard runs long, not before.
9. **A time limit on every step that starts an environment** (`timeout-minutes`, step named `infra: …`). That means what the pipeline brings in from outside: the database container, the browsers, the legacy environment. Starting the new application is not one of them (it migrates and seeds; its failure is the code's): it gets a time limit but no `infra:` name. Its failure is reported as infrastructure, not as a test result, and opens no red-main item.
10. **Know the queue rules.** A concurrency group holds one pending run; a third arrival cancels it. So pull requests share a group (a new commit cancels the older run) and every other run has a group of its own.
11. **Measure before fixing,** per-test times on a fresh database. A long-used database misleads.
12. **Nothing global to the application in a test** (a test clock, a shared cache, a fake directory, a fixed-length list any test can change). Give each test its own, or mark the file serial the day it is written.
13. **Generated test data carries a random part** (`uniq()`), not only the time and a counter.
14. **E2E jobs do not wait for the unit jobs:** they build what they run and start beside backend and frontend. The legacy job still waits (it is the expensive one).
15. **Runs on main are never cancelled,** so the run history is complete: the culprit search and the red-main figures read it.
16. **Waiting apart from working:** `ci/red-main-report.mjs` gives queue and run minutes per run; report the agent's own minutes waiting on CI per work item beside them.

## Two tiers (`E2E_TIERS`)

One switch: the repository variable `E2E_TIERS`. Exactly `on` is on; anything else, or no variable, is off. `gh variable set E2E_TIERS --body on`; `gh variable delete E2E_TIERS`.

- **In a harness build run, turn it on at the scaffold stage.** A repository handed to a team has it **off**; the handover notes say how to turn it on and when it pays: when pull requests wait for E2E more than for review.
- **Off:** every pull request and every push to main runs the whole suite once, split across `e2e-full` shards that each have their own database and application.
- **`LEGACY_EVERY_PR`** (workflow env, commented out in `ci.yml` and `merge-gate.yml`; exactly `on` is on): for a project whose legacy system starts in seconds, the whole legacy suite runs on every pull request that changes more than documents and on every push to main, as well as on the schedule, and the merge rule asks every such pull request for a passing legacy job. Set it in **both** files or in neither; `ci_setup.py check` fails when they differ. With the tiers on, a pull request that runs the whole legacy suite runs `e2e-full` instead of `e2e-smoke`, because the comparison reads the whole new suite's reports.
- **On:** a pull request runs `e2e-smoke`: the smoke set, plus the tests its contracts cite (the `test:` entries in the suite of the `.agent/evidence/<item>.yaml` files it adds or changes; the `stories:` and `design:` ids of the `.agent/contracts/<item>.yaml` files it adds or changes, which test titles carry), plus the spec files it adds or changes, plus whatever an `e2e:` line of its description names (spec paths, folders or ids; a repository without contracts uses this). Nothing is guessed from changed source files. The whole suite runs on main, nightly and by hand, and on a pull request labelled `e2e-full`, `parity` or `parity-full` (instead of the smoke tier).
- **Red main (on):** when any job of a run on main fails outside an `infra:` step (a unit job, the plan, a shard of the whole suite; `main-red` waits for those), `main-red` opens one item `BROKEN: main is red at <sha>`, or updates the open one: the failed jobs, the failing tests, the last green commit from the run history, the commits since with their pull requests, and the `ci/find-culprit.sh` command. It is assigned to the author of the newest merged pull request in that range. The next run on main in which they all pass, the whole suite with them, at a commit that contains the red one, closes it with a comment naming the run. The run history counts every job the same way (a run whose legacy job failed is red too). The job alone may write issues (`issues: write`; `actions: read`, `pull-requests: read`, `contents: read`).
- **Merging while red is blocked, not only forbidden:** while an item is open, the `e2e` check fails on every pull request except one labelled `fixes-main`. The check reads the state when it runs: after main is green, push or relabel to run it again.

**Required checks differ by mode, so require one that does not.** Off, the E2E jobs that must pass are `e2e-full (1)` … `(N)`; on, `e2e-smoke` and the red-main check. Branch protection cannot follow a variable, and a skipped matrix job reports once under its bare name (`e2e-full`), never as `e2e-full (1)`: requiring the shards would block every pull request with tiers on. So the `e2e` job checks the right ones for the mode, and the merge rule asks for `backend`, `frontend`, `checks`, `e2e`, `evidence-gate` in both (`checks` alone on a pull request of documents only); branch protection requires the one status `merge-gate`, which the rule sets (below). Turning the switch never needs a settings change.

**When main is red:** stop merging; `ci/find-culprit.sh LAST_GREEN HEAD -- <failing spec files> --grep '<titles>'` in a clone of its own bisects the range running only the failing tests, a fresh database per step; revert the commit it names unless the fix is small and obvious; reopen its work item with the failing test added to its contract. With tiers off there is no item: read the same from the failed run.

## Merge gates

Three gates are shipped in `ci/` and wired into both workflow templates. **Do not write your own:** install these, and change one only through a gate pull request (nothing else in it, the reviewer's approving review on its head). Each reads GitHub through `gh`; `GH_API_FIXTURE=<file.json>` answers from a file instead, which is how their tests run.

| Gate | Where it runs | Enforces |
|---|---|---|
| `ci/design-change-check.mjs` | job `checks`, every pull request | Every commit that changes `docs/system-design.md` or `docs/decisions/` is named, by its 7-character id, in the heading of an entry of `docs/design-changes.md`, and that entry has a line `- **Sections changed:** …` naming a section (`§10`, `10.2`), a statement (`A12`) or a decision record (`DR-07`). No exemption by commit message. A merge counts unless every design file in it is one side's change, or git's own conflict-free join of both, with nothing written or dropped by hand. With `DESIGN_CLASSES_REQUIRED` = `on`, every entry also needs ``- **Reviewer's class:** `same\|stronger\|weaker` (… PR #<n> review <id>)``, and GitHub must show that review: written by a login in `REVIEWER_LOGINS`, on the pull request that holds every commit the heading names, stating the class as `Design-change entry <n>: <class>`. |
| `ci/check-exception-approvals.py` | job `parity`, before the comparison | Every entry of `e2e/parity-exceptions.yaml` and of `e2e/pending-allowed.yaml` has an `approval` URL of a pull-request review in this repository that is APPROVED, by a login in `REVIEWER_LOGINS`, on a pull request that adds or changes the entry (it changes the file, and its base holds no entry with those fields), at a commit that carries the entry with the same fields (only `approval` may be added afterwards). Entries are compared as YAML reads them, so quoting and layout are free; a corrected entry needs the approval of the pull request that corrects it. A missing file has no entries. |
| `ci/merge-check.mjs` | workflow `merge-gate.yml`, on GitHub, which sets the status `merge-gate` on the head of every open pull request; by hand (`node ci/merge-check.mjs <pr>`) it reports the same rule and sets nothing | The merge rule on the pull request's head: the required checks passed on the newest workflow run (`checks` alone for a pull request of documents only); the legacy job passed when the pull request changes the suite; the last scheduled run on main is green (infrastructure failures apart) or the pull request is the `parity-full` fix; no open `BROKEN: main is red` item unless labelled `fixes-main`; a pull request that changes more than documents (anything outside `docs/`, `AGENTS.md`, `CLAUDE.md`, `FINAL-REPORT.md`: code, tests, their configuration, a gate, the exceptions file, the pending allow-list) has the reviewer's APPROVED review on the head, and a new commit needs a new one (of the reviewer's reviews on the head, the latest that is not a plain comment decides: a later request for changes, or a dismissal, withdraws the approval); a gate change changes nothing else (the first pipeline, whose base has no workflow, is exempt). By hand, run it by itself and act on its exit status: 0 may merge, 1 may not, 2 usage. |

- **The status `merge-gate` is what decides a merge,** and `main` requires it. `install` writes two more workflows beside `ci.yml`:
  - `merge-gate.yml` runs `MERGE_GATE=1 node ci/merge-check.mjs --all-open --status` when a pipeline run of a pull request or of the schedule ends, when a review arrives, and when a `BROKEN: main is red` item opens or closes. It judges every open pull request and sets `merge-gate` on each head: `success`, `failure` with the first reason, or `pending` while a check is still running. Its job is skipped, at no cost, for a pipeline run that was cancelled (a newer run on the same pull request follows) and for one of a push to `main` (no rule reads it; `main` going red arrives as the item). Adding or removing a label starts `ci.yml`, whose end starts the gate. One serial group, never cancelled in progress: the status is written by the script, so a cancelled run would leave the old one.
  - `merge-gate-trigger.yml` does nothing but start it after a review is submitted or dismissed; a plain comment skips its job. A review event, like a pull-request event, runs the pull request's own copy of a workflow, so the judging is never done in one: every event of `merge-gate.yml` runs the default branch's file, and it checks out the default branch, so a pull request cannot change the gate that judges it. Withholding the start fails closed: the status stays as it was.
  - **A status that stays `pending`** after everything has finished means an event that mattered started no gate run: run the last `merge-gate` run again (or push, or relabel), and it judges every open pull request afresh.
  - Who can loosen it: under `MERGE_GATE=1` the script does not read its five lists from the environment, and takes the reviewer's logins from the repository **secret** `REVIEWER_LOGINS` alone (while the secret is empty nobody's approval counts, and the run warns; the workflows never read the variable of that name). The lists change only in `ci/merge-check.mjs` itself, in a gate pull request.
  - What it does not stop: a workflow pushed on any branch runs with a token that can write a commit status, so an author who writes a workflow for the purpose can set `merge-gate` by hand. The status carries the URL of the run that set it; a status that does not point at a `merge-gate` run on the default branch is forged. Closing that needs a status set by an identity only the default branch can use (an App key in an environment secret restricted to `main`).
- **The comparison needs the allow-list.** `parity.py compare --pending-allowed e2e/pending-allowed.yaml` fails a test under `e2e/pending/` that the list does not name; an exception entry names one test by its full title and carries `approval` (the `parity-e2e` reference).
- **Repository secret and variables:** `REVIEWER_LOGINS` (comma-separated; the only logins whose review counts; empty means nothing can be approved, and no check falls back to `AGENT_LOGINS`), set as a **secret** by the repository's owner, which is the only place the gates on GitHub read it from (a variable can be set by more accounts, so the workflows do not fall back to one); and `DESIGN_CLASSES_REQUIRED` (set to `on` at the end of the part review; until then classes are not looked up). The workflow passes `GH_TOKEN`; the jobs need `contents: read` and `pull-requests: read`, which the workflow already grants.
- **Settings of `merge-check.mjs`** (environment, read on a run by hand; on GitHub only `E2E_DIR` and `LEGACY_EVERY_PR` are read, from `merge-gate.yml`, and the lists are the script's defaults; defaults fit the templates): `GITHUB_REPOSITORY` (unset: the repository of the checkout, from `gh repo view`), `REVIEWER_LOGINS` (unset: the repository variable), `REQUIRED_CHECKS` (default `backend,frontend,checks,e2e,evidence-gate`, for a pull request that changes more than documents; one of documents only needs `checks` alone), `LEGACY_EVERY_PR` (`on` when the pipeline runs the whole legacy suite on every pull request: then every pull request that changes more than documents needs a passing legacy job), `E2E_DIR`, `UNREVIEWED_PATHS` (the documents, which merge without the reviewer's approval: by default `docs/`, `AGENTS.md`, `CLAUDE.md`, `FINAL-REPORT.md`; everything else needs it), and `GATE_PATHS`, `REVIEWED_LISTS`, `GATE_COMPANIONS` (what counts as a gate: by default `.github/workflows/`, `ci/`, `.agentic/`, `e2e/lint/`; a gate change may carry `test/`, `.agent/`, `package.json`, `package-lock.json`; the reviewed lists need the approval even under an unreviewed path). A pipeline that adds a job every pull request must pass (a lint job, a comparison on every pull request) adds it to the default of `REQUIRED_CHECKS` in `ci/merge-check.mjs`.
- **Settings of `design-change-check.mjs`:** `DESIGN_PATHS` and `DESIGN_LOG`, when the design is not at the paths above.
- The parity job runs only when the whole legacy suite ran, so that is when the approvals are checked; `merge-check.mjs` asks for the reviewer's review of any pull request that changes either list whatever ran, as it does of every pull request that changes more than documents.

## `install`

1. `ci_setup.py install --backend-solution <sln> --backend-project <api csproj> --frontend-dir <dir> --frontend-dist <build output dir> [--pm npm|bun] [--e2e-dir <dir>] [--requirements <requirements.json>]`. Paths are relative to the repository root. It never overwrites an existing workflow, hook or `ci/` script without `--force` (hooks never).
2. **JUnit everywhere** (the gate and parity read JUnit, nothing else):
   - .NET: add `JunitXml.TestLogger` to every test project (`dotnet add <test csproj> package JunitXml.TestLogger`; with central package management it lands in `Directory.Packages.props`). Commit updated lock files.
   - Frontend: a `test:ci` script that runs the unit tests once and writes JUnit to `$JUNIT_OUTPUT` (Vitest: `vitest run --reporter=default --reporter=junit --outputFile.junit="$JUNIT_OUTPUT"`; Angular's unit-test builder: `ng test --watch=false --reporters=default --reporters=junit --output-file="$JUNIT_OUTPUT"`; Karma/Jest: their JUnit reporters). Quote the variable: checkouts and workspaces can have spaces in their paths, and `check` rejects it unquoted.
   - E2E: the `parity-e2e` suite in `--e2e-dir`, with `new` and (for parity) `legacy` targets in `e2e/targets.json`; the `new` target reads its address from `NEW_BASE_URL`. `--e2e-dir` is the Playwright project root, the directory that holds `package.json`, `playwright.config.ts` and `e2e/`; it is not the `e2e/` folder itself (pointing it there nests `e2e/e2e/`). The default `.` means the suite lives at the repository root.
3. **Hooks** in `ci/` (stubs fail on purpose until filled):
   - `start-app.sh`: start `out/backend` and `out/frontend` in the background on the URLs of the `new` target, wait until both answer, seed test data. Honour `APP_PORT`, `DB_NAME` (a fresh database) and `APP_PIDFILE` (append every process id started) from the first commit.
   - `legacy-up.sh`: bring the legacy system up on the runner and seed it, or check that a reachable long-running instance answers. Hosted runners have changing IP addresses, so an environment locked to one IP is unreachable from them: build the legacy system on the runner (set the repo variable `PARITY_RUNNER`, e.g. `windows-latest`), or use a self-hosted runner that can reach it.
   - Or, when the legacy environment is packaged as a composite action, add `.github/actions/legacy-up/action.yml` that `uses:` it; the parity job then runs that action instead of `legacy-up.sh`. Same-owner private actions need the source repo's Actions access set to the owner.
   - `deploy.sh`: deploy `out/`; credentials only from the `production` environment's secrets.
4. **Repository settings** (ask a human; agents don't change protection rules):
   - Secret `E2E_ENV`: `KEY=VALUE` lines for test accounts (e.g. passwords named in `targets.json`). Node variant: secret `CI_DB_PASSWORD`, a throwaway password for the database service container.
   - Variables: `AGENT_LOGINS` (the accounts the agent acts as, for the gate's sign-off check), `REVIEWER_LOGINS` (the reviewer's identity, for a run of `merge-check.mjs` by hand only, which reports and decides nothing), `DESIGN_CLASSES_REQUIRED` (`on` from the end of the part review; see "Merge gates"), `DESIGN_APPROVERS` (design-gated builds: the logins whose APPROVED review on the design PR signs off a full-tier contract), `E2E_TIERS` (above), optional `PARITY_RUNNER`, `DEPLOY_ENABLED`.
   - Secret `REVIEWER_LOGINS`: the reviewer's logins, comma-separated: the only logins whose approving review counts as the reviewer's. Every gate on GitHub reads the secret and nothing else; while it is empty the gates accept no approval, and no check falls back to the variable of the same name or to `AGENT_LOGINS`.
   - Branch protection on `main`: require the status `merge-gate`, once `merge-gate.yml` is on `main` (before that nothing sets it, and a protected `main` would refuse the first pull requests).
   - Labels: `e2e-full`, `parity`, `parity-full`, `fixes-main`.
   - Environment `production` with required reviewers.
5. `ci_setup.py check`, then push a branch and open a draft PR; it must be green before any feature work.
   **Then show that every step can fail,** before any feature work: for each `run:` step of `ci.yml`, push a break that makes that step fail (a failing unit test, a skipped one, a wrong path, an emptied report, a spec that fails on one side), see the run go red at that step, and revert. Breaks in different jobs can share a push; a job stops at its first failed step, so its later steps need pushes of their own. Record each in `docs/ci-step-proofs.md`, one table row per step: `| job | step | the break made | URL of the red run |`, the step named by its `name:` or, without one, by the first line of its command. `ci_setup.py check --step-proofs docs/ci-step-proofs.md` fails while a step has no row or a row has no run URL; steps named `infra: …`, steps that run only after a failure, and steps that cannot fail by design (`|| true`, the time budget) need none. The check reads the form only: the reviewer opens the runs. A step added later gets its row in the pull request that adds it. The scaffold's first spec carries ` @smoke` (with tiers on, a smoke tier that selects nothing fails). Add the `parity` label once to prove the parity job. Specs proven on the baseline land in the PR that implements their stories, so the suite stays green on `main`.

## Node back end (`--backend node`)

For a TypeScript/Node back end (npm workspaces), use `ci_setup.py install --backend node --backend-dir <api workspace dir> --frontend-dir <web workspace dir> --frontend-dist <web build dir> [--e2e-dir .] [--node-version 24]`. It renders `templates/workflows/ci-node.yml` instead of the .NET template, with the same E2E, tier and parity jobs:

| Job | Does |
|---|---|
| backend | `npm ci`, waits for the SQL Server service container (`ci/wait-db.sh`), `db:migrate` + `db:seed`, `build`, `test:ci -w <backend-dir>` (JUnit) |
| frontend | `npm ci`, `build -w <frontend-dir>`, `test:ci -w <frontend-dir>` (JUnit) |
| e2e-smoke, e2e-full | services SQL Server + smtp4dev mail catcher (web on :5000, SMTP on :25) per job; build from source, `ci/start-app.sh`, Playwright `new` project |
| parity-legacy | `legacy-up` composite action on `PARITY_RUNNER`, the legacy suite in `LEGACY_SHARDS` shards |

- No deploy job: add one only when the project deploys.
- Each workspace with tests needs a `test:ci` script writing JUnit to `"$JUNIT_OUTPUT"` (Vitest: `vitest run --reporter=default --reporter=junit --outputFile.junit="$JUNIT_OUTPUT"`).
- Hooks: `start-app.sh` (migrate, seed, start the built app in the background, wait until it answers on the `new` target URL), `wait-db.sh` (poll the DB until it accepts connections, with a bound), `db-up.sh` (only if the new app must run on the parity runner), `legacy-up.sh` (unless the composite action exists).
- `check` knows the variant from the workflow header and checks the Node hooks instead of `deploy.sh`; there is no test-project (`.csproj`) check to satisfy.

## `upgrade`

Re-run `install` with the same options (the workflow, hooks and `ci/` scripts are kept; `.agentic/` is refreshed to the plugin's current version; `--force` replaces the workflow and scripts, never the hooks). Commit `.agentic/` in its own commit so the diff shows exactly which process version changed.

## Notes

- Creating a PR with a label starts two runs; the PR concurrency group cancels the older one. Read the newer run.
- Keep app-specific commands in the hooks and the workflow's `env` block, so the workflow stays comparable across projects.
- The scripts' tests are in the harness repository (`tests/test_ci_scripts.py`); the scripts use node's standard library only, except `check-exception-approvals.py`, which `uv` runs with PyYAML.
