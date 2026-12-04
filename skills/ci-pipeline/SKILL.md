---
name: ci-pipeline
description: Install and wire the CI/CD pipeline (GitHub Actions) into a .NET + JavaScript-frontend application repository - build, unit tests, E2E, the evidence gate on PRs, the parity job against the legacy system, and a gated deploy - with the process tools vendored and pinned. Use when a new application repository is created, or to upgrade the vendored tools.
argument-hint: "install | check | upgrade"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/ci_setup.py *)
---

# CI/CD pipeline

One workflow, `.github/workflows/ci.yml`:

| Job | When | Does |
|---|---|---|
| backend | always | restore, build, test (JUnit), publish |
| frontend | always | install, build, unit tests (JUnit) |
| e2e | after both | starts the built app (`ci/start-app.sh`), runs the Playwright suite's `new` project (JUnit) |
| evidence-gate | PRs | the `contract` skill's gate over every JUnit report from this run |
| parity | label `parity`, nightly, manual | legacy up (`ci/legacy-up.sh`), new app up, `parity.py run`; summary on the run page |
| deploy | push to main, `DEPLOY_ENABLED` = true | `ci/deploy.sh` behind the `production` environment's reviewers |

The gate and parity tools are **vendored** into `.agentic/` with the process version (`.agentic/VERSION`): CI never needs access to the plugin repository, and a run is reproducible from the commit alone.

Tool: `python3 ${CLAUDE_SKILL_DIR}/scripts/ci_setup.py` (`-h` for options).

## `install`

1. `ci_setup.py install --backend-solution <sln> --backend-project <api csproj> --frontend-dir <dir> --frontend-dist <build output dir> [--pm npm|bun] [--e2e-dir <dir>] [--requirements <requirements.json>]`. Paths are relative to the repository root. It never overwrites an existing workflow or hook without `--force`.
2. **JUnit everywhere** (the gate and parity read JUnit, nothing else):
   - .NET: add `JunitXml.TestLogger` to every test project (`dotnet add <test csproj> package JunitXml.TestLogger`; with central package management it lands in `Directory.Packages.props`). Commit updated lock files.
   - Frontend: a `test:ci` script that runs the unit tests once and writes JUnit to `$JUNIT_OUTPUT` (Vitest: `vitest run --reporter=default --reporter=junit --outputFile.junit="$JUNIT_OUTPUT"`; Angular's unit-test builder: `ng test --watch=false --reporters=default --reporters=junit --output-file="$JUNIT_OUTPUT"`; Karma/Jest: their JUnit reporters). Quote the variable: checkouts and workspaces can have spaces in their paths, and `check` rejects it unquoted.
   - E2E: the `parity-e2e` suite in `--e2e-dir`, with `new` and (for parity) `legacy` targets in `e2e/targets.json`. `--e2e-dir` is the Playwright project root, the directory that holds `package.json`, `playwright.config.ts` and `e2e/`; it is not the `e2e/` folder itself (pointing it there nests `e2e/e2e/`). The default `.` means the suite lives at the repository root.
3. **Hooks** in `ci/` (stubs fail on purpose until filled):
   - `start-app.sh`: start `out/backend` and `out/frontend` in the background on the URLs of the `new` target, wait until both answer, seed test data.
   - `legacy-up.sh`: bring the legacy system up on the runner and seed it, or check that a reachable long-running instance answers. Hosted runners have changing IP addresses, so an environment locked to one IP is unreachable from them: build the legacy system on the runner (set the repo variable `PARITY_RUNNER`, e.g. `windows-latest`), or use a self-hosted runner that can reach it.
   - Or, when the legacy environment is packaged as a composite action, add `.github/actions/legacy-up/action.yml` that `uses:` it; the parity job then runs that action instead of `legacy-up.sh`. Same-owner private actions need the source repo's Actions access set to the owner.
   - `deploy.sh`: deploy `out/`; credentials only from the `production` environment's secrets.
4. **Repository settings** (ask a human; agents don't change protection rules):
   - Secret `E2E_ENV`: `KEY=VALUE` lines for test accounts (e.g. passwords named in `targets.json`). Node variant: secret `CI_DB_PASSWORD`, a throwaway password for the database service container.
   - Variables: `AGENT_LOGINS` (the accounts the agent acts as, for the gate's sign-off check), `DESIGN_APPROVERS` (design-gated builds: the logins whose APPROVED review on the design PR signs off a full-tier contract), optional `PARITY_RUNNER`, `DEPLOY_ENABLED`.
   - Branch protection on `main`: require `backend`, `frontend`, `e2e` and `evidence-gate`.
   - Environment `production` with required reviewers.
5. `ci_setup.py check`, then push a branch and open a draft PR; it must be green before any feature work (the `e2e` job passes with no specs yet). Add the `parity` label once to prove the parity job. Specs proven on the baseline land in the PR that implements their stories, so `e2e` stays green on `main`.

## Node back end (`--backend node`)

For a TypeScript/Node back end (npm workspaces), use `ci_setup.py install --backend node --backend-dir <api workspace dir> --frontend-dir <web workspace dir> --frontend-dist <web build dir> [--e2e-dir .] [--node-version 24]`. It renders `templates/workflows/ci-node.yml` instead of the .NET template:

| Job | Does |
|---|---|
| backend | `npm ci`, waits for the SQL Server service container (`ci/wait-db.sh`), `db:migrate` + `db:seed`, `build`, `test:ci -w <backend-dir>` (JUnit) |
| frontend | `npm ci`, `build -w <frontend-dir>`, `test:ci -w <frontend-dir>` (JUnit) |
| e2e | services SQL Server + smtp4dev mail catcher (web on :5000, SMTP on :25, `/api/messages` like the legacy mail catcher); build from source, `ci/start-app.sh`, Playwright `new` project |
| parity | `legacy-up` (composite action or hook), `ci/db-up.sh` (a database server for the new app on the same runner, e.g. windows), build, `ci/start-app.sh`, `parity.py run` |
| evidence-gate | as above |

- No deploy job: add one only when the project deploys.
- Each workspace with tests needs a `test:ci` script writing JUnit to `"$JUNIT_OUTPUT"` (Vitest: `vitest run --reporter=default --reporter=junit --outputFile.junit="$JUNIT_OUTPUT"`).
- Hooks: `start-app.sh` (migrate, seed, start the built app in the background, wait until it answers on the `new` target URL), `wait-db.sh` (poll the DB until it accepts connections), `db-up.sh` (parity runner only), `legacy-up.sh` (unless the composite action exists).
- `check` knows the variant from the workflow header and checks the Node hooks instead of `deploy.sh`; there is no test-project (`.csproj`) check to satisfy.

## `upgrade`

Re-run `install` with the same options (the workflow and hooks are kept; `.agentic/` is refreshed to the plugin's current version). Commit `.agentic/` in its own commit so the diff shows exactly which process version changed.

## Notes

- Creating a PR with a label starts two runs; the workflow's concurrency group cancels the older one. Read the newer run.
- Keep app-specific commands in the hooks and the workflow's `env` block, so the workflow stays comparable across projects.
