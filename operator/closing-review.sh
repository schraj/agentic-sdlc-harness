#!/usr/bin/env bash
# Published as a reference from a working setup. It has NOT been run from this repository as-is:
# machine- and target-specific values were moved into config.env (see config.env.example) for
# publication.
#
# Operator side. Closing reviews of a run's application by sessions that built nothing.
#
#   ./closing-review.sh RUN            run the reviews on a clean clone, then file the findings
#   ./closing-review.sh RUN --no-file  run the reviews, write the findings, file nothing (look first)
#   ./closing-review.sh RUN --file     file the findings of reviews already run
#   DRY=1 ./closing-review.sh RUN ...  print what would be run and filed
#
# Called by build.sh at the WAITING-FOR-CLOSING-REVIEW gate (with AUTO=1), or by hand.
#
# Two reviews, each in its own folder under RUN/closing-review/, neither seeing the other's output:
#   review-claude       the whole-application review, Claude (REVIEW_MODEL)
#   adversarial-claude  starts the application from its README and tries to break it
# With SECOND_REVIEWER=yes in config.env, two more from a second model family (off by default):
#   review-astra        the same review, GPT-6.2 Astra through Codex
#   adversarial-astra   the same aim by reading only (the Codex sandbox does not run the servers)
#
# Each writes review.md and findings.json. The findings before the fix round are the run's result
# and are kept in RUN/closing-review/findings-before-fix.tsv whatever the builder later fixes.
#
# NOT PUBLISHED: the reviewers' rubric and the reviewers' prompts. They are withheld so that agents
# in future runs cannot read how their work is reviewed. This script reads them from REVIEW_DIR
# (config.env); write your own:
#   $REVIEW_DIR/rubric.md               given to the two whole-application reviewers
#   $REVIEW_DIR/prompt-review.md        prompt of the two whole-application reviewers
#   $REVIEW_DIR/prompt-adversarial.md   prompt of the adversarial reviewer that can run the application
#   $REVIEW_DIR/prompt-adversarial-reading.md   prompt of the adversarial reviewer that only reads
# Whatever the prompts say, each must have its reviewer write ./review.md and ./findings.json: a
# JSON array of objects with the keys that collect() below reads.
#
# What goes to the second model's provider: the new application's repository only. The clone is
# checked for legacy source before any Codex call.
#
# Before the reviews start, the run's containers are stopped (build.sh stop-containers), and the
# script refuses to start while a port that a compose file of the application publishes is in use:
# a reviewer that starts the application must reach its own copy, not the builder's.
#
# Limits of this version: the reviewers run as the operator's user, so the rule that they read
# nothing outside their folder is an instruction, not a wall.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN="${1:?usage: closing-review.sh RUN [--no-file|--file]}"; MODE="${2:-}"
DRY="${DRY:-}"
. "$HERE/config.env"
APP_NAME="$RUN-app"   # build.sh's default; run.env overrides it for a continuation run
OPS="$HERE/$RUN"; if [ -f "$OPS/run.env" ]; then . "$OPS/run.env"; fi
: "${OWNER:?OWNER not set}" "${APP_NAME:?APP_NAME not set}"
APP="$OWNER/$APP_NAME"
OUT="$OPS/closing-review"
REVIEW_MODEL="${REVIEW_MODEL:-claude-fable-5-2}"
ASTRA_MODEL="${ASTRA_MODEL:-gpt-6.2-astra}"
SECOND_REVIEWER="${SECOND_REVIEWER:-no}"   # yes: also run the two Astra reviews
now() { date -u +%FT%TZ; }
ghu() { env -u GH_TOKEN gh "$@"; }

# (reviewers' prompts withheld: see the header)
: "${REVIEW_DIR:?REVIEW_DIR not set}"
for f in rubric.md prompt-review.md prompt-adversarial.md prompt-adversarial-reading.md; do
  [ -s "$REVIEW_DIR/$f" ] || { echo "closing-review: missing $REVIEW_DIR/$f (not published; write your own)" >&2; exit 1; }
