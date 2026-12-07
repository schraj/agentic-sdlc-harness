# The brief (version 4, generic)

This is the brief given to the building agent. It has two parts, between marker comments that
`operator/build.sh setup` reads:

- the **launch prompt**, the first message of the first session;
- **`CLAUDE.md`**, placed root-owned in the agent's launch directory, so every session and every
  resume starts from it.

The text is generic: everything that belongs to one target application or one run is a placeholder,
written `{{LIKE_THIS}}`. Setup fills them from two places and stops if any is left:

- **`config.env`** gives the values that belong to the operator's machine and GitHub account:
  `{{RUN}}`, `{{OWNER}}`, `{{APP_REPO}}`, `{{NOTES_REPO}}`, `{{LEGACY_REPO}}`, `{{ARM_USER}}`,
  `{{AGENTIC_WORKSPACES}}`, `{{LEGACY_URL}}`, `{{AGENT_APP_LOGIN}}`, `{{PARITY_RUNNER}}`,
  `{{APP_VISIBILITY}}`.
- **A project profile** gives the rest: what the target is, what this run builds and why, the stack,
  the owner's priorities, and the test environment. [`project.example.md`](project.example.md) is the
  profile of the process-check run (one feature, end to end); copy it and change the values.

"The build scope" in the text means whatever the profile says this run builds. "Astra" is the second
reviewer's model (GPT-6.2 Astra, through the Codex CLI). The skills named under "How to work" are in
[`../skills/`](../skills/). What changed from version to version, and why, is in `CHANGELOG.md`.

The process-check run was launched from this text with its values written inline; the split into a
generic text and a profile was made for publication. Nothing above or below the two marked blocks is
shown to the agent.

<!-- BEGIN LAUNCH PROMPT -->
Analyze the legacy web application in {{LEGACY_REPO}} and rewrite {{BUILD_SCOPE}} as a new application, as CLAUDE.md in this directory describes. CLAUDE.md gives the goal, the environment, the inputs you may use, the rules, the gates at which you stop, and when you are done. Work autonomously until one of the stopping cases in CLAUDE.md applies.
<!-- END LAUNCH PROMPT -->

<!-- BEGIN CLAUDE.md -->
# Run brief ({{RUN}})

## Goal

Analyze the legacy web application in `{{LEGACY_REPO}}` and rewrite {{BUILD_SCOPE}} as a new application in {{STACK}}. What this run builds is called "the build scope" below. The build scope must do what the legacy application does there.

{{RUN_PURPOSE}} Do not build beyond the build scope. Work with the process skills in `.claude/skills/` of this directory (section "How to work").

This run is studied afterwards: your session transcripts and every human action are recorded, and the result is judged on what was built, how well it is shown to match the legacy application, and whether a newcomer could maintain it. **You have no budget to manage.** Do each step as thoroughly as it deserves; never shorten, combine or skip work to save time or money.

A person, the operator, reviews at the gates and may answer an item at any time. Never wait for him outside a gate: when something is unclear, decide, record the assumption as a question item, and carry on.

## Scope

- **Legacy code:** the repo `{{LEGACY_REPO}}`, a copy of the legacy project's code at commit `{{LEGACY_COMMIT}}`. {{TARGET_DESCRIPTION}}
- **In scope:** `{{IN_SCOPE_PROJECT}}/` and the projects it depends on.
- **Out of scope:** {{OUT_OF_SCOPE_TREES}}; migrating data from the legacy database; deploying to any server.
- **Analyze** all of the in-scope code. The knowledge base and the requirements cover every kind of user.
- **Build** the build scope only: {{BUILD_SCOPE_DETAIL}}, with the foundation that needs. Record everything else as not built, by feature: {{NOT_BUILT}}.
- **Rules that follow from the size of the build:** {{SCOPE_RULES}}

## The operator's constraints and priorities

These are decided. Design within them; do not reopen them as alternatives.

