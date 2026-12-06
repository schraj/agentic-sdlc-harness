#!/usr/bin/env python3
"""Save a run's two repositories at a gate, and restore them into the empty repositories of a new run.

  snapshot.py save    DIR APP NOTES
  snapshot.py plan    DIR app|notes          print what restore would create, one line per item
  snapshot.py restore DIR APP NOTES --owner LOGIN --agent LOGIN [--comments all|open|none]

A snapshot holds, per repository: a git bundle of every ref; every issue and pull request with its
comments; for open pull requests their reviews and line comments; labels; Actions variables.

Restore pushes branches and tags, then re-creates items in number order so that every number in
the copy means what it meant in the original. Open pull requests are re-created as pull requests.
Closed and merged pull requests are re-created as closed issues with the same number (GitHub cannot
re-create a merged pull request). Not carried over: CI history, timestamps, reactions, branch
protection, secrets.

Each item and comment is written by its original author where that is the operator or the agent's
App; anything else is written by the operator with a line naming the original author.

Reads: `gh` logged in as the operator (GH_TOKEN is removed from the environment for those calls).
Writes as the agent's App use a token from APP_TOKEN_TOOL (`python3 $APP_TOKEN_TOOL token`).
Standard library only.
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

REMOTE = os.environ.get("SNAPSHOT_REMOTE", "https://github.com/")  # where restore pushes; another host, or a folder in tests
PAUSE = float(os.environ.get("SNAPSHOT_PAUSE", "1"))  # seconds between writes (GitHub's secondary limit)


def die(msg):
    sys.exit(f"snapshot: {msg}")


# ---------------------------------------------------------------- gh

_tok = {"value": None, "at": 0.0}


def app_token():
    """A token for the agent's App, minted again every 30 minutes (they last an hour)."""
    if _tok["value"] and time.time() - _tok["at"] < 1800:
        return _tok["value"]
    tool = os.environ.get("APP_TOKEN_TOOL") or die("APP_TOKEN_TOOL is not set; needed to write as the agent's App")
    env = dict(os.environ, AGENTIC_APP_CACHE=tempfile.mkdtemp())
    r = subprocess.run([sys.executable, tool, "token"], capture_output=True, text=True, env=env)
    if r.returncode != 0 or not r.stdout.strip():
        die(f"could not mint an App token: {r.stderr.strip()}")
    _tok.update(value=r.stdout.strip(), at=time.time())
    return _tok["value"]


def gh(args, who="operator", body=None, check=True):
    """Run gh. who: 'operator' (gh's own login) or 'agent' (the App). body: a dict sent as JSON."""
    env = {k: v for k, v in os.environ.items() if k != "GH_TOKEN"}
    if who == "agent":
        env["GH_TOKEN"] = app_token()
    cmd = ["gh"] + args + (["--input", "-"] if body is not None else [])
    for attempt in range(6):
        r = subprocess.run(cmd, capture_output=True, text=True, env=env,
                           input=json.dumps(body) if body is not None else None)
        if r.returncode == 0:
            return r.stdout
        err = (r.stderr + r.stdout).lower()
        if "secondary rate limit" in err or "abuse" in err or "http 429" in err:
            print(f"   GitHub asked to slow down; waiting {60 * (attempt + 1)} s", flush=True)
            time.sleep(60 * (attempt + 1))
            continue
        break
    if check:
        die(f"gh {' '.join(args[:4])} failed: {r.stderr.strip()[:400]}")
    return None


def api_list(path):
    """Every element of a paginated list, in order."""
    out = gh(["api", "--paginate", path, "--jq", ".[]"])
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def write(repo, path, body, who, method="POST"):
    out = gh(["api", "-X", method, f"repos/{repo}/{path}"], who=who, body=body)
    time.sleep(PAUSE)
    return json.loads(out) if out and out.strip() else {}


# ---------------------------------------------------------------- save

