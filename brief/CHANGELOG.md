# Changelog of the brief

Each version of the brief was written after a run, from what that run showed. "Evidence" names the
kind of observation that drove a change: a post-run check, a post-run review, an audit of the brief
against what the agent did, the agent's own feedback, or the operator's experience at a gate.
Versions 1 to 3 are not published; `brief.md` is version 4.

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
