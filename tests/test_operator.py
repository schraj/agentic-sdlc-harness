"""The Python embedded in the operator scripts, run on written inputs.

The scripts themselves drive real runs (sudo, GitHub, Docker) and are not run here. Each embedded
program is cut out of its script and run as the script runs it.
"""
import json
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "operator" / "build.sh"
CLOSING = ROOT / "operator" / "closing-review.sh"


def embedded(script, function):
    """The body of the first `<<'PY'` here-document inside FUNCTION() in SCRIPT."""
    m = re.search(function + r"\(\) \{.*?<<'PY'\n(.*?)\nPY\n", script.read_text(), re.S)
    assert m, f"no embedded Python in {function}() of {script.name}"
    return m.group(1)


def bash(command, sub=None):
    return {"type": "assistant", "parent_tool_use_id": sub,
            "message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": command}}]}}


def reviewer_uses(tmp_path, events):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "session-01.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events) + "not json\n")
    r = subprocess.run([sys.executable, "-I", "-", str(logs)], input=embedded(BUILD, "reviewer_uses"),
                       capture_output=True, text=True, check=True)
    return [int(x) for x in r.stdout.split()]


# A prompt file written by the main session that quotes the command in backticks (the case that
# counted 12 uses where there were none).
PROMPT_FILE = ("cat > /tmp/review-prompt.md <<'EOF'\nYou are the reviewer.\n"
               "Post your review with `gh-reviewer pr review 12 --approve -b ...`.\nEOF")

MAIN_SESSION = {
    "here-document quoting it in backticks": (PROMPT_FILE, 0),
    "unquoted here-document, indented terminator":
        ("cat > p.md <<-EOF\n\t`gh-reviewer api user`\n\tEOF", 0),
    "which": ("which gh-reviewer", 0),
    "a word in an argument": ("echo 'the reviewer uses gh-reviewer'", 0),
    "a review": ("gh-reviewer pr review 3 --approve -b ok", 1),
    "after cd": ("cd app && gh-reviewer api repos/o/r/pulls", 1),
    "command substitution": ('who=$(gh-reviewer api user --jq .login)', 1),
    "full path": ("/opt/arm/bin/gh-reviewer pr view 3", 1),
    "after a here-document": (PROMPT_FILE + "\ngh-reviewer pr review 12 --approve", 1),
    "a here-document fed to bash": ("bash <<'EOF'\ngh-reviewer pr review 5 --approve\nEOF", 1),
    "a here-document fed to sh -s, after cd": ("cd app && sh -s <<EOF\n  gh-reviewer pr review 5 --approve\nEOF", 1),
    "a here-document piped to zsh": ("cat <<'EOF' | zsh\ngh-reviewer pr review 5 --approve\nEOF", 1),
    "a -c string": ("sh -c 'gh-reviewer pr review 5 --approve'", 1),
    "a -c string with options": ('bash -e -c "cd app; gh-reviewer api user"', 1),
    "a shift, then a command": ("n=3; echo $((1 << n))\ngh-reviewer pr review 5 --approve", 1),
    "a shift in a test": ("(( x = 1<<2 ))\ngh-reviewer api user", 1),
    "a here-document fed to cat, still not run": ("bash -c true; cat > p.md <<'EOF'\n`gh-reviewer pr review 5`\nEOF", 0),
    "a -c string that only names it": ("sh -c 'echo gh-reviewer'", 0),
}


@pytest.mark.parametrize("name", list(MAIN_SESSION))
def test_reviewer_uses_counts_commands_not_text(tmp_path, name):
    command, want = MAIN_SESSION[name]
    assert reviewer_uses(tmp_path, [bash(command)])[0] == want


def test_a_subagents_call_is_not_the_main_sessions(tmp_path):
    counts = reviewer_uses(tmp_path, [bash("gh-reviewer pr review 3 --approve -b ok", sub="toolu_01")])
    assert counts[0] == 0


def test_cross_check_counts_the_subagents_reviews(tmp_path):
    events = [bash("gh-reviewer pr review 3 --approve -b ok", sub="toolu_01"),
              bash("cd app && gh-reviewer pr review 4 --request-changes -b no", sub="toolu_02"),
              bash("gh-reviewer pr view 4", sub="toolu_02"),
              bash("cat > p.md <<'EOF'\n`gh-reviewer pr review 5`\nEOF", sub="toolu_03"),
              bash("gh-reviewer pr review 6 --comment -b x")]
    assert reviewer_uses(tmp_path, events) == [1, 2]


def busy_ports(tmp_path):
    return subprocess.run([sys.executable, "-I", "-", str(tmp_path)], input=embedded(CLOSING, "busy_ports"),
                          capture_output=True, text=True)


def test_ports_check_refuses_a_published_port_that_is_listening(tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        (tmp_path / "compose.yml").write_text(
            "services:\n  db:\n    image: x\n    ports:\n"
            f'      - "127.0.0.1:{port}:5432"\n      - "9"\n'
            "  web:\n    ports:\n      - target: 80\n        published: \"${WEB_PORT:-1}\"\n")
        r = busy_ports(tmp_path)
    assert r.returncode == 1
    assert str(port) in r.stdout


def test_ports_check_passes_when_nothing_listens(tmp_path):
    with socket.socket() as s:   # a port that was free a moment ago
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    sub = tmp_path / "infra"
    sub.mkdir()
    (sub / "docker-compose.yaml").write_text(f"services:\n  db:\n    ports: ['{port}:5432']\n")
    r = busy_ports(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    assert str(port) in r.stdout


def test_ports_check_reads_an_ipv6_host_and_names_a_port_it_cannot_read(tmp_path):
    with socket.socket(socket.AF_INET6) as s:
        s.bind(("::1", 0))
        s.listen()
        port = s.getsockname()[1]
        (tmp_path / "docker-compose.yml").write_text(
            "services:\n  web:\n    ports:\n"
            f'      - "[::1]:{port}:90"\n      - "${{DB_PORT}}:1433"\n      - "8443:443"\n'
            "  api:\n    ports:\n      - target: 80\n        published: \"$API_PORT\"\n")
        r = busy_ports(tmp_path)
    assert r.returncode == 1 and f"already in use: {port}" in r.stdout, r.stdout + r.stderr
    assert "8443" in r.stdout
    assert 'warning: the host port of "${DB_PORT}:1433"' in r.stdout and "no default" in r.stdout, r.stdout
    assert 'warning: the host port of "published: $API_PORT"' in r.stdout, r.stdout
