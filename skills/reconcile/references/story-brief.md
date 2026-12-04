# Story-writing brief (template)

The subagent reads this file itself. The main agent sends only the filled-in fields (scope, entry points, documents, owners, ID ranges, roles).

---

You are writing part of the requirements for `<system>`. Read-only: work in `<clone path>` at commit `<sha>`; don't change code.

**Read first:** `<skill dir>/references/requirements-format.md` (format and rules), `<kb>/INDEX.md`, `<kb>/cross-cutting/auth-model.md` (including its access table), `<kb>/cross-cutting/oddities.md`, and the KB entries for your scope: `<features/…, areas/…>`.

**Your scope:** `<epics/features>`, covering these entry points: `<list>`. Related ingested documents: `<sources/md/… and requirement ids, or "none">`.

**App-wide concerns owned elsewhere** (don't write stories or bugs for these; note any instance as a crossing): `<e.g. login and password handling → part-a; shared email plumbing → part-c>`.

**ID ranges:** stories `S-<epic>.<feature>.<n>` within `<E-… / F-…>`; side items `Q-<letter>NN`, `B-<letter>NN`, `D-<letter>NN` (merge renumbers them).

**Roles:** use only these names: `<roles table>`. If you find a role that isn't listed, report it rather than inventing one.

**For each entry point and feature:**
1. Read the code for every behavior you write. One story per distinct thing a role can do or the system does on its own. **Keep stories small: one story is one thing a user does or sees, with at most about five acceptance criteria.** If a story needs more, split it (a coarse story cannot say what a test covers).
2. Acceptance criteria a tester can check from outside: exact messages, limits, defaults, who receives what, what each role sees or can't do and what happens if they try, invalid input. State behavior, not screens: no page names, step order or widgets unless they are themselves a rule (see the format rules). Mark anything not seen in this code as `(inferred)`, and don't give such a story `confidence: high`.
   - **Failure paths as they actually run:** trace what happens when a call, query or external service fails up to what the user sees (error page, crash, wrong message). Don't describe the handling the code seems to intend.
   - **Claims about other modules** (who reads a value, what is unused) need a whole-repository search.
   - Limits and rules that come from the database: confirm them in the code that calls it; text scanned out of a backup may be a stale copy.
3. Access: check the story's access rule against the access table in `auth-model.md`, including which checks run on postback/submit and not only on first load.
4. Compare with the documents for your scope; every disagreement is a discrepancy with both sides.
5. Bugs and questions per the rules. Check each bug's preconditions against what ships before giving it a severity. **When you find a bug pattern, search every entry point in your scope for the same pattern.**
6. Record coverage: each entry point and each document requirement id in your scope → the stories or discrepancies that cover it.

**KB errors you find** (an entry that's wrong or missing something): don't edit the entry. Write one *record* per item to `<kb>/records/<number>-<slug>.md` (the number of your work item or task), starting with the catalogue header from the KB contract (`kind: record`, `subject`, `applies_to`, `source`, `model`). The main agent applies the correction to the subject's knowledge file and cites your record in its `consolidates`; `kb_catalogue.py` fails while a record is uncited.

**Write** `<kb>/requirements/parts/<part>.json` (same shape as requirements.json, your scope only, including `coverage`).

**Return** (max ~30 lines): counts; crossings (item, which part owns it); patterns other parts should sweep for, **each as a grep-able signature** (a regex plus one line on what it finds), not prose; anything you couldn't determine.
