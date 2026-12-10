#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = ["pyyaml>=6"]
# ///
"""Every entry of e2e/parity-exceptions.yaml (`exceptions:`) and of e2e/pending-allowed.yaml (`pending:`, the tests
allowed to wait in e2e/pending/) must be approved by the reviewer, not by its author: its `approval` URL must name a
pull-request review in this repository (GITHUB_REPOSITORY) that exists, is APPROVED, and is by a login in
REVIEWER_LOGINS (never AGENT_LOGINS). The approval must be of this entry, not of something else:
  - the reviewed commit carries the entry as it is now: at the review's commit the file has an entry with the same
    fields (exceptions: test, kind, difference, reason; pending: test, reason); only `approval` may be added after
    the review;
  - the reviewed pull request adds or changes the entry: it changes the file, and the file at the pull request's
    base has no entry with those fields. A corrected entry is a changed entry: it needs the reviewer's approval of
    the pull request that corrects it, and its `approval` then names that review.
Entries are compared as YAML reads them, never as text, so how a value is quoted or laid out does not matter.

  GH_TOKEN=… GITHUB_REPOSITORY=owner/repo REVIEWER_LOGINS=login[,login] \
    uv run ci/check-exception-approvals.py [e2e/parity-exceptions.yaml] [e2e/pending-allowed.yaml]
Run it from the repository root and name each file by its path from there (a leading `./` is dropped): GitHub is
asked for the file by that path.
GH_API_FIXTURE=<file.json> answers the GitHub API from a file ({"<api path>": <response>, …}); the tests use it.
"""
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

# The list each file holds, and the fields that must be as the reviewer saw them.
FIELDS = {"exceptions": ("test", "kind", "difference", "reason"), "pending": ("test", "reason")}


def gh(path: str):
    fixture = os.environ.get("GH_API_FIXTURE")
    if fixture:
        answers = json.loads(Path(fixture).read_text(encoding="utf-8"))
        return (answers[path], "") if path in answers else (None, "HTTP 404: Not Found (fixture)")
    r = subprocess.run(["gh", "api", path], capture_output=True, text=True)
    return (json.loads(r.stdout), "") if r.returncode == 0 else (None, r.stderr.strip())


def entries_at(owner: str, repo: str, path: str, ref: str, key: str):
    """(the file's entries at a commit, why they could not be read). A file that is not there has no entries."""
    blob, err = gh(f"repos/{owner}/{repo}/contents/{path}?ref={ref}")
    if blob is None:
        return ([], "") if "404" in err else (None, err)
    try:
        doc = yaml.safe_load(base64.b64decode(blob["content"]).decode("utf-8")) or {}
    except (yaml.YAMLError, KeyError, ValueError, UnicodeDecodeError) as e:
        return None, f"not readable as YAML: {e}"
    found = doc.get(key) if isinstance(doc, dict) else None
    return [e for e in (found or []) if isinstance(e, dict)], ""


def holds(entries: list, ex: dict, key: str) -> bool:
    return any(all(e.get(k) == ex.get(k) for k in FIELDS[key]) for e in entries)


def tied(ex: dict, owner: str, repo: str, pr: str, review: dict, path: str, key: str) -> str:
    """Why the review is not an approval of this entry ("" when it is)."""
    files, err = gh(f"repos/{owner}/{repo}/pulls/{pr}/files?per_page=100")
    if files is None:
        return f"the files of pull request #{pr} could not be read ({err})"
    if not any(f.get("filename") == path for f in files):
        return f"pull request #{pr} does not change {path}"
    commit = review.get("commit_id")
    blob, err = gh(f"repos/{owner}/{repo}/contents/{path}?ref={commit}")
    if blob is None:
        return f"{path} could not be read at the reviewed commit ({err})"
    then, err = entries_at(owner, repo, path, commit, key)
    if then is None:
        return f"{path} could not be read at the reviewed commit ({err})"
    if not holds(then, ex, key):
        return f"the reviewed commit has no entry with this {', '.join(FIELDS[key])}"
    pull, err = gh(f"repos/{owner}/{repo}/pulls/{pr}")
    base = ((pull or {}).get("base") or {}).get("sha")
    if not base:
        return f"the base of pull request #{pr} could not be read ({err or 'no base commit'})"
    before, err = entries_at(owner, repo, path, base, key)
    if before is None:
        return f"{path} could not be read at the base of pull request #{pr} ({err})"
    if holds(before, ex, key):
        return f"pull request #{pr} does not add or change this entry: its base already holds it"
    return ""

URL = re.compile(r"^https://github\.com/([\w.-]+)/([\w.-]+)/pull/(\d+)#pullrequestreview-(\d+)$")


def check(rel: str, this_repo: str, reviewers: set[str]) -> tuple[int, int]:
    """(entries, entries not approved) for one file. A missing file has no entries (the comparison then allows nothing
    that file would allow)."""
    rel = Path(rel).as_posix()   # `./e2e/x.yaml` and `e2e/x.yaml` are the same file to GitHub
    if not Path(rel).is_file():
        print(f"{rel}: absent; no entries to check")
        return 0, 0
    doc = yaml.safe_load(Path(rel).read_text(encoding="utf-8")) or {}
    keys = [k for k in FIELDS if k in doc]
    if len(keys) > 1:
        print(f"error: {rel}: holds both {' and '.join(keys)}; a file holds one list")
        return 1, 1
    key = keys[0] if keys else "exceptions"
    entries = doc.get(key) or []
    if entries and not reviewers:
        print(f"error: {rel}: REVIEWER_LOGINS is empty; no approval can be accepted")
        return len(entries), len(entries)
    bad = 0
    for ex in entries:
        test, url = ex.get("test"), str(ex.get("approval") or "")
        m = URL.match(url)
        if not m:
            print(f"error: {test}: approval is not a pull-request review URL: {url!r}")
            bad += 1
            continue
        owner, repo, pr, rid = m.groups()
        if f"{owner}/{repo}".lower() != this_repo.lower():
            print(f"error: {test}: approval {url} is a review in {owner}/{repo}, not in this repository ({this_repo})")
            bad += 1
            continue
        review, err = gh(f"repos/{owner}/{repo}/pulls/{pr}/reviews/{rid}")
        if review is None:
            print(f"error: {test}: review {url} not found ({err})")
            bad += 1
            continue
        who, state = review.get("user", {}).get("login"), review.get("state")
        if who not in reviewers or state != "APPROVED":
            print(f"error: {test}: review {url} is {state} by {who}; it must be APPROVED by one of {sorted(reviewers)}")
            bad += 1
            continue
        why = tied(ex, owner, repo, pr, review, rel, key)
        if why:
            print(f"error: {test}: review {url} is not an approval of this entry: {why}")
            bad += 1
    print(f"{rel}: {len(entries) - bad} of {len(entries)} {key} entries approved by the reviewer")
    return len(entries), bad


def main() -> int:
    files = sys.argv[1:] or ["e2e/parity-exceptions.yaml"]
    reviewers = {s.strip() for s in os.environ.get("REVIEWER_LOGINS", "").split(",") if s.strip()}
    this_repo = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", this_repo):
        print("error: GITHUB_REPOSITORY is not set to owner/repository; no approval can be accepted")
        return 1
    bad = sum(check(rel, this_repo, reviewers)[1] for rel in files)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