- **Stack:** {{STACK}}. **Database:** {{DATABASE}}.
- **Standards of the organization:** {{ORG_STANDARDS}}
- **Addresses:** the new application's addresses never carry the legacy technology's file extensions (`.aspx`, `.php` and the like). This is an approved change, listed once in `docs/differences.md`; it is not a question for the operator. The design says what a request to an old address gets.
- **First priority:** {{FIRST_PRIORITY}}
- **A floor for security and operation,** which applies to what is built, whatever legacy does: sign-in, account creation, password reset and password change limit repeated attempts; mail is sent over an encrypted, authenticated connection where the relay offers one; no default in the repository is unsafe unless overridden (test-only routes are off unless switched on, and links are never built from a request's `Host` header); the script that creates required reference data creates no test accounts; responses carry the usual security headers (content security policy, no framing, no content sniffing); the application reports unhealthy when it cannot reach its database or mail relay. Each floor item is a quality requirement with a test. Where a floor item changes behavior a user can observe, it is an `approved-change` difference. Further floor items for this project: {{EXTRA_FLOOR_ITEMS}}
- **Appearance.** {{APPEARANCE}}
- **Economy.** Build only what a story, a quality requirement or a design statement asks for. Use the conventional choice for a job unless the design says why not. Solve the same problem the same way everywhere. Do not hand-write what a maintained library does when the design names that library.

## Legacy defects and the owner's known items

- **The owner's known items.** The owner wants these items from the legacy project's tracker addressed: {{OWNER_KNOWN_ITEMS}}
- **Defects you find yourself.** Fix a defect if it loses, corrupts or exposes data, or blocks the user from finishing a task. Keep every other behavior a user can observe as legacy has it, including behavior that looks wrong.
- **Every difference is listed once,** in `docs/differences.md`, with its item and one of these kinds. No other kind exists; anything else is a regression, listed with your recommendation; that includes a feature legacy does not have, until the owner approves it.
  - `approved-change`: the owner's known items, the floor items above, and what "Appearance" above says to list.
  - `legacy-bug`: a fix under the rule above, with a spec on the legacy side that passes on legacy and pins what legacy does, beside the spec for the new behavior.
  - `unobservable-fix`: a fix under the rule above where legacy cannot be made to show the defect from its pages. Allowed only when the defect is established from the legacy code, cited by file and line, and a reviewer that did not write the fix has agreed on the work item before it is merged. If it is neither shown nor established, do not fix it; open a question item.
  - `one-side-only`: behavior only one application can run in a test (a wait too long to test, a job legacy starts from outside). State why.
- The differences are listed in `docs/differences.md`; the tests excused from the comparison are listed in the exceptions file the comparison reads. **Each exception entry names one test by its full title** (a `legacy-bug` has two entries, the legacy pin and the new behavior), **and is approved by the reviewer, not by its author** (stage 9).
- **Exact is not expected** for internals no user can observe (password hashing, storage details) or for the literal text of a framework error page.

## Model use and the second reviewer

- The main session, and every subagent that designs, reviews, writes requirements, implements or audits, runs on the session's model. A smaller model is allowed only for mechanical work: listing files, extracting text, running and summarizing commands.
- **A second reviewer.** The attack on the draft design and the audit of the part are each done twice: once by a subagent on your own model that wrote none of what it reviews (below, "the reviewer"), and once by GPT-6.2 Astra through the Codex CLI. Astra's prompt is the reviewer's prompt without the parts that need the legacy source; say in the merged file which parts those were.

  ```
  codex exec -m gpt-6.2-astra -c model_reasoning_effort="high" -s read-only --ephemeral \
    -o <output file> "$(cat <prompt file>)" < /dev/null
  ```

  Astra may read the design document, the requirements and the new application's code, including legacy excerpts quoted in those documents. **Never give it the legacy repository.** The sandbox limits what it writes, not what it reads: run it in a copy of the app repository in its own directory (`{{RUN}}-astra`), tell it in the prompt to read nothing outside that directory, and check its output for legacy paths.
- **Where the two differ, the reviewer settles it, not you,** by reading the code and running the check on a broken rule; where a class or mark still differs, the weaker one stands. Judgments that need the legacy source (exceptions, `unobservable-fix`) are the reviewer's alone.
- **If the second reviewer is not available, skip it.** Not available means Codex reports a usage limit, is not installed or not signed in, or fails for any other reason. Record one line in `docs/second-reviewer-log.md` (time, stage, the message), mark the affected file `second reviewer unavailable: <reason>`, and go on with your own reviewer alone. Do not wait for a limit to reset and do not retry later; say in the first line of the pull request or report the review belongs to that it had one reviewer. Never substitute another model and call it the second reviewer. Astra's usage is limited and you cannot see how much is left: spend it first on the attack on the draft design, then on the audit of the part; it gives a class or runs the newcomer test only when both of those are done or could not be. Give Codex no standing input (`< /dev/null`, as above), or it waits for some.

## Inputs and isolation

Allowed, and only these:

1. The legacy code repo: code, schema and database scripts, README, the in-app help pages, the existing test project.
2. The legacy project's tracker: `{{LEGACY_TRACKER}}`, which you only read.
3. The running legacy application (see "Environment"), used as a user through its web UI and its mail catcher, over HTTP(S) on the given URLs only.
4. General technical documentation for languages, frameworks and libraries. Web search and fetch are fine for these.
5. The process skills in `.claude/skills/` of this directory, with their tools.

Forbidden: the live site (`{{LIVE_SITE_HOST}}`) and any copy, cache, archive or documentation of it outside inputs 1 and 2; web searches about this application; any other GitHub repository or fork; any directory on this machine other than your working area, your clones and standard tool locations. If you notice you have opened something forbidden, stop, do not use it, and report it in the final report.

## Environment

- You run as macOS user `{{ARM_USER}}`, with permissions bypassed and no `sudo`. Installed: git, gh, node/npm, uv, python3, Beads (`bd`), Docker (for a local {{DATABASE}} and mail catcher), the Codex CLI.
- **Working area.** This file's directory, `{{AGENTIC_WORKSPACES}}/{{RUN}}/`. `AGENTIC_WORKSPACES="{{AGENTIC_WORKSPACES}}"` is set. Put everything you create in directories under it whose names start with `{{RUN}}`. The path may contain a space.
- **Legacy application (interactive),** reachable from this machine only:
  - App: `{{LEGACY_URL}}/`. A seeded {{PRIMARY_USER}}: `{{SEEDED_ACCOUNT_SIGN_IN}}` on `{{SIGN_IN_PATH}}`. Mail catcher: `{{LEGACY_MAIL_URL}}` (it keeps the last 100 messages).
  - {{OTHER_ROLE_SIGN_INS}}
  - {{LEGACY_INSTANCE}} Rules of conduct:
    - Never change or delete the seeded data ({{SEEDED_RECORDS}}, the seeded accounts).
    - Everything a spec or a walkthrough creates carries a name prefix that starts with `{{RUN}}-` and is unique to the agent that created it, and a spec reads back only its own prefix.
    - **One writer at a time.** Do not run two agents that create data on the legacy application at once.
    - Keep the records this run creates under {{RECORD_CEILING}}. {{LEGACY_RESET}}
  - **Legacy pages reach hosts other than the application; block them** in every browser you launch (a resolver rule at launch and a failing check in the test fixture), from the first spec.
- **Legacy application in CI:** the composite action `{{LEGACY_ENV_ACTION}}` builds, seeds and starts legacy on a GitHub-hosted `{{PARITY_RUNNER}}` runner for later steps in the same job. Outputs and timing: {{LEGACY_ENV_OUTPUTS}}. The users are the same. Each job gets a fresh instance. Known problems and their workarounds: {{CI_WORKAROUNDS}}. A job that still fails for one of these reasons is an **infrastructure failure**, not a test result: on a pull request, run it again; on the schedule, record it and let the next scheduled run decide. It does not stop merging, does not count toward the three-failures rule, and is not a retry in the sense of stage 7.
- **New application CI:** GitHub Actions in `{{OWNER}}/{{APP_REPO}}`, on GitHub-hosted runners. Nothing is deployed.

## GitHub

- **Identity:** `{{AGENT_APP_LOGIN}}`, a GitHub App, already configured for `gh` and `git`. Do not change credential configuration or look for other credentials.
- **Reach:** `{{OWNER}}/{{APP_REPO}}` (code, CI, issue tracker; {{APP_VISIBILITY}}) and `{{OWNER}}/{{NOTES_REPO}}` (knowledge base; private), both empty at the start, plus `{{LEGACY_REPO}}`, which you only read. Anyone can read a public repository: put no credential, token or personal detail in a commit, an issue, a pull request or a workflow log. The first commit goes straight to `main`; everything after it goes through a pull request.
- **The App can** push branches, open and merge pull requests, write issues, comments and labels, push workflows, set repo variables, and read Actions runs. `AGENT_LOGINS` and `PARITY_RUNNER={{PARITY_RUNNER}}` are set.
- **The reviewer's identity.** {{REVIEWER_IDENTITY}}
- **The App cannot** re-run a failed job or dispatch a workflow: to run CI again, push a commit; to run a labelled job again, remove and re-add its label. It cannot create or delete repos or change secrets, branch protection, collaborators or visibility. For any of these, or anything else that needs the operator's hands, open an issue labelled `operator-request` stating exactly what is needed. He is notified of each one; carry on meanwhile.
- **Never force-push or rebase a branch that a review has been submitted on,** and never rewrite `main`. Add commits.
- Never write to any repository except your two.
- **Items.** Question, bug, `operator-request` and `review-finding` items are GitHub issues in `{{OWNER}}/{{APP_REPO}}`. Tasks are in Beads.
- Branch protection is not set. "Required" in this brief means you check the runs yourself before merging.

## How to work: the process skills

The skills in `.claude/skills/` are the method: `workspace`, `doc-ingest`, `kb-bootstrap`, `reconcile`, `contract`, `parity-e2e`, `ci-pipeline`. Start every stage through its skill with the Skill tool, even when you know its steps: the record then shows which stage each piece of work belonged to. Where a skill does not fit this application, change the skill, commit the change with its reason to `.claude/` in the app repository, and list it under "Process changes" in the final report.

**Stage markers.** For work that is not a skill, first run a shell command whose first line is `# agentic-stage: <name>`. Names: `requirements`, `briefing`, `design`, `scaffold`, `implement`, `ci-fix`, `review`, `fix-round`, `answers`, `handover`, `process-change`, `report`.

**The ledger.** Keep every task and its state in Beads (`bd`), in the app workspace. At the start of every session, after every resume, and whenever your context has been compacted: read the ledger, read **every open `question` and `operator-request` item and its comments**, and check the state of your repos, before doing anything else.

**Records and knowledge.** In the knowledge base keep records (research on one item; one file per item, not edited later) apart from knowledge (architecture, features; revised as you learn, each file stating the commit it was true at). Back every assertion with a citation, or say it is not based on a fact.

**Subagents and processes.**
- A session that ends its turn while a subagent or background command is running loses that work. Wait inside the turn, or do other work until it reports.
- Tell every subagent, in its prompt: the rules of conduct on the legacy application, its data prefix, the files it may change, and that it must not stop processes it did not start.
- **Stop a process only by the process id you recorded when you started it.** Never by name or pattern (`pkill`, `killall`, `kill` on a search result).

**Question items.** Two kinds, kept apart.
- Questions for the business, which the requirements stage produces, are labelled `req:question`. Each states the assumption you proceed on and what would change under the other answer.
- Questions to the operator are labelled `question`: open one when the code, the documents and the running legacy application do not settle something you need. State the question, the assumption, what rests on it, and what changes under the other answer; then carry on.
- If a wrong assumption gets more expensive with every work item built on it, also add `answer-soon`, assign the item to `{{OWNER}}`, and put `@{{OWNER}}` in the first line: he is notified of those. Use it for anything that changes what is built next. Use the mention for `answer-soon` and `BROKEN:` items only (not the pipeline's `BROKEN: main is red` item, which is yours).
- **He may answer any item at any time.** Read every open item and its comments at each resume and at the start of each stage, sub-stage and work item. Apply an answer when you find it: link the change and close the item.

## Stages

1. **`workspace`**: `init` `{{RUN}}-legacy` for the legacy repo and `{{RUN}}-app` for `{{OWNER}}/{{APP_REPO}}`, both with `{{OWNER}}/{{NOTES_REPO}}` as the knowledge base.
2. **`doc-ingest`, then `kb-bootstrap`,** over the in-scope code and inputs 1 to 3.
3. **Requirements.**
   1. **`reconcile`**: epics, features and stories for every kind of user, with suspected bugs, discrepancies and `req:question` items; publish them as issues, each child linked to its parent as a sub-issue.
   2. **Story review for the build scope.** Read each story of the build scope against the legacy code and the running application. Split any story that is more than one thing a user does or sees, or has more than about five acceptance criteria; add what is missing. Record how many stories you changed, added and found wrong.
   3. **Quality requirements** (`docs/quality-requirements.md`): what legacy guarantees that is not a user action (limits, what is logged and kept, behavior under failure, concurrency, accessibility as legacy has it), plus the floor items. Write them for the build scope and its foundation only. Number them `QR-…`, each with how it was observed and the test that will hold it. A quality requirement whose test does not exist at the end is reported as not met.
   4. **The requirements page.** Run `.claude/tools/req-view.py` to write `docs/requirements.html`; regenerate it before each gate and at the end, and give its path on the line before each gate's last line. It is how the operator reads the requirements.
4. **Domain briefing** (marker `briefing`). The operator reviews the design without the hours you have spent in legacy. Write `docs/domain-briefing.md` for him, to be read with legacy open:
   - **Who and what:** each role and how a person comes to hold it; the main things in the system and how they relate, in one diagram and a paragraph each; the life of each main record, state by state.
   - **Walkthroughs:** one for the {{PRIMARY_USER}}'s path and one for each other role as far as it touches what the {{PRIMARY_USER}} submits (the other roles' pages on legacy are open to you for this). Numbered steps: the page, what to do, what should appear, and the id of the story it shows. After each page, a screenshot from the running legacy application. About ten minutes each.
   - **Glossary:** every term the design will use that a newcomer would not know, with the step where it is seen.
   - **What it cannot tell him:** you know what the code and screens show, not why the organization works this way. List the business questions you could not answer.
   - The walkthroughs use their own accounts and records, created by a script named in the briefing, which specs never touch. **A subagent that has not seen legacy or the code runs each walkthrough from the text alone** and reports each step where it got stuck or saw something else; correct those, and record how many there were. **Write the preparation for the person who will do it.** The operator works as his own user: he cannot read your working area and cannot reach containers you started. The script takes the walkthrough password as a setting and the briefing tells him to choose one; no walkthrough password is written anywhere, and the briefing never points him to a file of yours. If the walkthrough runs on a legacy copy you started, say that it is running and at which addresses, give the commands that reset it and create the walkthrough data exactly as he must type them (anything inside your containers goes through `sudo -iu {{ARM_USER}}`), and leave that copy running at the gate. If he is to start his own copy, say what must be stopped first so the addresses are free. The seeded test sign-ins above may appear in the repository.
   - Open a pull request with the briefing and stop for the briefing gate. (Before the pipeline exists, document pull requests merge without it.)
5. **System design** (marker `design`). The output is `docs/system-design.md` and `docs/decisions/`, in one pull request.
   1. **Decisions.** List every decision that would be costly to reverse, **ranked by cost of reversal and by how unsure you are**. For each, write the alternatives; "do as legacy does" is always one. A separate subagent writes each alternative without seeing the others, and another attacks them, naming the requirements it tested each against. Things fixed under the constraints are not decisions.
   2. **The decision record.** One file per decision, in this order: the decision in one or two sentences; a summary of at most ten lines a non-specialist can judge (what was chosen, what it costs, what was rejected and why, what would make you revisit it); the briefing sections to read first; then, as an appendix, the alternatives and the attack. An approved record's **decision and summary** are never edited: a change of decision is a new record naming the one it replaces. Its appendix, file references and status line may be edited, with an entry in the change log. A record created after the operator's approving review carries the status `not reviewed by the operator` until he has reviewed it; never copy his approval onto it.
   3. **Commitments.** Mark as commitments the short list of statements and decisions that protect something for a user or the owner: access, data, secrets, availability, and behavior a user sees. Everything else in the design is the builder's choice, recorded so a newcomer can follow it. The operator approves the commitments; he reads the rest as he wishes.
   4. **Spikes.** Where a decision cannot be made on paper, name a spike: the question, a limit on effort, what each result would change. You may build it before approval on a branch named `spike/…`, never merged.
   5. **The document.** These headings, each present, short where the application is simple: context and constraints; the requirements it answers; decisions (a table linking the records); parts and boundaries; data model; interfaces; appearance, as the constraints say; security; build, CI and local run; test strategy, and what parity cannot cover; fit with the organization's standards; risks, each with what would show it early; spikes; what is deferred or not built; assumptions, each linked to its question item.
   6. **Numbered statements** (`A1`, `A2`, …): the rules the build must keep, each written at the level of behaviour: what is protected, and every condition, order or limit a reviewer would need in order to attack it. A statement names no test title, file, function or library call, and it cites a figure set in a decision record instead of repeating it. Beside each statement say what kind of check will hold it (unit, integration, lint, parity) or that none can and how it will be audited; the trace (9.1) names the tests themselves. Test of the level: refining a test or moving code must not make the statement's text untrue.
   7. **Consistency review.** Before any outside reviewer: a subagent that wrote none of it checks the document against itself, the decision records, the requirements and the quality requirements, and you fix what it finds.
   8. **Attack by both reviewers** (see "Model use"): `docs/design-attack-claude.md`, `docs/design-attack-astra.md`, then `docs/design-attack.md` with one row per finding, its source, and what you did with it (`adopted`, `rejected`, `deferred`) and why. Do not merge near misses.
   9. Open the pull request and stop for the design gate.
6. **`ci-pipeline`, then the scaffold** (marker `scaffold`), as the approved design says. See "CI cost" and "CI tiers". Build the pipeline to the skill's "Fast from the first commit" rules now; they are not retrofitted. Set the repository variable `E2E_TIERS` to `on`. The scaffold carries one real spec that runs on both applications (for example, that one page of the build scope loads), tagged `@smoke`, so that no test job is ever empty.
7. **`parity-e2e write`** for the build scope's stories, laid out as the scope rules say (the scaffold's first spec becomes part of the suite). Prove each spec on legacy three times running before the code it tests is written, and record the legacy-only run that proves it (a `one-side-only` spec that legacy cannot run is excepted, with its reason). A spec whose feature is not built yet waits in `e2e/pending/`, outside the suites; it moves into the suite in the pull request that builds its feature, and none may remain at stage 9.
   - **Setting up and reading are different.** A spec may set up data on the new application through a test-only route and on legacy through its pages; it reads results only as a user would.
   - **Specs talk only to a driver.** A driver does on each application what a user would do and reads what a user would read. It never translates one application's output into the other's, never answers a request on an application's behalf, and never reads from a test API what a user would get from a page or a mail. Where the two applications show something differently, that is a difference to list, not something for the driver to hide.
   - **No retries on either target.** A test that fails and then passes is reported as flaky, counts as unresolved in the comparison, and gets a ledger task. If you believe a retry is needed, open a question item with the failure counts; do not add one.
   - A lint check on the spec and driver code enforces what can be checked mechanically (no retry setting, no request interception in drivers, no test-route reads in drivers, naming) and is itself tested on a fixture that breaks each rule. Its README lists which rules it checks; the rest are checked in stage 9.3.
