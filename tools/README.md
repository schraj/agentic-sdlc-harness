# tools

Helper scripts the brief and the operator's scripts use. In a run they sit in `.claude/tools/` of the
agent's launch directory (see `../skills/README.md` for the layout). Python 3 standard library only.

All three are published as a reference from a working setup; they have not been run from this
repository as-is.

## req-view.py

Writes one self-contained HTML page that shows a run's requirements as a tree (epics, features,
stories), with the questions, suspected legacy bugs and discrepancies attached to each story, and a
count of the end-to-end tests that name each story. It is how the operator reads the requirements at
each gate: search, filter to stories with a question, a legacy bug, no test, or lower confidence.

```
python3 req-view.py <app-checkout> <out.html> [--repo OWNER/RUN-app] [--commit SHA]
```

- `<app-checkout>` must hold `requirements/requirements.json` (written by the `reconcile` skill) and
  Playwright specs under `e2e/specs/` whose test titles carry story ids in square brackets.
- `--repo` adds a link from each item to its GitHub issue; it needs `gh` signed in with read access.
- The page's last line names the commit of the checkout it was built from (`-dirty` when the checkout
  has changes), so a reader can tell which requirements it shows. `--commit` gives the line instead.

The brief has the agent regenerate the page before each gate and at the end (stage 3.4). The page
carries whatever the requirements carry. For a legacy application that usually includes names and
hosts, so do not publish a generated page without reading it.

## trace.py

Traces the design's numbered statements (`- **A<n>:** …` lines in `docs/system-design.md`) to the
tests whose titles carry `[A<n>]`, and writes `docs/trace.md`. The link comes from the test titles,
never from what a contract declares.

```
python3 trace.py [--repo .] [--design docs/system-design.md] [--junit GLOB ...] [-o docs/trace.md]
python3 trace.py --check-form [--repo .] [--design docs/system-design.md]
```

`--check-form` writes nothing. It exits 1 when the design has no `- **A<n>:**` statement, or when a
line has that shape with another prefix (`- **S12:**`), naming the line: the trace leaves such a
statement out without a word. The builder runs it before the design gate.

It only shows that a test names a statement. Whether that test would fail if the statement were
broken is what the brief's bite check (stage 9.3) is for.

## gh_app_token.py

Lets the agent act on GitHub as a GitHub App's bot and not as a person: it mints installation tokens
from the App's private key, caches and refreshes them, and can set up a clone or a `gh` wrapper to
use them. It holds no identifiers; the App id and key path come from the environment or a config
file (see the top of the file). `operator/build.sh` calls it as `APP_TOKEN_TOOL`. Needs `openssl`.
