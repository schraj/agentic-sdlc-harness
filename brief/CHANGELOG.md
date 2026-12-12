# Changelog of the brief

Each version of the brief was written after a run, from what that run showed. "Evidence" names the
kind of observation that drove a change: a post-run check, a post-run review, an audit of the brief
against what the agent did, the agent's own feedback, or the operator's experience at a gate.
Versions 1 to 3 are not published; `brief.md` is version 5.

## After the second run of version 5 (11 December 2026), not yet used in a run

| Change | Evidence |
|---|---|
| A stage that is a work item gets an item row in the time records and no stage row | The builder's feedback: nothing said which file such a stage goes in |
| A merge commit carries the attribution line the other commits carry; a hook in the clone covers local merges only, so a merge on GitHub carries it in its message | The builder's feedback: its merges made on GitHub lacked the line |
| `gh` is the App's wrapper, first on `PATH`, also for a command run under `uv`; setup checks both | The builder's feedback: a command run under `uv` found the plain `gh`, which has no login |
| Before the design gate the builder runs `trace.py --check-form`, which fails on a numbered statement in another form | The design numbered its statements with another prefix and the trace left them out without a word. The builder asked for the tools to accept that prefix; the operator's decision was to check the form at the design gate instead |
| The project profile says that a legacy environment run in Docker publishes its ports on 127.0.0.1 only | The legacy mail catcher was published on every interface of the machine |
| The classes, reworded. A criterion that no rule settles is still `leave`: legacy's behavior kept, and now a line in the polishing backlog where a person would expect better. A practice may override what legacy showed and may override a rule itself (what a person can do, what is stored, sent, charged or permitted, a figure the organization set); a row that changes a rule is `convention` and goes in the owner's table, saying what people will no longer be able to do. A source for the practice is asked for and not demanded: a practice that can be named but not placed is followed, marked `no written source`, and its rows come first in the owner's table. A framework default legacy set nowhere is an accident, not the organization's figure. What a list includes (not its order) and what a setting changes are named as `required`. The doubt rule has three parts. The briefing gains a list of what users will see differently, one row per `convention` row a user could notice, which the owner may strike to keep legacy's behavior; the blind sample is drawn from rows in neither table | The operator's decision on a drafted wording: he would rather err toward best practice than rebuild bad practice to follow what the builder takes for requirements, and the briefing is where the mistakes that causes are caught. A review of that draft found that its test for `required` ("can someone observe it") left `leave` unreachable; his answers then put the order of a list and the like back in `leave`, kept as legacy has it and fixed afterwards. Before, the `convention` rows a user could notice were only a record (`docs/not-carried-over.md`), not part of the briefing |
| Every test job fails on a skipped or inverted test, a report with no test, or a missing report; the comparison fails when it compares no test; a test switched off in the source (`skip`, `only`, `todo`, `fixme`, `fail`, `fails`, `failing`, `skipIf`, `runIf`, `todoIf`, `if` on a test receiver; `Skip =` in a C# test attribute, `[Ignore]`, `[Explicit]`) fails the plan job; the check reads tokens, so comments and strings that name them pass | The last run's builder found the holes and closed them in its own application only: a skipped test and an empty report passed their jobs, and a comparison of zero tests passed |
| A run on `main` is red when any of its jobs fails outside an `infra:` step, not only the whole suite: the red-main item opens for a failed unit job, plan or legacy job too, and names the failed jobs | Only the whole suite counted: a run on `main` whose unit job, plan or legacy job failed opened nothing, and merging went on over it |
| At the scaffold, every step of `ci.yml` is shown to fail once, each break and its red run recorded in `docs/ci-step-proofs.md`; `ci_setup.py check --step-proofs` fails while a step has none | The operator ranked it first: a step never seen to fail may check nothing, as the holes above (a skipped test, an empty report, a comparison of no test) did |
| The merge gate starts less often: not for a cancelled pipeline run, a label (it starts `ci.yml`, whose end starts the gate) or a plain review comment. A pipeline run of a push to `main` still starts it: the red-main item is opened and closed with the workflow's own token, whose events start no workflow, so that run is how `main` going red or green reaches the gate. Of the reviewer's reviews on the head, the latest that is not a comment decides, so a later request for changes withdraws an approval | Each gate run bills a minute, and the last run started it about 240 times; the cut is estimated at about a quarter of them. Reading the rule for this batch found that an approval followed by a request for changes on the same commit still let the pull request merge |
| One job `checks` replaces `e2e-plan` and `design-changes` (the plan, the switch check, the design-change log). A pull request that changes only documents runs it alone, and the merge rule asks it for `checks` alone; any other pull request needs `backend`, `frontend`, `checks`, `e2e`, `evidence-gate`. A file renamed into `docs/` counts by its old path too, so it is code | Each job bills at least a minute and pays its own set-up; document pull requests ran every code job. Reading the rule found that a code file renamed into `docs/` counted as a document, which with the skip would have merged unchecked |
| The kit ships the option `LEGACY_EVERY_PR` (the whole legacy suite on every pull request and push to `main`, as well as on the schedule) in the plan script and both workflow templates; the merge rule already read it. `ci_setup.py check` fails when the pipeline and the merge gate disagree on it. A pull request that runs the whole legacy suite runs the whole new suite too, for the comparison | The last run's rules asked for legacy on every event, and the kit had no such option, so its builder wrote gate code for it mid-run |
| Each work item has its own contract and evidence files (`.agent/contracts/<item>.yaml`, `.agent/evidence/<item>.yaml`), and every pull request that changes more than documents carries one. The gate reads the contracts the branch adds, or changes together with their evidence, and fails when there is none | The builder's feedback: every pull request replaced the same two files, so each merge put every other open pull request in conflict, and each conflict cost a merge, a pipeline run and a new approval. A review of this change: a comment added to an old contract passed for new work |
| The evidence gate reads test titles from the test reports, not from the source, and a family of cases with one skipped is not evidence | The gate had to be changed twice in a run to find parametrised titles; a skipped case passed as evidence beside a passing one |
| Only a pull request into the default branch can pass the merge gate, and a head shared by several pull requests gets the worst of their verdicts. A pull request that changes more files than GitHub lists counts as code | A review of the document rule by a reviewer that built nothing: a documents-only pull request into a side branch earned a pass for a commit that carried code |
| After the reviewer's third request for changes on one pull request the builder stops work on that item and opens a question | The operator asked whether re-reviews are capped; none was, and each round costs a review and a pipeline run |
| The blind sample is drawn only from rows that state what legacy does today: the rows of a defect and the floor items are left out, the briefing says so once above the sample, and a caption names no defect, fix, practice or class | The operator at the briefing gate: three captions named a defect, so those rows were not blind, and the sample did not say whether a row was legacy's behavior, a requirement of the brief or a defect's fix, so he could not mark it until told |
| The reviewer checks that no code or test was moved under a documents path | The same review: once code sits under such a path, later changes to it need no review |
| Corrections after a second review. The switch check reads the inverted family (`fails`, `failing`, `fixme`, `skipIf`, `runIf`, `todoIf`, `xit` and the like, an option `fails`) from the raw text, on any receiver, so a comment or a fixture string naming it is refused; only `skip`, `only`, `todo`, `fail` and `if` are read from tokens. A changed contract counts as a work item only when it gains or changes a criterion and its evidence gains an entry for that criterion. `main` is red by the plan, the unit jobs, the whole suite's shards, the legacy job and the comparison, not by `deploy` | An independent re-check of the first fixes: one mis-read literal hid every later switch in a file, and a comment added to a contract and its evidence counted as new work |
| Corrections after a third review of the switch check. Layer A (the inverted family) reads every JavaScript and TypeScript source file, not only test files, and refuses a member only when it is used (called, chained, or taken as a value from a test receiver), so ordinary code such as `{ passes: 3, fails: 1 }` or `summary.failing` passes; the option form moved to the token layer. Test files include `*_test.*`, `test-*.*`, `*.cy.*`, `*.setup.*`, `spec/` and `cypress/`; output folders are left out only at a package's root; no test file at all fails. Casts, `!`, typed aliases, namespaces in variables, renamed fixtures and a receiver taken as a value are followed; C# is read in test projects only, with data-row arguments and skip calls. A reviewed allow-list `ci/switch-allowed.txt` takes a false refusal; an entry that matches nothing fails | A third adversarial review: inverted tests in a helper outside the test folders passed, ordinary TypeScript (`it!.only`, `(it as any).skip`) lost the receiver, and ordinary code (a tally object, a validation library, an `[Ignore]` on a CSV model) was refused |

## After the first run of version 5 (9 December 2026), not yet used in a run

| Change | Evidence |
|---|---|
| Every pull request that changes more than documents needs the reviewer's approving review on its head commit; the merge rule checks it. Before, only a change to a gate, the exceptions file or the pending allow-list did. The brief says what that review is: the change read against the contract, the statements and the commitments, and the code broken to see a test fail; it does not re-run what CI ran; it states its minutes. CI runs Playwright with `--forbid-only` | Both closing reviewers of the run found that a pull request could change the test configuration, or delete a test with the code it covered, and merge unreviewed. A rule narrowed to changes that could weaken the checks was written and withdrawn the same day: applied to that run's pull requests it still asked for the review on 21 of 27, and what the run's reviews had found (a commitment broken in application code, a line that failed open with every test passing, tests pinning the wrong class) was not what that rule is triggered by. The run's builder had asked for the review on 22 of the 27 unasked, and 13 first reviews asked for changes. Those reviews also re-ran every suite CI had run, which the brief now rules out |
| A whole-suite run with no tests fails | A closing reviewer: every shard passed with zero tests, so an emptied project would have been green |
| The gates read the reviewer's logins from the repository secret only; the fallback to a variable is gone | A closing reviewer: with the secret unset, the builder could set the variable to its own login |
| The sample of classes at the briefing gate is blind: the criterion only, no class, no reason, and each row readable on its own. The builder reports only the rows where the owner's mark differs | The operator marked a first sample that showed the builder's class and reason beside each row, and agreed on all twenty after corrections; on a second, blind sample his first marks differed on six. Four of the six came from rows that could not be read without the rest of the story |
| The second classifier runs on a model the operator names, and does not see the first classes. A disagreement between the classifiers about data, permissions, what is stored or sent, or structure goes to the owner's table whichever class won | The second classifier ran on the builder's own model and agreed with it on 257 of 284 rows. Run again on a stronger model it differed on 55, the builder's doubt rule kept its own class on 52, and the operator sided with the stronger model on the largest group. On the blind sample the stronger model matched his first marks on 16 of 20, the builder's final class on 14 |
| Every change to the wording of a commitment after the owner's approval is listed for him at the owner-decisions round, whatever class the reviewer gave it | A closing reviewer: a commitment gained an exemption after approval; the reviewer classed it `same`, so by the rule it never reached the owner |
| Not changed: with the tiers on, a pull request still runs its tier before the merge and the whole suite after it | A closing reviewer found that a source-only pull request ran seven smoke tests before merging. The operator's decision: that is what a tier is, and a small application must exercise the same pipeline a large one needs |
| A merge that only brings a branch up to date needs no design-change entry: the check accepts a merge whose design files are exactly git's own three-way merge, with nothing written or dropped by hand. A heading names in backticks only the commits the entry logs | The builder logged two merges of `main` that changed no design text, each costing a reviewer round and a CI run; one entry then failed because its heading mentioned another commit |
| `main` is protected as soon as the merge gate's workflow is on it: the operator's script watches for it beside each session | The builder's request for the protection waited for hours, until the operator ran the command by hand |
| Exception approvals are compared as parsed entries against the pull request's base, not as lines of the diff. A corrected entry is approved on the pull request that corrects it | An entry with an escaped quote never matched, and a correction to an approved entry could not be approved at all |
| Label events reach the merge gate through the trigger workflow, not `pull_request_target` | Every `pull_request_target` run of the gate failed at startup: GitHub refuses that event on public repositories by default |
| Stage 12 says the re-check is the operator's to start and may follow the close. The time records gain `operator_wait_min`. Stage 14 says when a story or a bug item closes, and that the operator may squash the hand-merged pull request | The builder's feedback: no re-check arrived and nothing said whether to wait; about 95 minutes of waiting on the operator went under "other"; it decided the closing rule itself |

## The merge rule is judged on GitHub (8 December 2026), used in run 6

| Change | Evidence |
|---|---|
| What decides a merge is the commit status `merge-gate`, set on GitHub by the shipped workflow from the default branch's copy of the rule; `main` requires it. The command the builder runs by hand reports the same rule and decides nothing. "Branch protection is not set" is gone | In the last run the builder wrote the merge check itself and ran it itself before each merge. A review of the port shipped afterwards found its lists of required checks and gate paths, and the reviewer's logins, settable by whoever runs it: the party it is meant to hold |
| The reviewer's logins are read from a repository secret before the variable | The builder's App can set repository variables; it cannot change secrets |

## Legacy is evidence, not the specification: version 5 (7 December 2026), used in run 6

| Change | Evidence |
|---|---|
| The goal is the same people doing the same work with the same results, not "what legacy does". "Keep every other behavior a user can observe as legacy has it, including behavior that looks wrong" is gone | A whole run built to the earlier rule: the architecture was bent to legacy's mechanics (whole-page forms and links in a client-side framework, a settings table kept so a database edit shows without a restart), and the operator judged that the wrong result although every scored behavior was found |
| Every criterion gets one of four classes: `required` (the business decides; kept exactly; the only class compared with legacy), `convention` (the stack decides; includes legacy defects, security mechanics, accessibility), `gap` (clearly wrong, but the fix needs functionality that does not exist; left, with a backlog item, never pinned), `leave` (nothing wrong; legacy kept as the cheapest default). A second classifier classes separately | The operator marked forty criteria of that run by hand over two rounds. The first three-class wording matched his marks on about half; the four classes and the ordering rules came from his notes on the misses. Two models agreeing matched him on 7 of 13, so the owner's sample at the briefing gate stays |
| Doubt is settled by what a wrong call would cost to undo: data, permissions and structure go to the owner's table as `required`; page behavior is decided by the builder and goes to a polishing backlog | The same run: 20 of 23 owner decisions left unanswered were legacy behavior kept by default, most of them page behavior a person could change in an hour or two afterwards |
| "Preserved" is counted over `required` criteria at three levels (both applications, new side only, not tested) | The same run reported 10 of 74 stories preserved, because every criterion had to be shown on both applications and many cannot be shown on a page |
| The differences have three kinds; `unobservable-fix` is folded into `legacy-bug`, and a fixed defect is no longer pinned by a spec on legacy | Follows from the classes: a defect is `convention`, and only `required` behavior is compared |
| Accessibility joins the floor, with an automated scan in CI; "accessibility as legacy has it" is gone | The operator's decision: it is accepted practice, and cheap for an agent, so it is not deferred. A convention without a check is a wish |
| The design says which page decisions are cheap to change later; the run ends with `docs/polishing-backlog.md` | The operator's priority: getting the architecture right matters most, and page behavior is cheap to adjust afterwards with the application in front of him |

## The second reviewer is taken out (7 December 2026), used in run 6

| Change | Evidence |
|---|---|
| The brief no longer asks for a second reviewer from another model family: no second attack on the design, no second audit, no second class on a design change, no second newcomer test, no per-stage files for it. One reviewer, a subagent that wrote none of what it reviews, does each. The operator's closing reviews run the second family only with `SECOND_REVIEWER=yes` (off by default) | A whole run in which the second reviewer was unavailable from the first hour: the agent still prepared its prompts and marker files at every stage, and said so in its feedback. The operator's decision: get the process efficient with one model first; a second model is a separate improvement to add back later. The earlier text is in this file's history |

## Legacy file extensions are never kept in addresses (6 December 2026), used in run 6

| Change | Evidence |
|---|---|
| The new application's addresses never carry the legacy technology's file extensions; an approved change, not a question | The operator's experience at two design gates on two applications: each agent kept the extensions as observable behaviour or asked, and each time he had them removed |

## The walkthrough is prepared for the person who does it (6 December 2026), used in run 6

| Change | Evidence |
|---|---|
| The briefing tells the operator to choose the walkthrough password; no sign-in file in the agent's working area. Where the walkthrough uses a legacy copy the agent started, the briefing says so and gives the commands as the operator must type them | The operator's experience at a briefing gate: the earlier wording had the agent put the sign-ins in a file the operator could not read, and the briefing sent him to "your clone" while the agent's own copy held the ports |

## Time recorded per work item (6 December 2026), used in run 6

| Change | Evidence |
|---|---|
| Each merged work item gets a row in `docs/item-times.tsv` (building, waiting on CI, review, comparison with legacy, other), and each other stage a row in `docs/stage-times.tsv`; the final report totals them. A record, not a budget | A run took about 38 minutes a story for about 100 lines each, and nothing recorded where the minutes went, so nobody could say which part to shorten |

## From the agent's feedback and the re-check of a fix round (6 December 2026), used in run 6

| Change | Evidence |
|---|---|
| Fix round: fix the class of fault and name the neighbouring routes checked; never write "fixed", write "addressed; re-check pending" with the failing-first test | A re-check by a reviewer that built nothing: of the findings the agent called fixed, about half held fully; several closed only the route the reviewer had shown. The agent's feedback proposed the wording |
| Fix round: legacy behavior kept on purpose is not fixed at any severity; "cheap" is defined by four conditions | Low findings inherited from legacy were filed under "fix what is cheap" and the agent asked the operator what cheap meant; the closing-review script now files inherited low findings apart |
| The agent reads every comment the operator has left anywhere, before each work item and each stage | The agent's feedback: it read the operator's decisions on a finding and on two items too late, after the work they governed |
| The merge check is run by itself and never piped | The agent's feedback: a pull request merged while the check refused it, because a pipe hid the exit status |
| A feature legacy lacks is a regression with a recommendation until the owner approves it | The agent's feedback: the difference kinds had no place for one |
| What is regenerated after the last code change follows the residue pull request in a documents-only pull request | The agent's feedback: two steps each claimed to be last |
| Astra is spent first on the design attack, then on the audit of the part; Codex is given no standing input | The agent's feedback: Astra's usage ran out before the later stages, and Codex waited for input until given none |

## The reviewer can have its own identity (6 December 2026), used in run 6

| Change | Evidence |
|---|---|
| A sentence on the reviewer's identity, filled by the operator's settings: with a second GitHub App, the reviewer subagent posts through `gh-reviewer` under its own login, `REVIEWER_LOGINS` names it, and the main session never uses it; without one, the earlier arrangement is stated | Closing reviews of a run found that an approval written by the builder's own login passed the approval check, and the agent's feedback named the single shared identity as the cause. Both identities run as one operating-system user, so this makes approvals attributable and countable; it does not prevent misuse |
| A pull request that changes a gate needs an approving review under the reviewer's identity where the run has one | The same |

## Numbered statements at the level of behaviour (6 December 2026), used in run 6

| Change | Evidence |
|---|---|
| A numbered statement gives the behaviour protected and every condition, order or limit a reviewer would attack; it names no test title, file, function or library call, and cites a decision record's figure instead of repeating it. It says only what kind of check will hold it; the trace names the tests | The agent's own feedback after a run: statements that named test titles and limits turned each later refinement into a logged design change (135 entries, each classed by two reviewers). The line is drawn narrower than the agent proposed, so the statement still carries what the operator needs to judge the design; whether it does is to be judged at the next design gate |
| A change to a test, file or function that leaves every statement and record true as written is not a design change | The same |

## The legacy application is not always a VM (5 December 2026), used in run 6

| Change | Evidence |
|---|---|
| Three sentences say "the legacy application" where they said "the VM" (one writer at a time, the rules of conduct given to subagents, the broken-environment list), so they hold when the builder runs the legacy application in Docker (`LEGACY_ENV="container"` in `operator/build.sh`) | Operator's decision to run small legacy applications that ship with a Docker environment; wording only, no rule changed |
| What the interactive legacy instance is and how it is reset moved to the profile (`LEGACY_INSTANCE`, `LEGACY_RESET`); the example profile holds the earlier text word for word | The earlier sentences ("the operator resets it", "you cannot reset, restart or log into it", "open an `operator-request`") are false when the builder runs legacy in its own container |
| The application repository's visibility is stated (`{{APP_VISIBILITY}}`, from the operator's settings), with one sentence on what must not go into a public repository; the legacy repository is no longer called private | Operator's decision to make run repositories public so that hosted CI is free; "both private" was no longer always true |