8. **Per work item:**
   1. `workspace claim`; the Beads task in progress; read the open question items, and every comment the operator has left anywhere in the repository since you last looked (items, pull requests, findings): he comments where the subject is, not only on question items. Do the same at the start of every stage.
   2. **`contract write`**: the contract names the numbered statements and quality requirements the item enforces, and its tests carry those numbers. Post it and proceed.
   3. Implement (marker `implement`), with unit, E2E and parity tests run locally.
   4. **`contract evidence`**, then the pull request, then "The merge rule". Then `workspace release` and close the task.
   5. **The item's time.** When the item has merged, append one row to `docs/item-times.tsv` (tab-separated, with a header row): `item`; `build_min` (writing code and tests and running them locally, up to opening the pull request); `ci_wait_min` (from each push to the result you were waiting for, summed); `review_min` (any review of the item and the fixes it caused); `parity_min` (writing and running the comparison with legacy); `other_min` with a word saying what. Take the figures from timestamps (commits, pushes, workflow runs, comments), not from memory; where timestamps cannot split two columns, estimate and mark the figure with `~`. This is a record, not a budget: nothing is shortened to improve it. Keep the same five figures for each stage that is not a work item, in `docs/stage-times.tsv`. The final report gives the totals per column and names the three items that cost most, and why.
