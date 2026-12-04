# tools

## req-view.py

Writes one self-contained HTML page that shows a run's requirements as a tree (epics, features,
stories), with the questions, suspected legacy bugs and discrepancies attached to each story, and a
count of the end-to-end tests that name each story. It is how the operator reads the requirements at
each gate: search, filter to stories with a question, a legacy bug, no test, or lower confidence.

```
python3 req-view.py <app-checkout> <out.html> [--repo OWNER/RUN-app]
```

- `<app-checkout>` must hold `requirements/requirements.json` (written by the `reconcile` skill in
  [schraj/agentic-sdlc-skills](https://github.com/schraj/agentic-sdlc-skills)) and Playwright specs
  under `e2e/specs/` whose test titles carry story ids in square brackets.
- `--repo` adds a link from each item to its GitHub issue; it needs `gh` signed in with read access.
- Python 3 standard library only.

In a run the brief has the agent regenerate the page before each gate and at the end (stage 3.4), from
`.claude/tools/` in its launch directory.

The page carries whatever the requirements carry. For a legacy application that usually includes
names and hosts, so do not publish a generated page without reading it.

Published as a reference from a working setup; it has not been run from this repository as-is.