## The second reviewer is skipped when unavailable (5 December 2026), used in run 6

| Change | Evidence |
|---|---|
| When the second reviewer's CLI is at a usage limit, missing, not signed in or failing, the builder records it and goes on with one reviewer; it no longer retries before the gate, and no longer treats another failure as a broken environment | Run 4: the second reviewer's subscription limit is low; the builder set a one-hour timer for the limit to reset before a retry. Operator's decision: while the runs are for improving the process, a missing second reviewer must not cost time |

## CI tiers and a pipeline fast from the first commit (4 December 2026), used in run 6

Added to version 4 after run 4's first figures and a speed-up of a finished whole-application suite. The text is
in `brief.md` ("CI tiers", "CI cost", stages 6, 9 and 14) and in the `ci-pipeline` skill and its templates.

| Change | Evidence |
|---|---|
| Sixteen rules for a fast pipeline, built in at the scaffold: start scripts that take a port and a database name, tests that create what they assert on, drivers that read a page in one call and wait for the page with one shared helper, a time budget per test and file, a smoke set tagged as specs are written, one suite run per event, fewer and fuller jobs, a time limit on every environment start, the queue rules, measuring on a fresh database, nothing global to the application in a test, random test data, E2E jobs that do not wait for unit jobs, runs on `main` never cancelled, waiting measured apart from working | Run 3's finished suite took 22 to 25 minutes on every commit on one worker; a fixed wait copied into each driver was most of the test time, and removing it nearly halved the suite with no assertion changed; one driver read a page row by row; the new-target suite ran twice on every push to `main`; in run 4 a hung legacy start held a branch's queue for an hour and two runs were cancelled by the queue; jobs were billed about twice their working time |
| Two tiers, behind one switch (`E2E_TIERS`): on in a build run from the scaffold, off at handover. On: a pull request runs the smoke set, the tests its contract cites and the specs it changes; the whole suite runs on `main` | Operator's decision: the whole suite on every pull request becomes the slowdown as a build grows; a team new to the harness should start without the tiers |
| When `main` is red: stop merging, find the commit by bisection running only the failing tests, revert by default, reopen the work item with the failing test in its contract. The pipeline opens and closes the `BROKEN: main is red` item, assigns it, and fails every pull request but the fix while it is open | Operator's decision, accepting that a regression outside the work item's tests is found after the merge. Run 3: the merge gate held in practice but CI did not enforce it |
| One required E2E check (`e2e`) in both modes | A skipped matrix job reports under its bare name, so requiring the shards would block every pull request with the tiers on |
| Red spells, commits per search, queue and run minutes, and the agent's minutes waiting on CI are reported at each part close | Operator's decision; nothing in run 3 measured waiting apart from working |