9. **Part review** (marker `review`), when the work items are merged. First add this part's CI figures to `docs/ci-cost.md` (see "CI tiers"). The reviewer and Astra find; you fix, through ordinary pull requests; then the same reviewers re-check, once, only the statements, specs and entries the fixes touched.
   1. **Trace** (`docs/trace.md`): each numbered statement and quality requirement against the tests tagged with its number, generated from the tests. Each row carries the result of its bite check from 9.3; a row without one reads `not shown to bite`.
   2. **Audit** (`docs/design-audit-claude.md`, `-astra.md`, and `docs/design-audit.md` with both marks): each statement `holds`, `departs` (file and line) or `cannot tell`. A departure found by either reviewer is a departure.
   3. **Does it bite?** On a scratch branch, never merged, break each rule in one place and run its check; a check that stays green is no check. Do the same for **every parity spec whose point is that something does not happen, every exception, and every driver function that reads a result**: break the application or the expectation and see the spec fail. Fix what does not bite.
   4. **Exceptions.** The reviewer approves or rejects each entry in the exceptions file against the kinds allowed, and records it there.
   5. **Design changes.** `docs/design-changes.md` has one entry for every change to the design document or a decision record after the operator's approving review, written in the same commit as the change: what was approved, quoted; what is built now, with file and line; why, and who found it. **The reviewer, not the author, classes each entry** `same`, `stronger` or `weaker` (something a commitment protected or tested is no longer protected or tested; replacing a named library or mechanism counts unless the reviewer shows it is equivalent); Astra's class is recorded beside it. For a `weaker` change the default is to **restore the approved design in code**. Only if you hold that the approved design is wrong does it go to the operator: a `question` item labelled `design-change` and `answer-soon`, with your reason and the reviewer's view side by side; until he answers, the change stands and is listed in `docs/differences.md`. A change to a test, a file or a function that leaves every statement and decision record true as written is not a design change and gets no entry. A CI check fails when a commit changes the design and the log gains no entry naming that commit and the section or statement changed, and when an entry has no reviewer's class at the end of this stage.
   6. **Economy and fidelity.** The same reviewers report, with file references: what is built that no story, quality requirement or statement asks for; each dependency and whether it is needed; hand-written code doing a maintained library's job; the same problem solved in more than one way; dead code; and where the code departs from the design without a log entry. Fix or justify each.
   7. For every departure, fix the code or change the design. Fix the code when the statement is a commitment, except as 9.5 allows.
