# First results

**Status: preliminary and mostly qualitative. One target application, one operator, three completed
runs and one run in progress.** Nothing here has been repeated on a second application or by a second
person. The numbers are small-sample observations, not benchmarks.

The target is a legacy ASP.NET Web Forms application with public, account-holder and staff-facing
parts. It is not named, and its code is not published.

## The runs

| | Built | Brief | Outcome |
|---|---|---|---|
| Run 1 | one part of the application | v1 | complete |
| Run 2 | the same part, from scratch | v2 | complete |
| Run 3 | the whole application, continuing run 2's repositories | v3 | complete |
| Run 4 | one feature, end to end (account creation, sign-in, sign-out), every stage and gate | v4 | in progress |

## Behaviour recovered

Each finished run was scored against a held-out inventory of legacy behaviours by two independent
scorers, one per model family, that took no part in planning or building.

| | First check | Second check |
|---|---|---|
| Run 1 | 94.4% | 90.3% |
| Run 2 | 90.3% | 82.4% |
| Run 3 (whole application) | 94.2% | 90.3% |

How to read this:

- **The inventory is not published**, so these figures cannot be checked from this repository.
- **They measure recovery of legacy behaviour only.** They say nothing about whether the new
  application is secure, economical, maintainable or fit to run. The rest of this page is about that
  gap.
- Runs 1 and 2 built one part of the application; the figures are not comparable by scope.
- **The runs cannot be ranked on them.** The gap between the two post-run checks is as large as the gap
  between the runs.
- All three rows are scored on the same inventory.

## Run 3 in figures

- **Cost:** $950.33 in model usage, priced at list API rates.
- **The operator's time:** 50 minutes (self-recorded), most of it the design review and the answers
  round.
- **The merge gate held in practice; CI did not enforce it.** Post-run checks found no pull request
  merged without the parity suite green on its exact commit.
- **The agent's final report was not reliable:** post-run checks found 12 and 14 claims in it that
  were wrong. (Run 1: 2; run 2: 3; each by one check.)

## What reviewers who built nothing found in run 3

Three reviews were made afterwards by sessions that had built nothing.

**A whole-application review** judged it not acceptable for production:

- no throttling on credential endpoints;
- no migration or deployment path;
- defaults that are unsafe unless overridden;
- an open redirect;
- an account-inactive flag that is never read;
- the parity suite ran only on labelled pull requests, so the gate that held in practice was not
  enforced.

**A design-fidelity review** looked at what was decided below the approved design:

- of 20 implementation choices, 6 were sound, 8 acceptable, 5 questionable and 1 unsound (mail
  transport with TLS off);
- application code was about 11,800 of about 90,000 lines in the repository, with about 26,000 lines
  of process residue (superseded records, agent files, run logs);
- a hand-written HTML sanitiser had replaced the library named in the approved design, and the
  change had been logged as "same".

**A review by a second model family** concluded: withhold acceptance. It made 23 findings, 12 of
them high, mostly in business logic. The two families' reviewers found largely different problems.

**These reviews were made after run 3 had ended, so none of their findings was fixed.** That is the
main change in brief v4: the same reviews now run as a stage, before the run closes. Their findings
are filed as issues, and the building agent gets one fix round, in which each fix starts from a
failing test and a finding it disputes is argued in the issue, not closed. The findings as first
written are kept as the run's result; the fix round is reported separately. Run 4 is the first run
to do this.

The same reviews also found things to rely on: the application code itself is small, and staff
authorisation fails closed, with a test that walks every route as many different users.

## The brief against what the agent did

An audit of the run 3 brief, instruction by instruction, against the record of the run:

| Of 134 instructions | |
|---|---|
| followed | 77 |
| partly followed | 37 |
| followed in form only | 1 |
| not followed | 1 |
| never triggered | 7 |
| cannot tell | 11 |

## What nobody had flagged

Found only when someone opened the running application, after all of the above:

- **It ships no stylesheet.** Pages are bare HTML. Seven images are missing.
- **Following its README from a fresh clone does not give a working application:** state-changing
  requests are refused, mail is silently not sent, and a seed command fails.
- A walkthrough of the application written afterwards (58 steps, checked by a fresh agent following
  the text alone, with 15 corrections) produced 12 faults.

None of the scores, the reviews or the run's own reports had flagged any of this.

## Run 4, the process check (in progress)

Run 4 builds one feature, end to end, and carries out every stage and gate of brief v4 in full. It
is a check of the process, not of how much gets built.

- About $175 had been spent when building began.
- **Briefing gate:** the operator's first walkthrough on the legacy application, following the
  agent's domain briefing, was judged very useful for learning the application.
- **Design gate:** two rounds. The operator asked for a separate API; the agent revised.
- The approved design was about 20,000 words, and an assumption that was the operator's to answer
  sat deep inside it.
- Still to come: the closing reviews, the fix round and the handover stage, none of which has run
  before.
- **No outcome yet.**

## Limits of all of this

- One legacy application, one technology pair, one operator.
- The builder, the post-run checks and the reviewers are all language models; the checks and the
  reviewers come from two model families, the builder from one.
- The post-run reviews of run 3 are single reviews, not repeated.
- The process changed between every pair of runs, so no two runs are a controlled comparison.
- The held-out inventory, the scoring prompts and the reviewers' material are not published.
