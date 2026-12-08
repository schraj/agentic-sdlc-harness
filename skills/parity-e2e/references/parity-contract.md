# Parity suite: specs, drivers, targets, exceptions

One Playwright suite runs against every target (the legacy app and the new one). Specs say **what** the system does, from the requirements. Drivers say **how** to do it on one target's UI. A difference in results is either a defect or an approved, documented change.

```
e2e/
  targets.json              targets: base URL, driver, reset command
  fixtures.ts               `test` with a `driver` fixture for the current target
  drivers/
    driver.ts               the Driver interface: login per role + domain actions
    legacy.ts, new.ts       one implementation per target
    settle.ts               the one wait after an action: for the page, not the clock
  specs/**/*.spec.ts        target-neutral specs, one describe per story
  pending/**/*.spec.ts      proven on the baseline, story not built on the new system yet
  parity-exceptions.yaml    approved differences, one test per entry, each with the reviewer's approval
  pending-allowed.yaml      the tests allowed to wait in pending/, each with the reviewer's approval
playwright.config.ts        one Playwright project per target
```

## Specs

- **One `describe` per story, titled with its id**: `test.describe('[S-02.01.03] Customer cancels an order', …)`. Each `test` is one acceptance criterion or one flow; the story id in the title is how results map back to requirements.
- **Assert outcomes the user can observe**: what's listed, the message shown, the value stored as it later reads back, who received an email. Assert exact messages and values only when the requirement fixes them; otherwise assert the meaning (the item is gone, an error is shown).
- **Use only the driver** to act and read. A spec never touches a selector, URL or framework detail. If a spec needs something the driver lacks, add a domain action to `driver.ts` and implement it in every driver.
- **Independent and repeatable**: each test creates the data it needs with unique names (`uniq('Item')`), or relies only on the seed that every target's reset restores. No test depends on another test's leftovers or on run order.
- **A test creates what it asserts on.** Never assert on the whole of a shared list (it grows with every run); find the rows the test made. **Nothing global to the application** (a test clock, a shared cache, a fake directory, a list of fixed length any test can change): give each test its own, or mark the file `test.describe.configure({ mode: 'serial' })` the day it is written, with the reason. These keep the suite splittable across shards and workers (the `ci-pipeline` skill).
- **Tag the smoke set as you write**: append ` @smoke` to the title of the tests that sign in each kind of user and do one read and one write per area. The title changes on every target alike, so parity pairs them as before.
- **Data the seed lacks comes from setup actions**, not from skipping the rule. When a rule needs data the seed doesn't have (combinations the seed doesn't cover, a record in an unusual state), the spec creates it with the driver's `given…` actions before acting. Don't leave a rule untested on the baseline because the seed can't show it.
- **Same spec, same expectation, every target.** Never branch on the target inside a spec. A behavior that exists on one target only is tagged in its title (`@legacy-only` or `@new-only`) and listed in the exceptions file.

## Drivers

- A driver does **navigation, input and reading**, nothing else: no assertions, no retries that hide failures, no translating one target's values into the other's (no mapping "Shipped" to "Dispatched"). Return what the UI shows, trimmed, as strings or plain objects.
- **Parse formats, never meanings.** A reader may turn a display format into a plain value, so specs don't depend on presentation: a date shown as "29/10/2026" or "Oct 29, 2026" becomes `2026-10-29`; "$50,000" becomes `50000`. It never maps one word or state to another. If the requirement fixes the format, read the text as shown.
- **Name driver methods for user goals, not screens.** `placeOrder(items)`, `listOpenOrders()`; never `clickNext()`, `fillStep2()`, `openDetailsTab()`. The interface is written first against the legacy UI, and every method shaped like a legacy screen forces the new UI to copy that screen. Review `driver.ts` for page, step and widget names before writing specs.
- Readers return **domain data** (`listOpenOrders(): Promise<{number, placed}[]>`), so specs compare meaning, not markup.
- **Setup actions (`given…`)** create preconditions by the target's most direct supported means, in order of preference: a script against the target's data store run through the same tooling as `reset`, a test-only seeding endpoint (new system only, disabled outside test environments), an API, and last an admin screen. They are never the behavior the spec tests, and when they go through another story's UI they must not rely on what that story's specs assert. A setup action that can't complete throws an error starting `setup:`, so triage reads the result as **broken**, not as a regression.
- `loginAs(role)` signs in as one of the requirements' roles with the target's test accounts; credentials come from `targets.json` or environment variables, never from specs.
- Prefer accessible locators (`getByRole`, `getByLabel`, visible text) over CSS and generated ids; legacy UIs often need CSS, and that's what drivers are for.
- Wait for the outcome, not for time, and always with a bound: poll the condition or `locator.waitFor({ timeout })`, never a fixed sleep. A driver wait that runs into the test timeout hides what actually happened; return and let the spec's assertion report it. After an action, wait for the page with the one shared helper (`drivers/settle.ts`), never a fixed quiet period copied into each driver.
- **Read a page in one call**: one `evaluate` or `allInnerTexts()` that returns the rows, never one browser round trip per row or cell.