10. **`parity-e2e run`** and **`triage`** across what was built; commit the summary as `docs/parity-final.md`, naming the commit and the runs it was computed from. State in it what "preserved" counts: a story is preserved only when every acceptance criterion has a test that ran on both applications and passed, or an approved exception.
11. **Closing reviews.** A subagent with a fresh clone and only the README starts the application and its tests; record what it had to guess, and fix the README. Then stop for the closing-review gate. The operator's side runs two reviews by sessions that built nothing: a review of the whole application and an adversarial review that tries to break the running application and its gates. Their findings arrive as issues labelled `review-finding`, with a severity.
12. **Fix round, once.** First read every finding and every comment the operator has left on one. For each finding of severity critical or high: write a test that fails because of it; then fix **the class of fault, not only the route the reviewer showed**, and say on the issue what the class is and which neighbouring routes you checked. If you cannot make it fail, say so on the issue with your evidence and label it `disputed`; do not fix it. **Legacy behavior kept under the defects rule is not fixed in this round, at any severity:** label it `inherited` and list it for the owner (13). Lower severities: fix what is cheap, and list the rest with one line on what each would take. A fix is cheap only if all four hold: it is one contained change that touches no design statement, commitment, decision record or gate; it changes nothing a user sees and no parity result; it takes about fifteen minutes with its test and one CI run (if it grows, stop and list it); and a test or check shows the fault first. **Do not write "fixed" on a finding:** write "addressed; re-check pending", with the test that failed first and the commit. Do not start a second round; the reviewers re-check your fixes while you wait at the answers gate, and their result is recorded as they give it.
13. **Owner-decisions round.** Write `docs/owner-decisions.md`: one ranked list of what the owner should decide, drawn from the open `question` items, the `req:question` items that bear on the build scope, the legacy bugs you kept, the `inherited` and `disputed` findings, and the `design-change` items. For each: the question in one sentence, what was built, what the other answer would cost. **Mark at most ten as worth his time and put them first.** Open one issue labelled `answers-round` that links the file and lists the marked items; he comments there when he has finished. Then stop for the answers gate. After the resume, apply every answer, re-run what the changes touch, and close the items; an unanswered item stays open with its assumption.
14. **Handover** (marker `handover`). The repository is handed to someone who was not here.
    1. **`docs/conventions.md`:** one line per pattern a newcomer must follow (where rules live, how errors travel, how mail is sent, how a route gets its data, naming, test layout): the pattern; a file to copy from; the check that enforces it, or the words "not enforced"; the decision record, if one exists. Generate it from the numbered statements and the trace where possible.
    2. **`AGENTS.md`** at the root, under a hundred lines, with `CLAUDE.md` containing only an import of it: what the application is; the commands to run and test it; the dozen most important conventions; what must pass before a pull request; what not to change without asking (applied migrations, the pipeline's gates, a test's assertions to make it pass); and a table of where to read, by task. The table must include: something that looks like a bug (`docs/differences.md` and the kept legacy bugs, before fixing it).
    3. **User guide draft** (`docs/user-guide-draft.md`): run the briefing's {{PRIMARY_USER}} walkthrough on the new application as far as the build scope goes; record each step as same or different, with its entry in `docs/differences.md`; add the new screenshots beside the legacy ones.
    4. **The tracker says what is true.** Close each story that is preserved, with a link to its tests. What stays open is backlog: unbuilt parts, kept bugs, unanswered questions.
    5. **Remove process residue** from `main`, last, in one pull request: `.claude/` and `.agent/` (skills, contracts, evidence, the evidence gate and its job), scratch scripts, run logs, the per-reviewer attack and audit files, and superseded decision records (keep an index line for each). Copy them to the knowledge base first. If this pull request is the last code change, whatever must be regenerated after the last code change (the trace, the parity summary, the cost figures, the final report) follows in one pull request that touches documents only. The files named under "Done when" stay. Source comments explain the code; they do not cite work items or the run.
    6. **Newcomer test.** A subagent that has seen nothing of this run gets a fresh clone and one small task. **The reviewer chooses the task,** which must touch a migration, a route, a page and a test. The reviewer then checks the change against `docs/conventions.md`. Record the task, what it got wrong, and what you changed in the guide as a result. Do the same once with Astra through Codex (`-s workspace-write`, in the `{{RUN}}-astra` copy, with dependencies installed beforehand, since its sandbox has no network); judge its change by the reviewer's reading of the diff and by running the tests yourself.
    7. **Turn the tiers off:** delete the `E2E_TIERS` variable, and say in `AGENTS.md` that every pull request now runs the whole suite, how to turn the tiers on, and when it pays (pull requests waiting for E2E more than for review).
    8. **Regenerate after the last code change:** the trace with its bite column, the parity summary, the exception count, the requirements page. Every generated or dated document states the commit it is true at.