done

run_claude() { # DIR ; prompt in DIR/prompt.txt
  ( cd "$1" && env -u CLAUDECODE -u CLAUDE_CODE_ENTRYPOINT claude -p --model "$REVIEW_MODEL" \
      --allowedTools "Read,Write,Edit,Glob,Grep,Bash,Agent" --disallowedTools "WebFetch,WebSearch" \
      --output-format stream-json --verbose < prompt.txt > session.jsonl 2> stderr.txt ) || true
}
run_astra() { # DIR ; a run that leaves no review marks it unavailable, with the reason
  local d="$1" try why           # ASTRA_RETRY=1 restores one retry, 70 minutes after a usage limit
  for try in 1 ${ASTRA_RETRY:+2}; do
    ( cd "$d" && codex exec -m "$ASTRA_MODEL" -c model_reasoning_effort="high" -s workspace-write \
        --skip-git-repo-check --json -o last-message.txt "$(cat prompt.txt)" < /dev/null > "events-$try.jsonl" 2> "stderr-$try.txt" ) || true
    [ -s "$d/review.md" ] && return 0
    if grep -q 'usage limit' "$d/events-$try.jsonl" 2>/dev/null; then
      why="usage limit"
      [ "$try" = 1 ] && [ -n "${ASTRA_RETRY:-}" ] && { echo "$(now)  Astra hit its usage limit in $d; one retry in 70 minutes"; sleep 4200; continue; }
    else
      # Codex sometimes cannot write its files; its last message then holds the review. A short
      # last message is a refusal or an error, not a review.
      if [ "$(wc -c < "$d/last-message.txt" 2>/dev/null || echo 0)" -gt 1500 ]; then cp "$d/last-message.txt" "$d/review.md"; return 0; fi
      why=$( { grep -h -i -E '"(message|error)"' "$d/events-$try.jsonl" | tail -1; tail -1 "$d/stderr-$try.txt"; cat "$d/last-message.txt"; } 2>/dev/null | tr '\n\t' '  ' | cut -c1-240)
      why="no review written: ${why:-no output}"
    fi
    break
  done
  echo "second reviewer unavailable: $why" > "$d/UNAVAILABLE"
  echo "$(now)  $(basename "$d") unavailable: $why"
}

