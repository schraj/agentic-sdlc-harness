#!/usr/bin/env python3
"""Fill one marked block of the brief from a project profile and config values.

Published as a reference; build.sh setup calls it. It was exercised standalone on
brief/brief.md with brief/project.example.md, not inside a run.

usage: fill_brief.py BRIEF PROFILE BLOCK [NAME=VALUE ...]

  BRIEF    the brief, with <!-- BEGIN <BLOCK> --> / <!-- END <BLOCK> --> marker lines
  PROFILE  the project profile: one `## NAME` section per placeholder. The section's body is
           the value of {{NAME}}; it may run over several lines. A first line written in
           italics (`_like this_`) is a note to the person filling the profile and is skipped.
           A section ends at the next `#` or `##` heading or at a `---` rule; text outside
           sections is ignored.
  BLOCK    "CLAUDE.md" or "LAUNCH PROMPT"
  NAME=VALUE  values from config.env; they win over a profile section of the same name.

A value may itself contain placeholders, which are filled in turn. The filled block goes to
stdout. Exit 1, naming them, if any {{PLACEHOLDER}} is left or a block is missing.
Standard library only.
"""
import re
import sys

PLACEHOLDER = re.compile(r"\{\{([A-Z][A-Z0-9_]*)\}\}")


def block(text: str, name: str) -> str:
    lines = text.split("\n")
    try:
        a = lines.index(f"<!-- BEGIN {name} -->")
        b = lines.index(f"<!-- END {name} -->", a)
    except ValueError:
        sys.exit(f"fill_brief: no BEGIN/END {name} block in the brief")
    return "\n".join(lines[a + 1:b]) + "\n"


def profile(text: str) -> dict:
    values, name, body = {}, None, []

    def close():
        if name is None:
            return
        lines = list(body)
        while lines and not lines[0].strip():
            lines.pop(0)
        if lines and re.fullmatch(r"\s*[_*][^_*].*[_*]\s*", lines[0]) and not lines[0].strip().startswith("**"):
            lines.pop(0)                      # the italic note
        values[name] = "\n".join(lines).strip()

    for line in text.split("\n"):
        m = re.fullmatch(r"## +([A-Z][A-Z0-9_]*)\s*", line)
        if m:
            close()
            name, body = m.group(1), []
        elif re.match(r"#{1,2} |---\s*$", line):
            close()                           # any other heading or a rule ends the section
            name, body = None, []
        elif name is not None:
            body.append(line)
    close()
    return values


def fill(text: str, values: dict) -> str:
    for _ in range(5):                        # values may contain placeholders
        new = PLACEHOLDER.sub(lambda m: values.get(m.group(1), m.group(0)), text)
        if new == text:
            break
        text = new
    return text


def main(argv) -> int:
    if len(argv) < 4:
        print(__doc__, file=sys.stderr)
        return 2
    brief, prof, name = argv[1], argv[2], argv[3]
    values = profile(open(prof, encoding="utf-8").read())
    empty = sorted(k for k, v in values.items() if not v)
    for kv in argv[4:]:
        k, _, v = kv.partition("=")
        values[k] = v
    out = fill(block(open(brief, encoding="utf-8").read(), name), values)
    left = sorted(set(PLACEHOLDER.findall(out)))
    if left or empty:
        if left:
            print("fill_brief: unfilled: " + ", ".join(left), file=sys.stderr)
        if empty:
            print("fill_brief: empty profile sections: " + ", ".join(empty), file=sys.stderr)
        return 1
    sys.stdout.write(out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