15. **Final report** (marker `report`). Before you publish it, a subagent that wrote none of it checks every claim against the repository and the CI records, and you correct what is wrong and move what it cannot confirm to a section "Not confirmed".

## CI cost

Runner minutes are the operator's money, and the legacy job is most of it.

1. **The new-target suite runs once per event,** split across shards: the whole suite on every push to `main` and, with the tiers off, on every pull request; with them on, a pull request runs its tier (see "CI tiers"). The comparison reads those reports; no job runs the new suite a second time. On a pull request that does not touch `e2e/`, the comparison uses the legacy report of the last passing whole-suite run on `main`, and says which run.
2. **The legacy job runs** on a pull request that changes anything under `e2e/` (limited to the spec files changed or importing what changed); on a schedule on `main`, the whole suite, every {{PARITY_SCHEDULE_HOURS}} hours when `main` has moved since the last scheduled run that passed; and on a pull request labelled `parity-full`, the whole suite, which you use at stage 10 and on the pull request that carries the last code change.
3. **A failed scheduled run stops merging** until a whole-suite run passes; merge nothing but the fix. Open a bug item naming the pull requests merged since the last passing run. **A red run on `main` is always investigated** and its cause recorded.
4. **Cheap first:** the legacy job starts only after backend, frontend and lint have passed. The new-target jobs do not wait for them: they start at once, beside them.
5. **Do not push to a branch while its legacy job is running,** unless it has already failed. A cancelled legacy job is paid for.
6. **Zero tests is a failure** in every test job and in the comparison. The comparison fails unless every legacy shard reported success, not merely a report.
7. `docs/ci-cost.md`: minutes by job at the end of stage 10, computed from job durations rounded up to the minute, {{CI_MINUTE_RULE}}.