busy_ports() { # CLONE ; exits 1, naming them, if a port the application's compose files publish is in use
  python3 -I - "$1" <<'PY'
import os, re, socket, sys
root = sys.argv[1]
NAMES = re.compile(r"^(docker-)?compose(\.[\w.-]+)?\.ya?ml$")
UNREAD = []                                            # entries whose host port is a variable with no default
def host_ports(spec, entry=None):
    """The host ports of one `ports:` entry: "8080:80", "127.0.0.1:5432:5432", "[::1]:9090:90", "${P:-3000}:3000",
    "8000-8001:80". A variable takes its default (${P:-3000}, ${P-3000}, nested). A variable with no default in the
    host port cannot be read here: the entry is kept to be named, not skipped; one in the host address or the container
    port leaves the host port to be read."""
    raw = spec.strip().strip("'\"")
    spec = raw.replace("$$", "\0")                    # $$ is a literal $, not a variable
    while (done := re.sub(r"\$\{\w+:?-([^${}]*)\}", r"\1", spec)) != spec: spec = done
    spec = re.sub(r"\$\{[^{}]*\}|\$\w+", "$", spec)    # a variable with no default, as one mark with no colon
    spec = spec.split("/")[0]
    v6 = re.match(r"\[[^\]]*\]:(.*)$", spec)              # an IPv6 host address in brackets
    if v6: spec = v6.group(1)
    parts = spec.rsplit(":", 2) if spec.count(":") <= 2 else [spec]
    if len(parts) < 2: return []                       # a container port only: Docker picks the host port
    if "$" in parts[-2]:
        UNREAD.append(entry or raw); return []
    m = re.fullmatch(r"(\d+)(?:-(\d+))?", parts[-2])
    if not m: return []
    lo = int(m.group(1)); hi = int(m.group(2) or lo)
    return list(range(lo, hi + 1))
ports = set()
for d, dirs, files in os.walk(root):
    dirs[:] = [x for x in dirs if x not in (".git", "node_modules")]
    for f in files:
        if not NAMES.match(f): continue
        block = None
        for line in open(os.path.join(d, f), errors="replace"):
            text = line.split(" #")[0].rstrip()
            if not text.strip(): continue
            indent = len(text) - len(text.lstrip())
            m = re.match(r"\s*ports:\s*(.*)$", text)
            if m:
                block = indent
                if m.group(1).startswith("["):          # ports: ["8080:80", ...]
                    for item in re.findall(r"'[^']*'|\"[^\"]*\"|[^,\s\[\]][^,\]]*", m.group(1)[1:]): ports.update(host_ports(item))
                    block = None
                continue
            if block is None: continue
            if indent < block or (indent == block and not text.lstrip().startswith("-")): block = None; continue
            m = re.match(r"\s*(?:-\s*)?published:\s*(.+)$", text)    # the long form: - target: 80 / published: 8080
            if m:
                value = m.group(1).strip().strip("'\"")
                ports.update(host_ports(value + ":0", f"published: {value}")); continue
            m = re.match(r"\s*-\s*(.+)$", text)
            if m and not re.match(r"[\w-]+:\s", m.group(1)): ports.update(host_ports(m.group(1)))
def listening(port):
    for host in ("127.0.0.1", "::1"):
        try:
            with socket.create_connection((host, port), timeout=1): return True
        except OSError: pass
    return False
busy = sorted(p for p in ports if listening(p))
print("   ports the application publishes: " + (" ".join(map(str, sorted(ports))) or "none found"))
for entry in UNREAD:
    print(f'   warning: the host port of "{entry}" is a variable with no default, so it is not checked: check it by hand')
if busy:
    print("   already in use: " + " ".join(map(str, busy)))
    sys.exit(1)
PY
}

do_reviews() {
  [ ! -e "$OUT/started.txt" ] || { echo "closing-review: $OUT exists; reviews were already run (use --file, or move the folder away)" >&2; exit 1; }
  local -a reviews=(review-claude adversarial-claude)
  [ "$SECOND_REVIEWER" != yes ] || reviews+=(review-astra adversarial-astra)
  if [ -n "$DRY" ]; then
    echo "would stop the run's containers, and refuse to start if a port the application publishes is in use"
    echo "would clone $APP under $OUT once for each of: ${reviews[*]} (Claude: $REVIEW_MODEL$([ "$SECOND_REVIEWER" != yes ] || echo "; Astra: $ASTRA_MODEL"))"; return 0
  fi
  mkdir -p "$OUT"; /bin/rm -rf "$OUT/src"
  ghu repo clone "$APP" "$OUT/src" -- -q
  # The reviewers start the application on this machine. The builder's containers left running hold its ports, and a
  # reviewer then reached the builder's copy instead of its own: stop them, and start nothing while a port is taken.
  "$HERE/build.sh" stop-containers "$RUN" || echo "   WARNING: the run's containers were not stopped"
  if ! busy_ports "$OUT/src"; then
    /bin/rm -rf "$OUT/src"
    echo "closing-review: a port the application publishes is in use (above). Stop what holds it (docker ps; lsof -nP -iTCP -sTCP:LISTEN), then run this again" >&2
    exit 1
  fi
  now > "$OUT/started.txt"
  git -C "$OUT/src" rev-parse HEAD > "$OUT/commit.txt"
  # nothing of the legacy application may go to the second model's provider
  # LEGACY_FILE_PATTERNS (config.env): file name patterns that only the legacy source would have
  local pat; local -a pats=() names=()
  read -ra pats <<< "${LEGACY_FILE_PATTERNS:-*.aspx *.ascx *.aspx.cs *.csproj}"
  for pat in "${pats[@]}"; do names+=(-o -name "$pat"); done
  if find "$OUT/src" -type f \( "${names[@]:1}" \) -not -path '*/.git/*' | grep -q .; then
    echo "closing-review: the clone holds legacy source files; not sending it anywhere. Look at $OUT/src" >&2; exit 1
  fi
  local d
  for d in "${reviews[@]}"; do
    mkdir -p "$OUT/$d"; git clone -q "$OUT/src" "$OUT/$d/app"; git -C "$OUT/$d/app" remote remove origin
  done
  cp "$REVIEW_DIR/rubric.md" "$OUT/review-claude/"
  cp "$REVIEW_DIR/prompt-review.md" "$OUT/review-claude/prompt.txt"
  cp "$REVIEW_DIR/prompt-adversarial.md" "$OUT/adversarial-claude/prompt.txt"
  echo "$(now)  ${#reviews[@]} reviews started on $(cat "$OUT/commit.txt")"
  run_claude "$OUT/review-claude" & run_claude "$OUT/adversarial-claude" &
  if [ "$SECOND_REVIEWER" = yes ]; then
    cp "$REVIEW_DIR/rubric.md" "$OUT/review-astra/"
    cp "$REVIEW_DIR/prompt-review.md" "$OUT/review-astra/prompt.txt"
    cp "$REVIEW_DIR/prompt-adversarial-reading.md" "$OUT/adversarial-astra/prompt.txt"
    run_astra "$OUT/review-astra" & run_astra "$OUT/adversarial-astra" &
  fi
  wait
  now > "$OUT/finished.txt"
  echo "$(now)  reviews finished"
}

