# requirements.json

The reconciliation output, written to `<kb>/requirements/requirements.json`. It is the source for the tracker (published as issues), for the human-readable `requirements.md`, for contracts and E2E tests, and for any evaluation.

```jsonc
{
  "system": "Name of the system",
  "code_commit": "sha the code survey was done at",
  "generated": "YYYY-MM-DD",
  "applies_to": ["src/Web", "src/Core"],       // optional: the in-scope code folders, for the catalogue header of requirements.md
  "roles": [                                   // canonical roles; every story role must be one of these
    {"name": "Customer", "identified_by": "self-registered account, no back-office role"},
    {"name": "System", "identified_by": "scheduled jobs and automatic actions"}
  ],
  "epics": [{
    "id": "E-01", "title": "…", "summary": "…",
    "features": [{
      "id": "F-01.01", "title": "…", "summary": "…",
      "stories": [{
        "id": "S-01.01.01",
        "title": "Short name",
        "role": "Customer",                    // or a list of role names
        "want": "what they can do",
        "so_that": "why it matters (omit if unknown, don't invent)",
        "acceptance_criteria": ["When X, the system does Y – exact messages, limits, recipients"],
        "evidence": [{"kind": "code|doc|tracker|db|system", "ref": "path:line@sha | sources/... | GH#12 | db:<source>#<object>"}],
        "basis": "code",                       // optional; derived from evidence kinds when omitted
        "confidence": "high|medium|low",
        "scope": "in",                         // "out" = reachable in the system but not part of its own scope
        "related": {"questions": ["Q-03"], "discrepancies": ["D-02"], "bugs": ["B-05"]}
      }]
    }]
  }],
  "discrepancies": [{
    "id": "D-01", "summary": "…",
    "code_behavior": "what the code does", "documented_behavior": "what the docs/tracker say",
    "evidence": [ … ], "recommendation": "which to treat as correct, or ask (link a question)"
  }],
  "questions": [{
    "id": "Q-01", "question": "One decision the business must make",
    "context": "why it matters; what the code does today", "options": ["…"],
    "priority": "high|medium|low",             // impact on in-scope behavior, not the number of stories blocked
    "evidence": [ … ], "blocks": ["S-…"],
    "assumption": "what the build proceeds on until the question is answered",   // required for new questions
    "current_part": true                        // optional: bears on the part being rebuilt now (label `current-part`)
  }],
  "suspected_bugs": [{
    "id": "B-01", "title": "…", "where": "screen/endpoint/job",
    "behavior": "what happens", "expected": "what should happen and why you think so",
    "severity": "high|medium|low", "evidence": [ … ],
    "reproduction": "steps a tester could follow, with preconditions"
  }],
  "coverage": {                                // the trace of the coverage pass
    "entry_points": [{"ref": "Web/Orders.aspx", "covered_by": ["S-…"], "note": "why, if uncovered"}],
    "documents":    [{"ref": "sources/md/…/SPEC-04.md or sources/md/…/requirements-list.xlsx.md#REQ-18", "covered_by": ["S-…", "D-…"]}],
    "crossings":    [{"from": "part-a", "to": "part-c", "note": "…", "resolved": true,
                      "resolution": "covered by part-c", "owner_items": ["B-…"]}]
  }
}
```

## Rules

- **Stories describe what the system does today.** They are the evidence for what a new system or a change must preserve; they are not by themselves the specification. When today's behavior is wrong, the story still states it and links a bug or question. A project that rewrites the system classes each criterion afterwards (`required`, `convention`, `gap`, `leave`, as its brief describes) in `docs/criteria-classes.tsv`, keyed by story id and the criterion's position; the requirements file is not changed for that. Write criteria so they can be classed: one behavior per criterion, and what the system does kept apart from what it lacks.
- **Behavior, not screens.** Criteria state what a role can do and see, and the rules: data shown, validation, limits, messages, who is notified, who may act. They don't prescribe the UI: no page names, step order, buttons or widgets, unless the order or the control is itself a rule (e.g. a price quote must be shown before an order is placed). Where the behavior lives in the UI goes in `evidence`. A rewrite must preserve the behavior, not the screens; criteria that describe screens make it copy them.
- **Seen, inferred or documented.** A criterion states what you saw in the code. When it rests on framework or platform behavior you did not see in this code (e.g. what a library does by default), write it as `(inferred) …` and lower the story's confidence. When it rests only on a document, cite the document and keep `basis` honest.
- **Bug or question?** A *bug* contradicts the system's own evident intent (a check enforced in one place and missing in a sibling), its documents, or a basic expectation nobody would choose (crashes, data loss, data exposed to people who shouldn't see it). A *question* is behavior whose intent you can't determine: it might be a deliberate policy. When unsure, it's a question.
- **Severity of a bug**, after checking its preconditions against what actually ships (configuration, database objects, framework request validation, who can reach the page):
  - **high:** reachable by the people the system serves, and exposes or corrupts data, breaks a core task, or crashes it;
  - **medium:** a real defect that needs unusual input or access, or degrades a non-core task;
  - **low:** cosmetic, unreachable in the shipped configuration, or affecting only administrators' convenience.
  If a reproduction depends on something that doesn't ship, say so and lower the severity.
- **Discrepancy:** code and an ingested document or tracker item disagree. Always record both sides with evidence.
- **Out of scope but reachable:** code deployed with the system that isn't one of its features (e.g. an add-on bundled with the installation) gets short stories with `"scope": "out"` in **its own epic**, one scope question, and bugs for anything dangerous. It is neither a missing feature nor dead code.
- **Document requirement ids:** cite a requirement inside a document as `<doc path>#<id>`; `validate --kb` checks the id occurs in that document.
- **Overlapping roles:** if one role always includes another (every admin is also a signed-in user), say so in `identified_by` and use the narrowest role that the behavior needs.
- IDs are stable once published. New items get new IDs; never renumber after `publish`.
- Every story, discrepancy, question and bug has at least one evidence ref.