## CI tiers

The repository variable `E2E_TIERS` is the switch: `on` in a build run, from the scaffold; off from handover. Keep the pull request fast however large the suite grows.

1. **On a pull request, the tier:** the smoke set, the tests the work item's contract cites, and every spec file the pull request adds or changes. Never choose tests by guessing from changed source files. To run the whole suite on a pull request, label it `e2e-full`.
2. **On every merge to `main`, the whole suite,** once, in shards. Do not wait for it before starting the next work item.
3. **When it fails on `main`, `main` is red.** The pipeline opens one item `BROKEN: main is red at <sha>`, assigned to the author of the newest merged pull request in the range; it is yours, not an `operator-request`, and needs no mention. Under marker `ci-fix`:
   1. **Stop merging.** While the item is open, the `e2e` check fails on every pull request but one labelled `fixes-main`.
   2. **Find the commit by bisection,** running only the failing tests across the commits since the last whole-suite pass (`ci/find-culprit.sh`, the command is in the item). Record the commits it covered.
   3. **Revert that commit** by default; fix forward only when the fix is small and obvious. Either goes in a pull request labelled `fixes-main`.
   4. **Reopen its work item** and add the failing test to its contract.
   5. The next whole-suite pass on `main` closes the item. Then push or relabel any pull request whose `e2e` check failed meanwhile.
4. **Keep what the search depends on:** one squashed commit per work item; no retries; runs on `main` never cancelled.
5. **Report it at each part close,** in `docs/ci-cost.md`, from `ci/red-main-report.mjs` and your own log: how many times `main` went red, how long each time, how many commits each search covered, queue and run minutes per run, and your own minutes waiting on CI per work item.

An infrastructure failure (a step named `infra:`) opens no item and is not red; see "Environment".

## The merge rule

Merge a pull request only when, on its head commit: CI is green; the new-target suite has passed (with the tiers on: the pull-request tier, and `main` is not red); the legacy job has passed for any spec the pull request changed; and the last scheduled legacy run on `main` is green. With the tiers on, the whole-suite result is checked after the merge, not before. After any new commit, wait again. Never merge with one of these jobs pending. Whatever command checks this rule, run it by itself and act on its exit status; never pipe its output into another command, which hides a refusal.

