# Area survey brief (template)

Fill the `<…>` parts and send one brief per subagent. Keep the rest as is.

---

You are surveying one area of `<system>` for its knowledge base. Work read-only in `<clone path>` at commit `<sha>`; don't change code.

**Your area:** `<name>`: `<paths / globs>` (about `<N>` hand-written lines). Ignore generated or duplicated trees: `<list from INDEX.md>`.

**Read first:** `<kb>/INDEX.md`, `<kb>/cross-cutting/auth-model.md`, `<kb>/cross-cutting/conventions.md`, and these ingested documents about your area: `<sources/md/... or "none">`. Don't re-derive what those entries already explain; cite them.

**Write** (each file starts with the provenance header from `kb-contract.md`, `verified_by: <slot>/<area>`):
- `areas/<area>.md`: structure, entry points, data touched, how it connects to other areas.
- `features/<feature>.md` for each user-facing feature that lives entirely in your area: `<expected list, or "decide">`.
- `cross-cutting/<topic>.md` for: `<e.g. the integration whose code is here, or "none">`.

**For every entry point, capture** (what the code does, not what names suggest):
- Who reaches it and how the code decides; note any entry point with no check. Work out your rows of the access table (login? roles? does the check also run on submit/postback/API calls, or only on first load?) and **return them**; don't edit `auth-model.md` (other subagents run at the same time; the main agent merges).
- Each user-visible action, in plain language.
- Rules: validations with exact messages, required fields, limits, state transitions, calculations, defaults, date/time rules, ordering and filtering.
- Side effects: data written, emails/messages (to whom, when, what), files, external calls.
- Behavior that depends on configuration or lookup data.
- Failure paths: what the user actually sees when a call, query or external service fails — trace the exception handling up to the page, don't assume the intended handling works.
- Oddities: dead or unreachable code, disagreeing duplicate logic, swallowed errors, anything that looks like a bug, each with a code ref and a severity (high/medium/low). Don't fix anything.
- **Claims beyond your area** ("X is never called", "Y reads this value", "unused") need a whole-repository search; cite it, or don't make the claim.
- Secrets in code or config: mention the file and line, **never the value**.

Refs: `path:line@<sha>` for code, `db:<source>#<object>` for database objects, `sources/md/...` for documents.

**Return** (max ~40 lines): files written; your access-table rows; oddities one per line as `severity | description | code ref | verified? (y/n)`; anything that belongs to another area (name the area); what you couldn't determine.
