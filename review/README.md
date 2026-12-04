# Closing reviews

A run ends with reviews by sessions that built nothing. This note says how they are organised. The
reviewers' rubric and prompts are not published (see "Not published" in the top-level README).

## Where they sit

1. The building agent finishes its own part review and parity run, has a fresh subagent start the
   application from the README alone, and stops at the closing-review gate
   (`WAITING-FOR-CLOSING-REVIEW`).
2. The operator's side (`operator/closing-review.sh`) takes a clean clone of the application
   repository at that commit and runs four reviews, each in its own folder, none seeing another's
   output:
   - a whole-application review by a top model of one family;
   - the same review by a top model of a second family;
   - an adversarial review by the first family, which starts the application and tries to break it;
   - an adversarial review by the second family, which works by reading only.
3. Each reviewer writes a review and a list of findings with a severity and a confidence. The list as
   first written is kept as the run's result, whatever is fixed later.
4. Findings are filed as issues labelled `review-finding` in the application's repository: one issue
   per critical, high or medium finding, and one issue per reviewer for the low ones.
5. The driver resumes the building agent for **one fix round** (stage 12 of the brief). For each
   critical or high finding it first writes a test that fails because of the finding, then fixes it.
   If it cannot make the test fail, or the behaviour is legacy behaviour kept on purpose, it says so
   on the issue with its evidence and labels it `disputed` or `inherited`. There is no second round;
   the reviewers re-check the fixes only.

## Why it is built this way

- **Reviewers that built nothing.** In run 3 the building agent's own reviews and its final report
  missed what outside sessions then found.
- **Two model families.** On run 3 the two families' reviews found largely different problems.
- **An adversarial pair.** The faults found last in run 3 (see `results/results.md`) were found by
  opening the running application, which none of the reviews had done.
- **Findings kept as first written.** The findings before the fix round are a result of the run; the
  state after it is a different one.
- **No legacy source files go to a second provider** (checked by file name); excerpts quoted in the
  new repository's documents can.

## Status

The closing-review step was written after run 3, from what that run's reviews showed. Run 4 has not
reached this gate yet, so the step has not been used in a run. The run 3 reviews reported in
`results/results.md` were made by hand, before this script existed, and without a fix round.
