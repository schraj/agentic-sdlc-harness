# Lessons so far

Each lesson is tied to an observation in `results.md`. They come from three runs on one application
with one operator, so read them as working hypotheses that changed the brief, not as findings.

**1. A score against legacy behaviour is not fitness to run.**
Run 3 recovered 94.2% and 90.3% of the held-out legacy behaviours and was judged not acceptable for
production by a reviewer that built nothing. The score did not see missing throttling, unsafe
defaults or the absence of a deployment path, and it was never meant to. Report it as one measure
among several.

**2. Reviewers that built nothing, from two model families, find different things.**
The two families' reviews of run 3 overlapped little: one found mostly security and readiness
problems, the other mostly business logic.
Brief v4 puts a second family at the design attack, the part audit and the closing reviews.

**3. A check must be shown to fail when its rule is broken.**
In run 2 every numbered design statement had a test tagged with its number, yet post-run checks judged
that only 9 and 3 of 17 would fail if the statement were broken. Brief v4 asks for targeted mutation
testing, which it calls a "bite check": on a scratch branch, break each rule in one place and run
its check; a check that stays green is no check. The same goes for specs whose point is that
something does not happen, for exceptions, and for the test drivers.

**4. The agent's own closing claims need checking by a non-author.**
The final report of run 3 contained 12 and 14 claims that post-run checks found wrong, up from 2
(run 1) and 3 (run 2), each by one check. A report written by the session that did
the work is a set of claims. Brief v4 has a subagent that wrote none of it check every claim against
the repository and the CI records before it is published.

**5. A human gate only works if what the human must decide is on one page at the top.**
In run 4 the approved design was about 20,000 words, and an assumption that was the operator's to answer sat
deep inside it. An approval of a document that long is not a decision on everything in it. What the
human must decide belongs on one page, first.

**6. Route disagreements agent to agent, and bring the human only real disputes.**
In run 3 the builders classed their own changes to the approved design, one change reached the
operator, and reviewers later found several more that weakened it. Brief v4 has a reviewer that did
not write the change class it, restores a weakening change by default, and brings the operator in
only when the builder holds that the approved design is wrong.

**7. Appearance and "does it start from the README" were requirements nobody wrote.**
Run 3's application has no stylesheet and does not start from its own README, and no requirement,
test, score or review said so. What
nobody writes down, an agent does not build and a checker does not check.

**8. Someone must open the running application.**
Every problem in the section "What nobody had flagged" was found by a person opening the
application, after two scores, three reviews and an audit. A walkthrough written afterwards and
checked by a fresh agent then produced 12 faults. Brief v4 moves this forward: a walkthrough of the
legacy application at the briefing gate, the same walkthrough on the new application at handover,
and an adversarial reviewer that must start the application from its README.
