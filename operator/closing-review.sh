#!/usr/bin/env bash
# Published as a reference from a working setup. It has NOT been run from this repository as-is:
# machine- and target-specific values were moved into config.env (see config.env.example) for
# publication.
#
# Operator side. Closing reviews of a run's application by sessions that built nothing.
#
#   ./closing-review.sh RUN            run the four reviews on a clean clone, then file the findings
#   ./closing-review.sh RUN --no-file  run the reviews, write the findings, file nothing (look first)
#   ./closing-review.sh RUN --file     file the findings of reviews already run
#   DRY=1 ./closing-review.sh RUN ...  print what would be run and filed
#
# Called by build.sh at the WAITING-FOR-CLOSING-REVIEW gate (with AUTO=1), or by hand.
#
# Four reviews, each in its own folder under RUN/closing-review/, none seeing another's output:
#   review-claude       the whole-application review, Claude (REVIEW_MODEL)
#   review-astra        the same review, GPT-6.2 Astra through Codex
#   adversarial-claude  starts the application from its README and tries to break it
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
# Limits of this version: the reviewers run as the operator's user, so the rule that they read
# nothing outside their folder is an instruction, not a wall.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
RUN="${1:?usage: closing-review.sh RUN [--no-file|--file]}"; MODE="${2:-}"
DRY="${DRY:-}"
. "$HERE/config.env"
OPS="$HERE/$RUN"; [ -f "$OPS/run.env" ] && . "$OPS/run.env"
: "${OWNER:?OWNER not set}" "${APP_NAME:?APP_NAME not set}"
APP="$OWNER/$APP_NAME"
OUT="$OPS/closing-review"
REVIEW_MODEL="${REVIEW_MODEL:-claude-fable-5-2}"
ASTRA_MODEL="${ASTRA_MODEL:-gpt-6.2-astra}"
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
run_astra() { # DIR ; one retry after a wait if the usage limit stops it
  local d="$1" try
  for try in 1 2; do
    ( cd "$d" && codex exec -m "$ASTRA_MODEL" -c model_reasoning_effort="high" -s workspace-write \
        --skip-git-repo-check --json -o last-message.txt "$(cat prompt.txt)" > "events-$try.jsonl" 2> "stderr-$try.txt" ) || true
    [ -s "$d/review.md" ] && return 0
    # Codex sometimes cannot write after a resume; its last message then holds the review
    if ! grep -q 'usage limit' "$d/events-$try.jsonl" 2>/dev/null; then
      [ -s "$d/last-message.txt" ] && cp "$d/last-message.txt" "$d/review.md"; return 0
    fi
    [ "$try" = 1 ] && { echo "$(now)  Astra hit its usage limit in $d; one retry in 70 minutes"; sleep 4200; }
  done
  echo "second reviewer unavailable: usage limit" > "$d/UNAVAILABLE"
}

do_reviews() {
  [ ! -e "$OUT/started.txt" ] || { echo "closing-review: $OUT exists; reviews were already run (use --file, or move the folder away)" >&2; exit 1; }
  if [ -n "$DRY" ]; then echo "would clone $APP four times under $OUT and run: review-claude ($REVIEW_MODEL), review-astra ($ASTRA_MODEL), adversarial-claude, adversarial-astra"; return 0; fi
  mkdir -p "$OUT"; now > "$OUT/started.txt"
  ghu repo clone "$APP" "$OUT/src" -- -q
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
  for d in review-claude review-astra adversarial-claude adversarial-astra; do
    mkdir -p "$OUT/$d"; git clone -q "$OUT/src" "$OUT/$d/app"; git -C "$OUT/$d/app" remote remove origin
  done
  cp "$REVIEW_DIR/rubric.md" "$OUT/review-claude/"; cp "$REVIEW_DIR/rubric.md" "$OUT/review-astra/"
  cp "$REVIEW_DIR/prompt-review.md" "$OUT/review-claude/prompt.txt"; cp "$REVIEW_DIR/prompt-review.md" "$OUT/review-astra/prompt.txt"
  cp "$REVIEW_DIR/prompt-adversarial.md" "$OUT/adversarial-claude/prompt.txt"
  cp "$REVIEW_DIR/prompt-adversarial-reading.md" "$OUT/adversarial-astra/prompt.txt"
  echo "$(now)  four reviews started on $(cat "$OUT/commit.txt")"
  run_claude "$OUT/review-claude" & run_astra "$OUT/review-astra" &
  run_claude "$OUT/adversarial-claude" & run_astra "$OUT/adversarial-astra" &
  wait
  now > "$OUT/finished.txt"
  echo "$(now)  reviews finished"
}

collect() { # all findings before the fix round -> findings-before-fix.tsv (never overwritten)
  python3 -I - "$OUT" <<'PY'
import json, os, sys
out = sys.argv[1]; rows = []; problems = []
for d in ("review-claude", "review-astra", "adversarial-claude", "adversarial-astra"):
    p = os.path.join(out, d, "findings.json")
    if os.path.exists(os.path.join(out, d, "UNAVAILABLE")): problems.append(d + ": unavailable (usage limit)"); continue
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

do_file() { # one issue per critical, high or medium finding; the low ones in one issue per reviewer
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
for rev in sorted({r["reviewer"] for r in rows}):
    low = [r for r in rows if r["reviewer"] == rev and r["severity"] == "low"]
    if not low: continue
    body = "\n".join(f"- **{r['id']}** {r['title']} (`{r['path']}`): {r['problem']}" for r in low)
    url = issue(f"[{rev}] {len(low)} low-severity findings", body + "\n\nFix what is cheap; list the rest.", ["review-finding", "severity:low"])
    filed.append(rev + "-low\t" + url)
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