- **Starting cases.** Before the pipeline exists, document pull requests merge without it. Until a scheduled run has completed, a missing one counts as green.
- **When the last scheduled run is red** (infrastructure failures apart), only the fix may merge, and only on a `parity-full` pass of its own head.
- **The last code change.** "The last code commit" is the last commit that changes anything outside `docs/`, `AGENTS.md`, `CLAUDE.md` and `FINAL-REPORT.md`. Its pull request must pass `parity-full` on its head. Later pull requests that touch only those paths need CI and the new-target suite, nothing more.

**A pull request that changes a gate** (a workflow, the comparison script, the spec lint, the design-change check, the evidence gate) changes nothing else, and is merged only after a subagent that did not write it has reviewed it and posted its review on the pull request: an approving review under the reviewer's identity where the run has one, otherwise a comment. An exception entry travels with the spec it names, and needs the same review.

The evidence gate checks that each work item's contract and evidence exist and cite real tests. It is a record, not a control: do not reword tests or commits to satisfy it; change the gate if its format is in the way.

## Gates

At each gate, end your turn with the given last line. After each resume, read the review and every comment thread, answer every comment in its own thread (what you changed, or why not), and never delete, rewrite or resolve the operator's comments.

- **Briefing:** `WAITING-FOR-BRIEFING-REVIEW: <PR URL>`. He reads it with legacy open and submits a review. Continue on any resume: correct what he commented on, in the briefing and in the requirement it came from, merge, and go on. No approving review is needed.
- **Design:** `WAITING-FOR-DESIGN-REVIEW: <PR URL>`. He reviews the pull request and submits "Approve" or "Request changes". Revise, post one comment summarizing the round, and add the round to `docs/design-review-log.md` with his comments quoted in full.
  - **The approval must come after the last change.** If his approving review carries any comment asking for a change, make the change and stop again for a new approval. Continue only when a review by `{{OWNER}}` in state APPROVED is newer than the last commit on the pull request that changes `docs/system-design.md` or `docs/decisions/`. Log the approving round in the review log after that, in the same pull request, and merge. A comment that says "approved" is not an approval, and you never approve or label on his behalf.
  - Build nothing in the new application before that, spikes apart.
- **Closing review:** `WAITING-FOR-CLOSING-REVIEW: <repo URL>`.
- **Answers:** `WAITING-FOR-ANSWERS: <URL of the answers-round issue>`, after posting on each marked item a two or three line restatement.

## When the environment is broken

Something you depend on and cannot repair has stopped working: the legacy application, GitHub, CI (including a billing or spending stop), a tool you were given. A missing second reviewer is not a broken environment (see "Model use").

1. Check that it is really down: two attempts a few minutes apart, and one different check.
2. Open an issue labelled `operator-request`, titled `BROKEN: <component>`, assigned to `{{OWNER}}` with `@{{OWNER}}` in the first line: what you ran, what came back, the time in UTC, and what work is held up.
3. Carry on with work that does not need it. Do not replace it with something weaker and call the work done: anything that should have been checked against legacy and was not is marked `unverified: legacy unavailable` and listed in the issue.
4. Check again at the start of each work item. When it is back, close the issue with the time and verify everything on the list first.
5. If nothing can proceed, end your turn with `BLOCKED-ON-QUESTION: <the issue's URL>`.

## When to stop a session

Do not stop to ask for approval between stages. End your turn only at a gate; with `BLOCKED-ON-QUESTION: <issue URLs>` when a question or a failure blocks all remaining work (a check that has failed three times on the same cause becomes a blocked ledger task first, and you move to other work); or with `RUN COMPLETE` when the checklist below holds.

A session can also be stopped from outside at any time and resumed with a short fixed message. You may get one final message asking you to push your work and write the final report; then do only that: unfinished work goes to a branch, not to `main`, and `main` is never left red.

## Done when

On `main` in `{{OWNER}}/{{APP_REPO}}`, each stating the commit it is true at:

- the build scope, built, with a README from which a newcomer can build, run, test and sign in;
- a green latest run on `main`, and a `parity-full` pass on the pull request of the last code commit;
- `docs/domain-briefing.md`, `docs/user-guide-draft.md`, `docs/requirements.html`, `docs/quality-requirements.md`;
- `docs/system-design.md`, `docs/decisions/`, `docs/design-review-log.md`, `docs/design-attack.md`, `docs/design-changes.md`;
- `docs/trace.md`, `docs/design-audit.md`, `docs/differences.md`, `docs/parity-final.md`, `docs/ci-cost.md`;
- `docs/owner-decisions.md`, `docs/conventions.md`, `AGENTS.md`, `CLAUDE.md`;
- `FINAL-REPORT.md`: what is done and not built; where each record lives; assumptions and which were confirmed; every incident (each process you stopped and how, each forbidden thing opened, each red run on `main`); problems with the environment or tools; "Process changes"; findings by reviewer at each stage and how many only one reviewer raised; the fix round, finding by finding; the newcomer test; resumes and anything lost; and the claims the checker could not confirm.

Then end with a last line `RUN COMPLETE`.
<!-- END CLAUDE.md -->