def save_repo(repo, d):
    d.mkdir(parents=True, exist_ok=True)
    info = json.loads(gh(["api", f"repos/{repo}"]))
    with tempfile.TemporaryDirectory() as t:
        env = {k: v for k, v in os.environ.items() if k != "GH_TOKEN"}
        r = subprocess.run(["gh", "repo", "clone", repo, f"{t}/m", "--", "--mirror", "--quiet"],
                           capture_output=True, text=True, env=env)
        if r.returncode != 0:
            die(f"cannot clone {repo}: {r.stderr.strip()[:300]}")
        refs = subprocess.run(["git", "-C", f"{t}/m", "for-each-ref", "--format=%(objectname) %(refname)"],
                              capture_output=True, text=True).stdout
        (d / "refs.txt").write_text(refs)
        if refs.strip():
            r = subprocess.run(["git", "-C", f"{t}/m", "bundle", "create", str((d / "repo.bundle").resolve()), "--all"],
                               capture_output=True, text=True)
            if r.returncode != 0:
                die(f"cannot bundle {repo}: {r.stderr.strip()[:300]}")
    items = api_list(f"repos/{repo}/issues?state=all&per_page=100&sort=created&direction=asc")
    comments = api_list(f"repos/{repo}/issues/comments?per_page=100&sort=created&direction=asc")
    pulls = {}
    for it in items:
        if "pull_request" in it and it["state"] == "open":
            n = it["number"]
            pulls[str(n)] = {
                "pull": json.loads(gh(["api", f"repos/{repo}/pulls/{n}"])),
                "reviews": api_list(f"repos/{repo}/pulls/{n}/reviews?per_page=100"),
                "review_comments": api_list(f"repos/{repo}/pulls/{n}/comments?per_page=100"),
            }
    labels = api_list(f"repos/{repo}/labels?per_page=100")
    variables = json.loads(gh(["api", f"repos/{repo}/actions/variables?per_page=100"], check=False) or '{"variables":[]}')
    (d / "items.json").write_text(json.dumps(items))
    (d / "comments.json").write_text(json.dumps(comments))
    (d / "pulls.json").write_text(json.dumps(pulls))
    (d / "labels.json").write_text(json.dumps(labels))
    (d / "variables.json").write_text(json.dumps(variables.get("variables", [])))
    (d / "repo.json").write_text(json.dumps({"full_name": info["full_name"], "default_branch": info["default_branch"]}))
    return {"repo": repo, "items": len(items), "open_pulls": len(pulls), "comments": len(comments),
            "refs": len(refs.splitlines())}


