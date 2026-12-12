# agentic-sdlc-harness

The harness one person uses to run measured, agent-driven rebuilds of a legacy web application, and
the results so far.

A coding agent is given a legacy application and a brief. It analyses the code, writes requirements,
designs a replacement, builds it, and shows by tests run against both applications that the new one
does what the old one did. One person, the operator, comes back only at fixed gates. Sessions that
built nothing then score and review the result.

The target so far is a legacy ASP.NET Web Forms application with public, account-holder and
staff-facing parts. It is not named and none of its code is published.

**Status: preliminary, mostly qualitative, one target application, one operator.**

## Who it is for

People who run long unattended agent builds and want to see one working process in full: the brief,
the gates, the operator's scripts, and what went wrong. It is not a product or a framework.

## The process at a glance

| Stage | What happens | Human gate |
|---|---|---|
| 1–2 | Workspaces; legacy code read into a knowledge base | |
| 3 | Requirements: stories, quality requirements, questions | |
| 4 | Domain briefing with walkthroughs on the legacy application | **Briefing:** the operator reads it with legacy open |
| 5 | System design and decision records, attacked by two reviewers | **Design:** the operator approves; nothing is built before |
| 6–8 | CI pipeline, parity specs proven on legacy first, work items | |
| 9–10 | Part review (trace, audit, bite checks); full parity run | |
| 11–12 | Reviews by sessions that built nothing; one fix round | **Closing review** |
| 13 | One ranked list of decisions for the owner | **Answers:** the operator answers the marked items |
| 14–15 | Handover, newcomer test, final report checked by a non-author | |

Between gates the agent does not wait: it decides, records its assumption as a question item, and
carries on.

## What is in the repository

| Path | Contents |
|---|---|
| [`brief/`](brief/) | [The brief](brief/brief.md) given to the building agent, generic: the core of the harness. A [project profile](brief/project.example.md) supplies the target's and the run's specifics |
| [`brief/CHANGELOG.md`](brief/CHANGELOG.md) | What changed in each version, and the evidence for it |
| [`operator/`](operator/) | The operator's scripts: setup, launch, resume at gates, closing reviews |
| [`review/`](review/) | How the closing reviews are organised |
| [`skills/`](skills/) | The agent skills the brief names, as used in the runs, with `actions/` and `tests/`. `ci-pipeline` builds a CI that is fast from the first commit, with an optional two-tier mode (one repository variable, on in a build run, off at handover) that enforces "merge nothing while main is red" |
| [`tools/`](tools/) | `req-view.py` (the requirements page), `trace.py`, a GitHub App token helper |
| [`results/`](results/) | [Results so far](results/results.md) and the [lessons](results/lessons.md) they support |

## Headline results

- **Seven completed runs, three of them scored this way.** Behaviour recovered, scored against a held-out inventory of legacy behaviours
  by two independent scorers (one per model family) that built nothing: run 1, 94.4% / 90.3%; run 2,
  90.3% / 82.4%; run 3 (whole application), 94.2% / 90.3%. The inventory is not published,
  and these numbers measure recovery of legacy behaviour only.
- **Run 3** cost $950.33 in model usage, priced at list API rates, and 50 minutes of the operator's
  time (self-recorded). The merge gate held in practice; CI did not enforce it. Post-run checks found
  12 and 14 wrong claims in the agent's final report.
- **Reviewed afterwards by sessions that built nothing, run 3 was judged not acceptable for
  production** (no throttling on credential endpoints, no deployment path, unsafe defaults, an open
  redirect). A second model family's review: withhold acceptance, 23 findings, 12 high. The two
  reviewers found largely different problems. In run 3 these reviews came after the run had ended,
  so nothing was fixed. Brief v4 makes them a stage of the run: the findings go back to the building
  agent for one fix round, each fix starting from a failing test, before the run can close.
- **Found only when someone opened the running application:** it ships no stylesheet, and following
  its README from a fresh clone does not give a working application. No score, review or report had
  flagged this.
- **Run 4** (one feature, every stage and gate) was the first run to include the closing reviews and
  the fix round: 43 findings, 5 of them high; after one fix round a re-check found 2 of the 5 fixed and
  3 partly fixed. It cost at least $627 and 179 minutes of the operator's time.
- **Runs 5 to 7** rebuilt a second, small application three times from scratch, about a day each. The
  operator's minutes fell from 130 to 113 to 52. In run 7 an adversarial reviewer showed that a removed
  check with its test skipped passed every automated gate; that hole is now closed in the templates,
  and the change has not yet been used in a run.

## Limitations

- Two legacy applications, one of them small and written for the test; one operator. Nothing has been
  repeated by a second person.
- The process changed between runs, so no two runs are a controlled comparison.
- The recovery figures cannot be checked from here, and the two post-run checks differ by as much as
  the runs do.
- The scripts are a reference from one macOS setup, edited for publication and not run since.

## Not published

- the held-out behaviour inventory and the scoring prompts;
- the reviewers' rubric and prompts;
- the usage measurement and cap handling;
- the run procedure.

They are withheld so that agents in future runs cannot read how their work is reviewed, scored and
measured.

Licence: Apache-2.0 ([`LICENSE`](LICENSE)).