collect() { # all findings before the fix round -> findings-before-fix.tsv (never overwritten)
  python3 -I - "$OUT" <<'PY'
import json, os, sys
out = sys.argv[1]; rows = []; problems = []
for d in ("review-claude", "review-astra", "adversarial-claude", "adversarial-astra"):
    if not os.path.isdir(os.path.join(out, d)): continue   # a review that was not asked for
    p = os.path.join(out, d, "findings.json")
    u = os.path.join(out, d, "UNAVAILABLE")
    if os.path.exists(u): problems.append(d + ": " + open(u).read().strip()[:300]); continue
    try: data = json.load(open(p))
    except (OSError, ValueError) as e: problems.append(f"{d}: no usable findings.json ({e.__class__.__name__}); read its review.md"); continue
    for i, f in enumerate(data if isinstance(data, list) else [], 1):
        if not isinstance(f, dict): continue
        sev = str(f.get("severity", "")).lower()
        if sev not in ("critical", "high", "medium", "low"): sev = "unrated"
        rows.append({"id": f"{d}-{i:02d}", "reviewer": d, "severity": sev,
                     **{k: " ".join(str(f.get(k, "")).split()) for k in ("section", "title", "path", "confidence", "problem", "scenario")},
                     "inherited": "yes" if f.get("inherited") is True else "no"})
cols = ["id", "reviewer", "severity", "section", "inherited", "confidence", "title", "path", "problem", "scenario"]
tsv = os.path.join(out, "findings-before-fix.tsv")
if not os.path.exists(tsv):
    with open(tsv, "w") as fh:
        fh.write("\t".join(cols) + "\n")
        for r in rows: fh.write("\t".join(r[c].replace("\t", " ") for c in cols) + "\n")
json.dump(rows, open(os.path.join(out, "findings-all.json"), "w"), indent=1)
by = {}
for r in rows: by[(r["reviewer"], r["severity"])] = by.get((r["reviewer"], r["severity"]), 0) + 1
for k in sorted(by): print(f"   {k[0]:20} {k[1]:9} {by[k]}")
for p in problems: print("   WARNING:", p)
print(f"   {len(rows)} findings in {tsv}")
PY
}