## `targets.json`

```json
{
  "baseline": "legacy",
  "targets": {
    "legacy": { "baseURL": "https://legacy.example", "driver": "legacy", "ignoreHTTPSErrors": true,
                "reset": "./scripts/reset-legacy.sh" },
    "new":    { "baseURL": "http://localhost:5000", "driver": "new", "reset": "npm run db:reset" }
  }
}
```

`baseline` is the system whose behavior is being preserved. `reset` (optional) runs through the shell before that target's tests and must restore the seed data; when it differs per environment, take it from a variable that fails if unset (`"reset": "${LEGACY_RESET_CMD:?set it}"`) rather than defaulting to a no-op. `baseURLEnv` (optional) names an environment variable that overrides `baseURL`, for a target that lives at a different address locally and in CI; keep `baseURL` as the CI value so the workflow needs no extra setting.

## Outcomes

`parity.py compare` puts each test in one class, comparing the baseline with every other target:

| Baseline | Other target | Class | Meaning |
|---|---|---|---|
| pass | pass | parity | behavior preserved |
| pass | fail or missing | **regression** | the new system lost a behavior |
| fail | pass | **divergence** | the systems differ; often a legacy bug fixed, or a spec that encodes the new behavior |
| fail | fail | **broken** | the spec or the environment is wrong; fix before trusting anything else |
| skipped or missing on the baseline | any | **not run** | no comparison was made |

Every class except parity fails the run unless an exception approves it.

## `parity-exceptions.yaml`

```yaml
exceptions:
  - test: "orders/cancel.spec.ts :: [S-03.02.01] Customer cancels an order › a cancelled order cannot be shipped"
    kind: legacy-bug                  # legacy-bug | approved-change | legacy-only | new-only
    difference: B-04                  # where it is recorded: a difference id, a requirements bug, a decision link
    reason: Legacy lets a cancelled order be shipped; the new app refuses (B-04).
    approval: https://github.com/OWNER/REPO/pull/57#pullrequestreview-123456
```

- **One entry names one test by its full title** (`<spec file> :: <title path>`, as the JUnit report gives it). A story id or a fragment of a title is not accepted: an entry excuses one test only, and a second entry for the same test is refused.
- `legacy-bug`: the new system fixes a confirmed defect (a requirements bug id). The spec asserts the correct behavior and fails on the baseline; no spec pins the defect.
- `approved-change`: the business decided to change the behavior (a question id or decision link).
- `legacy-only` / `new-only`: the behavior exists on one target by design.
- `approval` is the URL of the reviewer's approving pull-request review: an entry is approved by the reviewer, not by its author. CI checks the review (`ci/check-exception-approvals.py`, shipped by the `ci-pipeline` skill).

Each exception also needs a `reason` and a `difference`. Exceptions that no longer match a difference are reported as stale, so they get removed when the behavior converges.

## `pending-allowed.yaml`

```yaml
pending:
  - test: "pending/orders/refund.spec.ts :: [S-03.04.01] Customer asks for a refund › shows the refund as requested"
    reason: Waits for the refunds work item.
    approval: https://github.com/OWNER/REPO/pull/58#pullrequestreview-123457
```

A test under `pending/` that only the baseline ran has the class **pending**. It passes the comparison only when this list names it by its full title, with a `reason` and the reviewer's `approval` (checked in CI like an exception's). A missing file allows nothing; an exception never excuses a pending test; a pending test that fails on the baseline is **broken** whatever the list says. Entries no pending test matches any more are reported as stale.