Not done: the whole suite after every N merges instead of after each one. The same search finds the culprit inside a
batch.

## Version 4 (3 December 2026), used for run 4

Written after run 3, the first run that built the whole application. The original was 5,794 words against
6,100 for version 3; the generalised text here is longer. It has eleven new steps in it; an audit of version 3 against what the agent did
was used to drop instructions that had not earned their place.

| Change | Evidence |
|---|---|
| A briefing gate before the design: a domain briefing with walkthroughs on the legacy application, checked by a subagent that follows the text alone | The operator reviews the design without the hours the agent has spent in the legacy application (operator's decision after run 3) |
| A second reviewer from another model family at the design attack and the part audit | Post-run reviews of run 3 by two model families found largely different problems |
| CI cost rules: the legacy job runs on a spec change, on a schedule and on a label; the new-target suite is required on every pull request | Run 3's CI bill, most of it the legacy jobs; a review finding that the parity suite ran only on labelled pull requests |
| Each decision record starts with the decision, then a summary of at most ten lines, then an appendix; decisions are ranked | Operator's decision after run 3 |
| Commitments are marked in the design; everything else is the builder's choice | Run 3's design changed in many commits after approval, and every change counted as a design change |
| Design changes are classed by a reviewer, not by their author; a weakening change is restored by default; only a real disagreement reaches the operator | In run 3 the builders classed their own changes, and one reached the operator while reviewers found several more that weakened the design |
| The approval must come after the last change; no approval with edits requested; no force-push on a reviewed branch | Post-run check: in run 3 an approval was given with edits requested, the branch was then rewritten, and later records carried an approval that preceded them |
| In a decision record the decision and summary are immutable; scope and appendix may be edited | Audit of the brief; the agent's own request |
| Dropped: several per-record bookkeeping fields, two generated catalogue files, a model note on every file, a list of known skill faults, the long "Done when" | Audit of the brief against what the agent did |
| The evidence gate is described as a record, not a control | Audit of the brief; post-run review |
| Exception kinds are listed, approved by the reviewer, and matched by a test's full title | Post-run check; post-run review |
| No retries; a flaky test is reported as unresolved; drivers may not translate, answer for an application, or read the test API | Post-run check: a retry that hid a failing legacy test; a driver that translated one application's output |
| Bite checks extended to parity specs, exceptions and driver functions | Post-run check: tests that could not fail. Audit of the brief: the earlier wording did not cover them |
| Conduct on the shared legacy VM: name prefixes, one writer, a ceiling on records, seeded data untouched; third-party hosts blocked | The agent's feedback. Post-run check: requests to third-party hosts went unreported |
| Processes are stopped by recorded process id only | Post-run check: process kills by pattern ended other agents' work |
| The operator may answer any item at any time; every open item is read at each resume and each work item | A question item waited 19.5 hours in run 3 before it was picked up |
| A floor for security and operation, written as quality requirements with tests | The post-run reviews of run 3 (see `results/results.md`) |
| Economy rules in the brief; an economy and fidelity review per part | The design-fidelity review of run 3 |
| Closing reviews by sessions that built nothing, then one fix round | The post-run reviews of run 3 found what the run's own reviews had not |
| An owner-decisions round: one ranked list, at most ten items marked as worth the owner's time | Run 3 left hundreds of open items and its requirements questions never reached the operator in a usable form |
| The requirements page is generated before each gate | The operator had no usable view of the requirements in run 3 |
| Handover: a conventions guide, `AGENTS.md` with `CLAUDE.md` importing it, a user-guide draft, stories closed, process residue removed, a newcomer test with two model families | The design-fidelity review: about 26,000 of about 90,000 lines in run 3's repository were process residue |
| Final-report claims are checked by a non-author; closing documents are regenerated at the final commit | Post-run check: 12 and 14 wrong claims in run 3's final report |

Left out of version 4 on purpose: a second fix round, and a legacy instance per agent.

**Made generic for publication (4 December 2026).** After the process-check run was launched, the
brief was split into a generic text (`brief.md`) and a project profile (`project.example.md`). The
run itself used the text with its values written inline. One value is new: `APPEARANCE`, from an
owner decision after run 3 shipped with no stylesheet. It has not been used in a run.

## Version 3 (27 November 2026), used for run 3

Run 3 continued run 2's repositories to build the whole application, part by part.

- Changes to the design after approval are logged with their reason in `docs/design-changes.md`, and
  the weakening ones are put to the operator. Evidence: in run 2, when its own audit found departures
  from the approved design, the agent amended the design document and merged that with no review
  (post-run check).
- "Does it bite?": the reviewer breaks each numbered statement on a scratch branch and sees its test
  fail. Evidence: in run 2 every statement had a tagged test, but post-run checks judged that only 9
  and 3 of 17 would fail if the statement were broken.

## Version 2 (26 November 2026), used for run 2

- A system design document, reviewed by the operator in a pull request, before anything is built
  (the design gate). Version 1 had an architecture gate that was passed by a label on a pull request; it
  took three rounds in run 1, one of them only because the approval was written as a comment.
- A rule for legacy defects: fix what loses, corrupts or exposes data or blocks a task; keep every
  other observable behaviour; pin each fix with a spec on the legacy side. Evidence: in run 1 two of
  five deliberate fixes had no spec on the legacy side.
- Model use stated. The process skills were seeded as run 1's agent had left them.

## Version 1 (25 November 2026), used for run 1

The first brief: analyse the legacy application, write requirements, rebuild one part, with an
architecture gate and a parity suite run against both applications.
