import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("snapshot", ROOT / "operator" / "snapshot.py")
snapshot = importlib.util.module_from_spec(spec)
spec.loader.exec_module(snapshot)


def item(n, state="open", login="agent[bot]", pull=False):
    d = {"number": n, "state": state, "user": {"login": login}, "title": f"t{n}", "body": "", "labels": []}
    if pull:
        d["pull_request"] = {"merged_at": None}
    return d


def make(tmp, items, pulls=None, branches=("main",)):
    (tmp / "items.json").write_text(json.dumps(items))
    (tmp / "pulls.json").write_text(json.dumps(pulls or {}))
    (tmp / "refs.txt").write_text("".join(f"abc refs/heads/{b}\n" for b in branches))
    return tmp


def pull(head, same_repo=True):
    return {"pull": {"head": {"ref": head, "repo": {"full_name": "o/r" if same_repo else "x/fork"}},
                     "base": {"ref": "main", "repo": {"full_name": "o/r"}}}, "reviews": [], "review_comments": []}


def test_plan_keeps_numbers_in_step_over_a_gap(tmp_path):
    steps = snapshot.plan(make(tmp_path, [item(1), item(4, "closed")]))
    assert [(s["number"], s["kind"]) for s in steps] == [(1, "issue"), (2, "gap"), (3, "gap"), (4, "issue")]


def test_open_pull_with_its_branch_is_a_pull(tmp_path):
    d = make(tmp_path, [item(1, pull=True)], {"1": pull("feat")}, branches=("main", "feat"))
    assert snapshot.plan(d)[0]["kind"] == "pull"


def test_closed_pull_becomes_an_item(tmp_path):
    assert snapshot.plan(make(tmp_path, [item(1, "closed", pull=True)]))[0]["kind"] == "pull-as-issue"


def test_open_pull_without_its_branch_or_from_a_fork_becomes_an_item(tmp_path):
    d = make(tmp_path, [item(1, pull=True), item(2, pull=True)],
             {"1": pull("gone"), "2": pull("main", same_repo=False)})
    assert [s["kind"] for s in snapshot.plan(d)] == ["pull-as-issue", "pull-as-issue"]


def test_writer_keeps_the_author_or_credits_them():
    assert snapshot.writer("agent[bot]", "owner", "agent[bot]") == ("agent", "")
    assert snapshot.writer("owner", "owner", "agent[bot]") == ("operator", "")
    who, credit = snapshot.writer("github-actions[bot]", "owner", "agent[bot]")
    assert who == "operator" and "github-actions[bot]" in credit