def cmd_save(a):
    d = Path(a.dir)
    meta = {"taken_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "app": save_repo(a.app, d / "app"), "notes": save_repo(a.notes, d / "notes")}
    (d / "meta.json").write_text(json.dumps(meta, indent=2))
    for k in ("app", "notes"):
        m = meta[k]
        print(f"   {k}: {m['refs']} refs, {m['items']} items ({m['open_pulls']} open pull requests), {m['comments']} comments")


# ---------------------------------------------------------------- plan

def branch_names(d):
    refs = (d / "refs.txt").read_text().splitlines() if (d / "refs.txt").exists() else []
    return {r.split(" ", 1)[1][len("refs/heads/"):] for r in refs if " refs/heads/" in r}


def plan(d):
    """The items to create, in number order. Pure: reads the snapshot only.

    Each step is a dict: number, kind ('pull' | 'issue' | 'pull-as-issue' | 'gap'), author, state.
    A gap is a number the original no longer has (a deleted item); a closed placeholder keeps
    the numbering in step.
    """
    items = sorted(json.loads((d / "items.json").read_text()), key=lambda i: i["number"])
    pulls = json.loads((d / "pulls.json").read_text())
    branches = branch_names(d)
    steps, expect = [], 1
    for it in items:
        n = it["number"]
        while expect < n:
            steps.append({"number": expect, "kind": "gap", "author": None, "state": "closed"})
            expect += 1
        kind = "issue"
        if "pull_request" in it:
            p = pulls.get(str(n), {}).get("pull")
            same_repo = bool(p) and (p["head"].get("repo") or {}).get("full_name") == p["base"]["repo"]["full_name"]
            if it["state"] == "open" and same_repo and p["head"]["ref"] in branches:
                kind = "pull"
            else:
                kind = "pull-as-issue"
        steps.append({"number": n, "kind": kind, "author": it["user"]["login"], "state": it["state"]})
        expect = n + 1
    return steps


def cmd_plan(a):
    for s in plan(Path(a.dir) / a.which):
        print(f"{s['number']}\t{s['kind']}\t{s['state']}\t{s['author'] or '-'}")


# ---------------------------------------------------------------- restore

def writer(login, owner, agent):
    """(who, credit): who writes it, and the line that credits an author who is neither."""
    if login == agent:
        return "agent", ""
    if login == owner:
        return "operator", ""
    return "operator", f"_Originally by {login}._\n\n"


def push_refs(d, repo):
    if not (d / "repo.bundle").exists():
        return
    with tempfile.TemporaryDirectory() as t:
        subprocess.run(["git", "clone", "--mirror", "--quiet", str(d / "repo.bundle"), f"{t}/m"], check=True)
        env = {k: v for k, v in os.environ.items() if k != "GH_TOKEN"}
        r = subprocess.run(["git", "-C", f"{t}/m", "-c", "credential.helper=", "-c",
                            "credential.helper=!gh auth git-credential", "push", "--quiet",
                            f"{REMOTE}{repo}.git", "refs/heads/*:refs/heads/*", "refs/tags/*:refs/tags/*"],
                           capture_output=True, text=True, env=env)
        if r.returncode != 0:
            die(f"cannot push to {repo}: {r.stderr.strip()[:400]}\n"
                "(pushing workflow files needs the `workflow` scope: gh auth refresh -s workflow)")
    default = json.loads((d / "repo.json").read_text())["default_branch"]
    gh(["api", "-X", "PATCH", f"repos/{repo}", "-f", f"default_branch={default}", "--silent"], check=False)


def restore_repo(d, repo, owner, agent, comments_mode):
    if json.loads(gh(["api", f"repos/{repo}/issues?state=all&per_page=1"])):
        die(f"{repo} already has items; restore needs an empty repository so that numbers match")
    src = json.loads((d / "repo.json").read_text())["full_name"]
    push_refs(d, repo)
    for lb in json.loads((d / "labels.json").read_text()):
        gh(["label", "create", lb["name"], "-R", repo, "--force", "--color", lb["color"],
            "--description", lb.get("description") or ""], check=False)
    for v in json.loads((d / "variables.json").read_text()):
        gh(["variable", "set", v["name"], "-R", repo, "-b", v["value"]], check=False)

    items = {i["number"]: i for i in json.loads((d / "items.json").read_text())}
    pulls = json.loads((d / "pulls.json").read_text())
    by_item = {}
    for c in json.loads((d / "comments.json").read_text()):
        by_item.setdefault(int(c["issue_url"].rsplit("/", 1)[1]), []).append(c)
    steps = plan(d)
    print(f"   {repo}: {len(steps)} items to create", flush=True)
    for s in steps:
        n = s["number"]
        if s["kind"] == "gap":
            made = write(repo, "issues", {"title": f"(number {n} was not in use in {src})"}, "operator")
            write(repo, f"issues/{made['number']}", {"state": "closed", "state_reason": "not_planned"}, "operator", "PATCH")
        else:
            it = items[n]
            who, credit = writer(it["user"]["login"], owner, agent)
            body = credit + (it.get("body") or "")
            labels = [lb["name"] for lb in it.get("labels", [])]
            assignees = [u["login"] for u in it.get("assignees", []) if u["login"] == owner]
            made = None
            if s["kind"] == "pull":
                p = pulls[str(n)]["pull"]
                out = gh(["api", "-X", "POST", f"repos/{repo}/pulls"], who=who, check=False,
                         body={"title": it["title"], "body": body, "head": p["head"]["ref"],
                               "base": p["base"]["ref"], "draft": bool(p.get("draft"))})
                time.sleep(PAUSE)
                if out:
                    made = json.loads(out)
                    if labels or assignees:
                        write(repo, f"issues/{made['number']}", {"labels": labels, "assignees": assignees}, "operator", "PATCH")
                else:
                    print(f"   #{n}: could not re-create the pull request; made an item instead", flush=True)
            if made is None:
                title = it["title"]
                if "pull_request" in it:
                    merged = bool((it.get("pull_request") or {}).get("merged_at"))
                    title = f"[pull request #{n} of {src}, {'merged' if merged else it['state']}] {title}"
                    body = (f"_This number was pull request #{n} in `{src}`. Its commits are in this repository's "
                            f"history; the pull request itself could not be copied._\n\n") + body
                made = write(repo, "issues", {"title": title, "body": body, "labels": labels, "assignees": assignees}, who)
                if it["state"] == "closed":
                    write(repo, f"issues/{made['number']}",
                          {"state": "closed", "state_reason": it.get("state_reason") or "completed"}, "operator", "PATCH")
        if made["number"] != n:
            die(f"numbers are out of step in {repo}: made #{made['number']}, expected #{n}. Start again with empty repositories")
        if s["kind"] == "gap" or comments_mode == "none" or (comments_mode == "open" and s["state"] != "open"):
            continue
        for c in by_item.get(n, []):
            who, credit = writer(c["user"]["login"], owner, agent)
            write(repo, f"issues/{n}/comments", {"body": credit + (c.get("body") or "")}, who)
        if s["kind"] == "pull":
            restore_reviews(repo, n, pulls[str(n)], owner, agent)
    return len(steps)


def restore_reviews(repo, n, saved, owner, agent):
    """Reviews on an open pull request, each with its line comments. A comment whose line no longer
    exists in the diff is folded into the review's text."""
    by_review = {}
    for c in saved["review_comments"]:
        by_review.setdefault(c.get("pull_request_review_id"), []).append(c)
    for rv in saved["reviews"]:
        state = rv.get("state")
        event = {"APPROVED": "APPROVE", "CHANGES_REQUESTED": "REQUEST_CHANGES"}.get(state, "COMMENT")
        who, credit = writer(rv["user"]["login"], owner, agent)
        body, inline = credit + (rv.get("body") or ""), []
        for c in by_review.get(rv["id"], []):
            if c.get("in_reply_to_id"):
                body += f"\n\n(reply on `{c['path']}`) {c['body']}"
            elif c.get("line"):
                inline.append({"path": c["path"], "line": c["line"], "side": c.get("side") or "RIGHT", "body": c["body"]})
            else:
                body += f"\n\n(on `{c['path']}`, a line no longer in the diff) {c['body']}"
        if event == "COMMENT" and not body.strip() and not inline:
            continue
        payload = {"event": event, "body": body or ("(no text)" if event != "APPROVE" else ""), "comments": inline}
        out = gh(["api", "-X", "POST", f"repos/{repo}/pulls/{n}/reviews"], who=who, body=payload, check=False)
        if out is None and inline:   # a line GitHub will not accept: keep the words, lose the position
            payload["body"] += "".join(f"\n\n(on `{c['path']}` line {c['line']}) {c['body']}" for c in inline)
            payload["comments"] = []
            out = gh(["api", "-X", "POST", f"repos/{repo}/pulls/{n}/reviews"], who=who, body=payload, check=False)
        if out is None:
            print(f"   #{n}: could not re-create a review by {rv['user']['login']} ({state})", flush=True)
        time.sleep(PAUSE)


def cmd_restore(a):
    d = Path(a.dir)
    (d / "meta.json").exists() or die(f"{d} is not a snapshot (no meta.json)")
    for which, repo in (("app", a.app), ("notes", a.notes)):
        restore_repo(d / which, repo, a.owner, a.agent, a.comments)
    print("   restored")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("save"); s.add_argument("dir"); s.add_argument("app"); s.add_argument("notes"); s.set_defaults(f=cmd_save)
    s = sub.add_parser("plan"); s.add_argument("dir"); s.add_argument("which", choices=["app", "notes"]); s.set_defaults(f=cmd_plan)
    s = sub.add_parser("restore"); s.add_argument("dir"); s.add_argument("app"); s.add_argument("notes")
    s.add_argument("--owner", required=True); s.add_argument("--agent", required=True)
    s.add_argument("--comments", choices=["all", "open", "none"], default="all"); s.set_defaults(f=cmd_restore)
    a = ap.parse_args()
    a.f(a)


if __name__ == "__main__":
    main()
