# Results so far

**Status: preliminary and mostly qualitative. Two target applications, one operator, seven completed
runs.** Nothing here has been repeated by a second person. The numbers are small-sample observations, not
benchmarks.

The first target is a legacy ASP.NET Web Forms application with public, account-holder and staff-facing
parts. The second is a small PHP application for booking places on events, written by hand as a fast test
target, with known behaviours planted in it. Neither is named, and their code is not published.

## The runs

| | Application | Built | Brief | Outcome |
|---|---|---|---|---|
| Run 1 | first | one part of the application | v1 | complete |
| Run 2 | first | the same part, from scratch | v2 | complete |
| Run 3 | first | the whole application, continuing run 2's repositories | v3 | complete |
| Run 4 | first | one feature, end to end (account creation, sign-in, sign-out), every stage and gate | v4 | complete |
| Run 5 | second | the whole application | v4 | complete |
| Run 6 | second | the whole application, from scratch | v5 | complete |
| Run 7 | second | the whole application, from scratch | v5, revised | complete |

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
written are kept as the run's result; the fix round is reported separately. Run 4 was the first run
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

## Run 4, the process check

Run 4 built one feature, end to end, and carried out every stage and gate of brief v4 in full. It was a check
of the process, not of how much gets built, and it was not scored against the inventory.

- **Time:** 67.7 hours from launch to the end; the operator's time 179 minutes, 30 of them for a machine
  rebooted by mistake.
- **Cost:** at least $627 in model usage at list API rates; the record lost a reading, and the true figure
  is between about $680 and $724.
- **What was built matched legacy where it was compared:** 125 parity tests, no divergence.
- **The closing reviews, run as a stage for the first time, filed 43 findings: 5 high, 12 medium, 26 low.**
  The whole-application review said not to accept it for production as it stood.
- **One fix round:** a re-check by a reviewer that built nothing found 2 of the 5 high findings fixed and 3
  partly fixed. All three partly fixed ones were about the gates.
- **Nothing outside the builder's model family checked the build.** The second family's reviews stopped on a
  usage limit or were refused by its provider.
- **Most of the cost was not coding.** The application is about 3,300 lines; its tests, tooling and process
  documents are over 50,000.
- CI: 204 runs and about 3,500 runner minutes for 61 merged pull requests.

## Runs 5 to 7, on the small application

The same application was rebuilt three times, each from scratch, with the brief changed between runs. A run
takes about a day, which is what the small application is for.

| | Run 5 | Run 6 | Run 7 |
|---|---|---|---|
| Launch to end | 20.7 hours | 33.8 hours | 28.6 hours |
| Model usage, list API rates | $412.86 | $274.78 | $329.69 |
| The operator's minutes | 130 | 113 | 52 |
| Closing findings (high / medium / low) | 0 / 9 / 15 | 2 / 10 / 11 | 2 / 10 / 14 |
| Planted behaviours found | all | all | all |
| Planted behaviours handled as the brief asks | all (older scoring) | all but two | all; two of them only partly |

How to read this:

- **The rows scored are not published**, and each run was scored once, by a session that built nothing.
- Run 5 was scored before the brief had classes, so its last row is not comparable with runs 6 and 7.
- In run 7 two rows count as handled because of a decision the operator made as owner during the run.
- **The process changed between every pair of runs**, so the fall in the operator's minutes is not a
  controlled result.

**Run 7 was the acceptance run, with four conditions written down beforehand. It met three.** The fourth was
that the closing reviews find nothing serious about the harness's own gates. The adversarial reviewer showed
that a check could be removed and its test skipped, and every automated gate still passed; only the
reviewer's approval stood in the way. The operator passed the run all the same: the
application was close enough to ready that he would use it.

That hole is now closed in the harness's templates: a skipped, inverted, empty or missing test report fails
its job, with a test that fails without the fix. The change has not yet been used in a run. What the check
does not see is listed in the CI skill.

Other things run 7 showed:

- **Review inside the run had an effect.** A reviewer with its own identity made 80 reviews on 42 of 49
  merged pull requests; 20 of 42 first reviews asked for changes. Median stated time per review: 7 minutes.
- **CI cost per merged pull request was 11.9 runs and 49.8 runner minutes** (581 runs, 2,442 minutes, 49
  pull requests). The changes made after the run aim at that figure; they are not yet measured.
- **The operator and the agent did not class behaviours alike.** On a blind sample of 20, the operator's
  first marks matched the agent's on 13. The class wording was rewritten afterwards.

## Limits of all of this

- Two legacy applications, one of them small and written for the test; one operator.
- The builder, the post-run checks and the reviewers are all language models. For runs 1 to 3 the checks and
  reviewers came from two model families; from run 4 on, from one.
- The post-run reviews are single reviews, not repeated.
- The process changed between every pair of runs, so no two runs are a controlled comparison.
- The held-out inventories, the scoring prompts and the reviewers' material are not published.
- The changes made after run 7 have not been used in a run.