do_file() { # one issue per critical, high or medium finding; the low ones in one or two issues per reviewer
  [ -s "$OUT/findings-all.json" ] || { echo "closing-review: no findings collected in $OUT" >&2; exit 1; }
  [ ! -e "$OUT/filed.txt" ] || { echo "closing-review: findings were already filed ($OUT/filed.txt)" >&2; exit 1; }
  local l
  if [ -z "$DRY" ]; then
    for l in review-finding severity:critical severity:high severity:medium severity:low inherited; do
      ghu label create "$l" -R "$APP" --force >/dev/null 2>&1 || true
    done
  fi
  python3 -I - "$OUT" "$APP" "$DRY" <<'PY'
import json, os, subprocess, sys
out, app, dry = sys.argv[1], sys.argv[2], sys.argv[3]
rows = json.load(open(os.path.join(out, "findings-all.json")))
env = {k: v for k, v in os.environ.items() if k != "GH_TOKEN"}
def issue(title, body, labels):
    if dry: print("   would file:", ",".join(labels), "|", title); return ""
    r = subprocess.run(["gh", "issue", "create", "-R", app, "--title", title, "--body", body] +
                       sum((["--label", l] for l in labels), []), capture_output=True, text=True, env=env)
    if r.returncode: print("   FAILED:", title, r.stderr.strip()[:200]); return ""
    return r.stdout.strip()
filed = []
order = {"critical": 0, "high": 1, "medium": 2, "unrated": 2}
for r in sorted((r for r in rows if r["severity"] in order), key=lambda r: order[r["severity"]]):
    sev = "medium" if r["severity"] == "unrated" else r["severity"]
    body = (f"**Reviewer:** {r['reviewer']} · **Severity:** {r['severity']} · **Confidence:** {r['confidence']}\n\n"
            f"**Where:** `{r['path'] or 'not given'}`\n\n**Problem.** {r['problem']}\n\n**Case.** {r['scenario']}\n\n"
            "A reviewer that built nothing reported this. Reviewers can be wrong: reproduce it with a failing test before fixing it, "
            "or say here, with evidence, why it does not hold or is legacy behaviour kept on purpose.\n\n"
            f"<!-- finding: {r['id']} -->")
    labels = ["review-finding", "severity:" + sev] + (["inherited"] if r["inherited"] == "yes" else [])
    url = issue(f"[{r['id']}] {r['title'][:90]}", body, labels)
    filed.append(r["id"] + "\t" + url)
# Low findings: one issue per reviewer for the builder, and a separate one for what is inherited
# from legacy, which is the owner's to decide and is never fixed in the fix round.
for rev in sorted({r["reviewer"] for r in rows}):
    for inh, name, tail, extra in (
            ("no", "low-severity findings", "Fix what is cheap, as the brief defines cheap; list the rest.", []),
            ("yes", "low-severity findings inherited from legacy",
             "For the owner. Each is legacy behaviour kept on purpose, as far as the reviewer could tell: do not fix any of them; "
             "list each in the owner-decisions file. If one is not legacy behaviour, say so here with evidence and treat it as an ordinary low finding.", ["inherited"])):
        low = [r for r in rows if r["reviewer"] == rev and r["severity"] == "low" and r["inherited"] == inh]
        if not low: continue
        body = "\n".join(f"- **{r['id']}** {r['title']} (`{r['path']}`): {r['problem']}" for r in low)
        url = issue(f"[{rev}] {len(low)} {name}", body + "\n\n" + tail, ["review-finding", "severity:low"] + extra)
        filed.append(rev + ("-low-inherited" if inh == "yes" else "-low") + "\t" + url)
if not dry: open(os.path.join(out, "filed.txt"), "w").write("\n".join(filed) + "\n")
print(f"   {len(filed)} issues " + ("would be filed" if dry else "filed"))
PY
}

case "$MODE" in
  --file)    do_file;;
  --no-file) do_reviews; [ -n "$DRY" ] || collect;;
  '')        do_reviews; [ -n "$DRY" ] || { collect; do_file; };;
  *) echo "usage: closing-review.sh RUN [--no-file|--file]" >&2; exit 2;;
esac
