---
name: doc-ingest
description: Bring existing requirements and documentation (Word, PDF, Excel, PowerPoint, HTML, wiki exports, tracker items such as GitHub issues) into the knowledge base as verbatim originals plus markdown with provenance. Use during knowledge-base bootstrap, or whenever new documents or tracker history arrive.
argument-hint: "<kb dir> <paths… | github:owner/repo>"
allowed-tools: Bash(python3 ${CLAUDE_SKILL_DIR}/scripts/ingest.py *)
---

# Document ingestion

Everything the organization already wrote about the system goes into the knowledge base before reconciliation: requirements docs, manuals, help text, test plans and results, data dictionaries, tracker items and their comments. Originals are kept unchanged; markdown copies are what agents read.

Script: `python3 ${CLAUDE_SKILL_DIR}/scripts/ingest.py` (run with `-h` for all commands).

## Steps

1. **Find the material.** In the repo: docs folders, `*.doc*`, `*.pdf`, `*.xls*`, `*.ppt*`, README/CHANGELOG/LICENSE, help pages, test plans and results, database scripts and backups. Outside the repo (shared drives, wiki, tracker): ask the user, unless you are running non-interactively or the user already named the sources. In that case don't ask; record in `INDEX.md` that external sources were not checked. Don't ingest source code here; the code survey covers it.

2. **Files:** `ingest.py files --kb <kb> --origin <short-name> --root <repo root> [--exclude <glob>]… <path>…`
   - `--root` keeps folder names in the KB (they often carry meaning: Specifications vs Test Plans). Prefer listing the document folders as paths with `--root <repo>`; use `--exclude` when documents are scattered through the code.
   - `--origin` names where the material came from (`repo-docs`, `shared-drive`, …).
   - The script converts the whole batch in one MarkItDown run. It extracts Word 2003 XML (`.doc` files that are really XML) itself, treats extensionless UTF-8 files as text, drops embedded base64 images (counted in the manifest), and redacts likely secrets in the markdown copy (counted as `redactions`).

3. **GitHub issues and pull requests:** `ingest.py github-issues --kb <kb> --repo owner/repo` (needs `gh`; run once per repository, including upstream or forked-from repositories). Pull requests are tracker history too: a merged PR records a behavior change, the files it touched and often who approved it. Other trackers: export issues *and* change requests to files and use `files`.

4. **Review the manifest** (`<kb>/sources/manifest.json`). Statuses: `converted | copied | suspect | summarized | skipped-irrelevant | skipped | failed`.
   - **`suspect`** (output looks like markup), **`failed`** and **`skipped`**: handle each one, then record what you did with `ingest.py mark --kb <kb> --item <manifest key> --status summarized|skipped-irrelevant --note "<what you did>" [--md <your summary file>]`. Nothing stays unexplained.
   - **Spot-check `converted`:** open any file whose `chars` is far from the others (say >10× or <0.1× the median), and any spreadsheet.
   - Common legacy types:

     | Type | What to do |
     |---|---|
     | `.bak` (SQL Server backup) | Restore it if a database server or container runtime is already running. In a non-interactive run don't start daemons or download images; record a follow-up. Otherwise extract object names and module text with both ASCII and UTF-16LE string scans, say so in the summary, and warn that scanned text may include old, deleted copies of objects. |
     | `.vsd` / `.vsdx` (Visio) | `soffice --headless --convert-to pdf` if LibreOffice exists, then ingest the PDF; otherwise write a stub summary pointing at related docs (string-scanning Visio files yields nothing useful). |
     | Images, scanned PDFs | Note what they show if it matters (screenshots of behavior are evidence); otherwise `skipped-irrelevant`. |
     | Archives (`.zip`) | Unpack to a temp folder and ingest the contents with the same origin. |

5. **Look for meaning in formatting.** Test results, review sheets and tracked documents often record status in **colour, highlight, strikethrough, symbol-font glyphs (check/cross marks), tracked changes or comments**, which conversion drops. For any such `.docx`, run `ingest.py docx-annotations <raw file>` and write a short summary (e.g. which steps passed or failed) as markdown next to the conversion, with a provenance header.

6. **Find near-duplicates.** `ingest.py similar --kb <kb>` groups documents that are mostly the same text (e.g. test cases copied from use cases). In `INDEX.md`, name one representative per family, so later agents read it plus the differences instead of every copy.

7. **Index.** In `INDEX.md`, under a `## Sources` section, list each source (or family), what it covers, its date, and how trustworthy it looks (draft vs approved, old vs current). Old documents often describe intended rather than actual behavior. If `INDEX.md` doesn't exist yet, create it with only that section; kb-bootstrap keeps it.

8. **Commit** the KB.

## Provenance header

Every markdown file the script writes starts with this header (the full KB contract lives in the kb-bootstrap skill). Summaries you write by hand get the same header, with `verified_by` set to you:

```yaml
---
source: doc            # or tracker for issues
ref: sources/raw/<origin>/<file>   # or GH#<n> (<owner/repo>)
captured: YYYY-MM-DD
last_verified: YYYY-MM-DD
verified_by: doc-ingest
confidence: high
---
```

## Secrets policy

- `sources/raw/` holds originals unchanged, so the KB repo must be access-controlled like the code repo.
- Markdown copies are what agents read and quote, so the script redacts likely credentials there. Never copy secrets or personal data from a raw file into any entry you write; reference the source instead.

## Rules

- Never edit files under `sources/raw/`.
- A document's claims are not facts about the system. They are claims to check against the code during reconciliation.
