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
    # Cases of an independent re-check: a shell reached with more options or prefixes, and a << that opens nothing.
    "bash -lc": ("bash -lc 'gh-reviewer api user'", 1),
    "bash --norc -c": ("bash --norc -c 'gh-reviewer api user'", 1),
    "bash -o pipefail -c": ("bash -o pipefail -c 'gh-reviewer api user'", 1),
    "a -c string in $'…'": ("bash -c $'gh-reviewer api user'", 1),
    "a -c word": ("sh -c gh-reviewer", 1),
    "sudo -u a user, a here-document to bash": ("sudo -u arm bash <<EOF\ngh-reviewer api user\nEOF", 1),
    "env NAME=value, a here-document to bash": ("env X=1 bash <<EOF\ngh-reviewer api user\nEOF", 1),
    "NAME=value, a here-document to bash": ("X=1 bash <<EOF\ngh-reviewer api user\nEOF", 1),
    "NAME=value before the command": ("GH_TOKEN=x gh-reviewer api user", 1),
    "sudo before the command": ("sudo gh-reviewer api user", 1),
    "after then": ("if true; then gh-reviewer api user; fi", 1),
    "dash": ("dash <<EOF\ngh-reviewer api user\nEOF", 1),
    "ksh": ("ksh <<EOF\ngh-reviewer api user\nEOF", 1),
    "a here-string to bash": ("bash <<< 'gh-reviewer api user'", 1),
    "echo piped to bash": ("echo 'gh-reviewer api user' | bash", 1),
    "printf piped to sh, after cd": ("cd x && printf '%s\\n' \"gh-reviewer api user\" | sh", 1),
    "<< in a quoted string": ("echo 'a <<EOF'\ngh-reviewer api user", 1),
    "<< in a double-quoted string": ('echo "a <<EOF"\ngh-reviewer api user', 1),
    "<< in a comment": ("true # see <<EOF\ngh-reviewer api user", 1),
    "let with a shift": ("let x=1<<n\ngh-reviewer api user\necho n", 1),
    "let with a quoted shift": ("let 'x = 1 << EOF'\ngh-reviewer api user", 1),
    "arithmetic nested two deep": ("(( y = (a<<b) + (c<<(d+(e))) ))\ngh-reviewer api user", 1),
    "$(( )) nested two deep": ("echo $(( (a<<b) + (c<<(d+(e))) ))\ngh-reviewer api user", 1),
    "two here-documents, the shell's second": ("cat <<A; bash <<B\ntext gh-reviewer\nA\ngh-reviewer api user\nB", 1),
    "two here-documents, the shell's first": ("bash <<A; cat <<B\necho hi\nA\ngh-reviewer api user\nB", 0),
    "a here-document to cat, a path with sh in it": ("cat > /tmp/x.sh <<'EOF'\ngh-reviewer pr review 5\nEOF", 0),
    "a here-document piped to grep for sh": ("cat <<'EOF' | grep -c sh\ngh-reviewer is the reviewer's tool\nEOF", 0),
    "a prompt piped to claude": ("cat <<'EOF' | claude -p\nPost with:\ngh-reviewer pr review 5 --approve\nEOF", 0),
    "a commit message": ("git commit -F - <<'EOF'\ngh-reviewer usage documented\nEOF", 0),
    "a here-document, tee, then bash": ("cat <<'EOF' | tee x | bash\ngh-reviewer api user\nEOF", 1),
    "echo that only names it, to a file": ("echo 'gh-reviewer api user' > notes.txt", 0),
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


def test_ports_check_skips_an_entry_only_for_a_variable_in_its_host_port(tmp_path):
    """Cases of an independent re-check: a variable in the host address or the container port leaves the host port to
    be checked; only a host port with no default is skipped, and the warning says so."""
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        for entry in (f'"${{BIND}}:{port}:80"', f'"{port}:${{CP}}"', f'"${{BIND:-127.0.0.1}}:{port}:80"',
                      f'"${{P:-${{Q:-{port}}}}}:80"', f'"${{P-{port}}}:80"'):
            (tmp_path / "compose.yml").write_text(f"services:\n  w:\n    ports:\n      - {entry}\n")
            r = busy_ports(tmp_path)
            assert r.returncode == 1 and f"already in use: {port}" in r.stdout and "warning" not in r.stdout, (entry, r.stdout)
    (tmp_path / "compose.yml").write_text('services:\n  w:\n    ports:\n      - "${P}:80"\n      - "${P3?err}:82"\n'
                                          '      - "127.0.0.1:${P4:?err}:83"\n      - "${BIND}:9:${CP}"\n')
    r = busy_ports(tmp_path)
    warned = [l for l in r.stdout.splitlines() if "warning" in l]
    assert len(warned) == 3 and all("host port of" in l and "variable with no default" in l for l in warned), r.stdout
    assert "ports the application publishes: 9\n" in r.stdout, r.stdout                 # the fourth is read
