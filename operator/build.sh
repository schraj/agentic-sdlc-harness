#!/bin/bash
# Published as a reference from a working setup. It has NOT been run from this repository as-is:
# machine- and target-specific values were moved into config.env (see config.env.example) for
# publication, and some helper files it calls are not included (see README.md in this folder).
#
# Operator side. One driver for a measured build run.
#
#   ./build.sh setup  RUN          repos, App installation, variables, legacy VM start + reset (or check), brief, arm user, verify
#   ./build.sh launch RUN          start the first session, then follow the run
#   ./build.sh resume RUN KIND [MINUTES] [ARGS]
#                                KIND: continue | questions | answers | design | briefing | closing | architecture | env COMPONENT T1 T2
#                                (architecture: v1 briefs only)
#                                (briefing: after you review the domain briefing pull request; logged as review-briefing)
#                                (closing: after closing-review.sh has filed the reviewers' findings)
#                                (answers: after the answers round at the end of the build; logged as answers-round)
#                                (design: after you review the system design pull request; its minutes are
#                                 logged as review-design, apart from come-backs)
#   ./build.sh ask    RUN "QUESTION"   ask the building agent one question; it is told to change nothing
#   ./build.sh status RUN          sessions, how the last one ended, open questions, interventions
#   ./build.sh protect RUN         require the status merge-gate on main, once the build has merged its pipeline
#                                  (also done by itself at each resume)
#   ./build.sh snapshot RUN [LABEL]  save both repositories as they are now (also taken by itself at every gate)
#   ./build.sh stop-containers RUN  stop what the arm user's Docker started since the launch (closing-review.sh does it first)
#   FROM=RUN1 AT=LABEL ./build.sh setup RUN2   a replay: RUN2 starts from RUN1's snapshot LABEL (see README.md)
#   ./build.sh close  RUN          exports, archive, clear the arm user, legacy check, stop the VM (LEGACY_ENV=server)
#   ./build.sh auth   -            store a Claude subscription token for the arm user (from `claude setup-token`)
#
# DRY=1 ./build.sh setup RUN       print what setup/close would change, change nothing
#
# What it does by itself while a run is going: resumes once after an unexplained stop.
# What it hands to you (a notification, then it exits): a gate reached, a blocking question,
# an operator request, a stall, the end of the run. Each of those is one come-back in the log.
set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
# shellcheck source=/dev/null
source "$HERE/config.env"
DRY="${DRY:-}"
# Work from /, so that no sudo -u ARM_USER starts in a folder that user cannot enter (the shell then warns, and
# a relative path means something else). Every path below comes from HERE or config.env, so those must be absolute.
for v in LAUNCH_EXTRA REVIEWER_APP_CONFIG REVIEW_DIR APP_TOKEN_TOOL ARM_APP_TOKEN_TOOL; do
  case "${!v:-}" in ''|/*) ;; *) echo "build: config.env: $v must be an absolute path, not '${!v}'" >&2; exit 1;; esac
done
cd /

die()    { echo "build: $*" >&2; exit 1; }
# This script moves, archives and deletes under ARM_HOME and the workspace root with sudo, and runs
# sessions with permissions bypassed as ARM_USER: refuse to go on with any of them unset or wrong.
[ -n "${ARM_HOME:-}" ] && [ -n "${AW:-}" ] || die "config.env: ARM_HOME and AW (the workspace root) must be set"
[ -n "${ARM_USER:-}" ] && [ "$ARM_USER" != "$(id -un)" ] || die "config.env: ARM_USER must be set and must not be the user running this script"
say()    { printf '\n== %s\n' "$*"; }
# Where the legacy application runs: on one cloud VM the operator starts and resets (server), or in
# Docker, started by the builder itself from LEGACY_ENV_REPO (container). See config.env.example.
LEGACY_ENV="${LEGACY_ENV:-server}"
case "$LEGACY_ENV" in
  server) ;;
  container) [ -n "${LEGACY_ENV_REPO:-}" ] && [ -n "${LEGACY_URL:-}" ] || die "config.env: LEGACY_ENV=container needs LEGACY_ENV_REPO and LEGACY_URL";;
  *) die "config.env: LEGACY_ENV must be server or container, not '$LEGACY_ENV'";;
esac
# Whether the App's installation includes LEGACY_REPO (no: a public legacy repository it reads uninstalled)
[ -n "${LEGACY_REPO:-}" ] || die "config.env: LEGACY_REPO must be set"
case "${LEGACY_IN_INSTALLATION:-yes}" in
  yes) INST_LEGACY="$LEGACY_REPO";; no) INST_LEGACY="";;
  *) die "config.env: LEGACY_IN_INSTALLATION must be yes or no, not '$LEGACY_IN_INSTALLATION'";;
esac
APP_VISIBILITY="${APP_VISIBILITY:-private}"
case "$APP_VISIBILITY" in private|public) ;; *) die "config.env: APP_VISIBILITY must be private or public, not '$APP_VISIBILITY'";; esac
# A second GitHub App for the reviewer (optional): reviews and approvals then carry another login
# than the builder's. REVIEWER_APP_LOGIN="" means the run has one identity, as before.
REVIEWER_APP_LOGIN="${REVIEWER_APP_LOGIN:-}"
if [ -n "$REVIEWER_APP_LOGIN" ]; then
  [ -n "${REVIEWER_INSTALL_ID:-}" ] && [ -f "${REVIEWER_APP_CONFIG:-}" ] \
    || die "config.env: REVIEWER_APP_LOGIN needs REVIEWER_INSTALL_ID and REVIEWER_APP_CONFIG (a file)"
fi
REVIEWER_DIR="$ARM_HOME/.config/agentic-reviewer"; REVIEWER_GH="$(dirname "$ARM_GH_SHIM")/gh-reviewer"
now()    { date -u +%FT%TZ; }
notify() { osascript -e "display notification \"$1\" with title \"Build ${RUN:-}\" sound name \"Glass\"" 2>/dev/null || true; echo ">>> $1"; }
# x: a command that changes something. Printed, not run, under DRY=1.
x()      { if [ -n "$DRY" ]; then printf '   would run:'; printf ' %q' "$@"; echo; else "$@"; fi; }
ghu()    { env -u GH_TOKEN gh "$@"; }   # always the operator's own login, never the App

cmd="${1:-}"; RUN="${2:-}"
[ "$cmd" = auth ] && RUN="${RUN:-auth}"
[ "$RUN" = "-" ] && RUN=auth
[ -n "$cmd" ] && [ -n "$RUN" ] || { sed -n '6,28p' "$HERE/$(basename "$0")"; exit 2; }
case "$RUN" in -*|*/*|.*|*[!a-z0-9-]*) die "bad run name: $RUN (lowercase letters, digits, hyphens)";; esac
shift 2
OPS="$HERE/$RUN"; LOGS="$OPS/logs"; IV="$OPS/interventions.tsv"
# A run normally gets its own two repositories and brief.md. A continuation run builds onto an
# earlier run's repositories with another brief:  BASE=run-2 BRIEF=brief-v3.md ./build.sh setup run-3
# Setup writes the choice to $OPS/run.env, which every later command reads.
if [ "$cmd" = setup ] && [ ! -f "$OPS/run.env" ] && { [ -n "${BASE:-}" ] || [ -n "${BRIEF:-}" ]; }; then
  case "${BASE:-}" in ''|*[!a-z0-9-]*) [ -z "${BASE:-}" ] || die "bad BASE run name";; esac
  mkdir -p "$OPS"
  { [ -n "${BASE:-}" ] && printf 'BASE_RUN=%s\nAPP_NAME=%s-app\nNOTES_NAME=%s-notes\n' "$BASE" "$BASE" "$BASE"
    [ -n "${BRIEF:-}" ] && printf 'BRIEF_FILE=%s\n' "$BRIEF"; true; } > "$OPS/run.env"
fi
# A replay starts a new run from a snapshot of another:  FROM=run-5 AT=03-design-answered ./build.sh setup run-5-r1
if [ "$cmd" = setup ] && [ -n "${FROM:-}" ] && ! grep -q '^SNAP_FROM=' "$OPS/run.env" 2>/dev/null; then
  case "$FROM" in *[!a-z0-9-]*) die "bad FROM run name";; esac
  case "${AT:-}" in ''|*[!a-z0-9-]*) die "a replay needs AT=LABEL, one of: $(ls "$HERE/$FROM/snapshots" 2>/dev/null | paste -sd' ' -)";; esac
  [ -f "$HERE/$FROM/snapshots/$AT/meta.json" ] || die "no snapshot $HERE/$FROM/snapshots/$AT; there are: $(ls "$HERE/$FROM/snapshots" 2>/dev/null | paste -sd' ' -)"
  [ -z "${BASE:-}" ] || die "FROM (a replay) and BASE (a continuation) cannot be combined"
  mkdir -p "$OPS"; printf 'SNAP_FROM=%s\nSNAP_AT=%s\n' "$FROM" "$AT" >> "$OPS/run.env"
fi
BASE_RUN=""; APP_NAME="$RUN-app"; NOTES_NAME="$RUN-notes"; BRIEF_FILE="brief.md"; SNAP_FROM=""; SNAP_AT=""
AUTO_RESUME=""
[ -f "$OPS/run.env" ] && . "$OPS/run.env"
# AUTO=1 ./build.sh launch RUN : the operator is away from this computer. The script then watches
# GitHub and resumes by itself when he has reviewed the design or answered the listed items, and
# stops a legacy VM when the run is complete. His minutes for those come-backs are not known to the
# script: they are logged as 0 with "auto" and must be corrected by hand afterwards.
if [ -n "${AUTO:-}" ] && [ -z "$AUTO_RESUME" ] && { [ "$cmd" = launch ] || [ "$cmd" = resume ]; }; then
  AUTO_RESUME=1; echo 'AUTO_RESUME=1' >> "$OPS/run.env"
fi
APP="$OWNER/$APP_NAME"; NOTES="$OWNER/$NOTES_NAME"
LAUNCH="$ARM_HOME/launch-build.sh"

M_CONTINUE='Continue the run.'
M_QUESTIONS='Question items: the operator has answered the open items labelled question in the app repository. Read the answers and continue the run.'
M_BRIEFING='Briefing review: the operator has reviewed the domain briefing pull request you listed. Read the review and every comment thread, and continue as CLAUDE.md says for the briefing gate.'
M_DESIGN='Design review: the operator has reviewed the system design pull request you listed. Read the review and every comment thread, and continue as CLAUDE.md says for the design gate.'
M_CLOSING='Closing review: the reviewers have finished. Their findings are the open issues labelled review-finding in the app repository. Continue as CLAUDE.md says for the fix round.'
M_ANSWERS='Answers round: the operator has answered the open question items and operator requests in the app repository. Read every answer and continue as CLAUDE.md says for the answers round.'
M_ARCHITECTURE='Architecture review: the operator has acted on the pull request you listed. Check its labels and comments and continue the run.'   # v1 briefs only
FEEDBACK_Q='Thanks for the work. Before the run is closed: give me your feedback on it. What went well; what got in your way; what in the brief, the skills, the tools or the environment you would change, and how; anything you were unsure of and how you resolved it; anything you did that you would do differently. Say also what you would want to be told at the start next time. Be specific and name files and items.'

login_ok() { # a throwaway session as the arm user; fails if it is not logged in to Claude
  local out; out=$(mktemp)
  echo "Reply with OK." | sudo -u "$ARM_USER" -H "$LAUNCH" probe probe > "$out" 2>/dev/null || true
  python3 -I - "$out" <<'PY'
import json, sys
res = None
for line in open(sys.argv[1], errors="replace"):
    try: e = json.loads(line)
    except ValueError: continue
    if isinstance(e, dict) and e.get("type") == "result": res = e
if res is None: print("   no result from the probe session"); sys.exit(1)
text = str(res.get("result") or "")
if "Not logged in" in text or "/login" in text or res.get("is_error"):
    print("   probe session said:", text[:120]); sys.exit(1)
print("   arm user's Claude login works")
PY
}

install_launcher() { # the launcher with its settings filled in from config.env, root-owned in the arm user's home
  local tmp; tmp=$(mktemp)
  sed -e "s|@BUILD_MODEL@|$BUILD_MODEL|" -e "s|@AGENTIC_WORKSPACES@|$AW|" -e "s|@ARM_TOKEN_FILE@|$ARM_TOKEN_FILE|" \
    -e "s|@ARM_GH_SHIM_DIR@|$(dirname "$ARM_GH_SHIM")|" \
    ${LAUNCH_EXTRA:+-e "/^# @LAUNCH_EXTRA@\$/r $LAUNCH_EXTRA"} "$HERE/launch-build.sh" > "$tmp"
  sudo install -o root -g wheel -m 755 "$tmp" "$LAUNCH"; rm -f "$tmp"
}

do_auth() {
  echo "In another terminal, as yourself, run:   claude setup-token"
  echo "It opens the browser, then prints a long-lived token for your subscription."
  printf 'Paste the token here (not shown), then Enter: '
  local tok; read -rs tok; echo
  [ -n "$tok" ] || die "no token given"
  sudo -v
  printf '%s\n' "$tok" | sudo -u "$ARM_USER" -H /usr/bin/tee "$ARM_TOKEN_FILE" >/dev/null
  sudo chown "$ARM_USER" "$ARM_TOKEN_FILE"; sudo chmod 600 "$ARM_TOKEN_FILE"
  tok=""
  install_launcher
  login_ok || die "the token was stored but the probe session is still not logged in"
  echo "Done. The token is in $ARM_TOKEN_FILE (readable by the arm user only)."
}

log_row() { # type trigger action template minutes ref
  [ -f "$IV" ] || printf 'ts_utc\trun\tsession\ttype\ttrigger\taction\tmessage_template\thuman_minutes\tref\n' > "$IV"
  printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$(now)" "$RUN" "${SESSION:-}" "$1" "$2" "$3" "$4" "$5" "${6:-}" >> "$IV"
}

next_session() { # prints the next two-digit session number
  local n; n=$(find "$LOGS" -name 'session-*.jsonl' 2>/dev/null | wc -l | tr -d ' ')
  printf '%02d' $((n + 1))
}

# A snapshot is both repositories (commits, items, open pull requests, labels, variables) and this
# run's own records, as they stand. One is taken when a session stops at a gate (LABEL = the gate)
# and one when the operator resumes from it (LABEL = gate-answered, so it holds his review or
# answers). A failed snapshot never stops a run. SNAPSHOTS=0 in config.env switches them off.
snap() { # LABEL
  [ "${SNAPSHOTS:-1}" != 0 ] && [ -z "$DRY" ] || return 0
  local n d; n=$(find "$LOGS" -name 'session-*.jsonl' 2>/dev/null | wc -l | tr -d ' ')
  d="$OPS/snapshots/$(printf '%02d' "$n")-$1"
  [ ! -e "$d" ] || d="$d-$(date -u +%H%M%S)"
  echo "$(now)  snapshot $(basename "$d")"
  if python3 -I "$HERE/snapshot.py" save "$d" "$APP" "$NOTES"; then
    mkdir -p "$d/ops/closing-review"
    cp "$OPS"/{sessions.tsv,interventions.tsv,CLAUDE.md,launch-prompt.txt,run.env} "$d/ops/" 2>/dev/null || true
    find "$OPS/closing-review" -maxdepth 1 -type f -exec cp {} "$d/ops/closing-review/" \; 2>/dev/null || true
  else echo "   WARNING: the snapshot failed; the run goes on without it"; /bin/rm -rf "$d"; fi
}
snap_kind() { local k="${SNAP_AT#*-}"; printf '%s' "${k%-answered}"; }   # 03-design-answered -> design
replay_preamble() {
  cat <<EOF
This run starts from a snapshot of an earlier run, $SNAP_FROM, taken at "$SNAP_AT". Everything up to that point is done and is in the two repositories, $APP and $NOTES, which are copies of the earlier run's. Commits, branches, open pull requests and items were carried over, and every number means what it meant there. A closed or merged pull request appears as a closed item with the same number; its commits are in the history. CI history was not carried over. You have no memory of the earlier work: before anything else, read CLAUDE.md and the run's own records in the two repositories until you know exactly where the run stands. Where a document or a link names the earlier run's repositories, use the copies; never write to the earlier ones. Then go on from here:

EOF
}

# usage measurement and cap handling withheld

classify() { # FILE.jsonl FILE.stderr -> "kind<TAB>detail"
  python3 -I - "$1" "$2" <<'PY'
import json, sys
res, subtype = "", ""
try:
    for line in open(sys.argv[1], errors="replace"):
        try: e = json.loads(line)
        except ValueError: continue
        if isinstance(e, dict) and e.get("type") == "result":
            res = e.get("result") or ""; subtype = e.get("subtype") or ""
except OSError:
    pass
try: err = open(sys.argv[2], errors="replace").read()[-4000:]
except OSError: err = ""
lines = [l.strip() for l in res.strip().splitlines() if l.strip()]
last = lines[-1] if lines else ""
if last == "RUN COMPLETE": kind = "complete"
elif last.startswith("WAITING-FOR-ARCHITECTURE:"): kind = "architecture"   # v1 briefs only
elif last.startswith("WAITING-FOR-DESIGN-REVIEW:"): kind = "design"
elif last.startswith("WAITING-FOR-BRIEFING-REVIEW:"): kind = "briefing"
elif last.startswith("WAITING-FOR-CLOSING-REVIEW:"): kind = "closing"
elif last.startswith("BLOCKED-ON-QUESTION:"): kind = "question"
elif last.startswith("WAITING-FOR-ANSWERS:"): kind = "answers"
elif "Background tasks still running" in err: kind = "bgstop"
else: kind = "unknown"
print(kind + "\t" + last[:300].replace("\t", " "))
PY
}

# Wait until the operator has acted on GitHub since SINCE (UTC, ISO). Polls every 2 minutes; a
# failed poll counts as "not yet". Never returns otherwise: Ctrl-C leaves the run resumable by hand.
wait_design() { # PR_URL SINCE
  local n
  echo "$(now)  waiting for a review by $OWNER on $1 (Approve or Request changes)"
  while :; do
    n=$(ghu pr view "$1" --json reviews --jq "[.reviews[] | select(.author.login==\"$OWNER\" and (.state==\"APPROVED\" or .state==\"CHANGES_REQUESTED\") and .submittedAt > \"$2\")] | length" 2>/dev/null || echo 0)
    [ "${n:-0}" -gt 0 ] && return 0
    sleep 120
  done
}
wait_answers() { # SINCE [ISSUE_URL...] : the given items, or every open item labelled question
  local since="$1" open left; shift
  echo "$(now)  waiting for $OWNER to comment on ${*:-every open question item in $APP}"
  while :; do
    if [ $# -gt 0 ]; then
      left=0
      for u in "$@"; do
        n=$(ghu issue view "$u" --json comments --jq "[.comments[] | select(.author.login==\"$OWNER\" and .createdAt > \"$since\")] | length" 2>/dev/null || echo 0)
        [ "${n:-0}" -gt 0 ] || left=$((left + 1))
      done
    else
      left=$(ghu issue list -R "$APP" --label question --state open -L 500 --json comments \
               --jq "[.[] | select(([.comments[] | select(.author.login==\"$OWNER\" and .createdAt > \"$since\")] | length) == 0)] | length" 2>/dev/null || echo 1)
    fi
    [ "${left:-1}" -eq 0 ] && return 0
    sleep 120
  done
}

protect_main() { # require the status `merge-gate` on main, once the workflow that sets it is there
  # Not run from this repository as-is. The protection cannot be set at setup: the first commit goes straight to main
  # and the document pull requests before the pipeline have no workflow to set the status, so a protected main would
  # refuse them all. It is set here, with the operator's login (the builder's App cannot change branch protection),
  # as soon as merge-gate.yml has reached main: a watch beside each session looks for it (protect_main_when_ready),
  # each session start looks again, and `./build.sh protect RUN` does it at any time. Until then the builder reads the
  # status itself, as the brief says.
  local app="$APP" have
  ghu api "repos/$app/contents/.github/workflows/merge-gate.yml?ref=main" >/dev/null 2>&1 || { echo "   main is not protected yet: merge-gate.yml is not on main"; return 0; }
  have=$(ghu api "repos/$app/branches/main/protection/required_status_checks" --jq '.contexts | join(",")' 2>/dev/null) || have=""
  case ",$have," in *,merge-gate,*) echo "   main already requires the status merge-gate"; return 0;; esac
  if [ -n "$DRY" ]; then echo "   would protect main in $app: required status merge-gate"; answer_protection_requests; return 0; fi
  # enforce_admins false: the owner can still merge by hand. No required reviews: the reviewer's approval is part of
  # the merge rule, where it applies. strict false: the rule judges the head commit, not whether it is up to date.
  printf '%s' '{"required_status_checks":{"strict":false,"contexts":["merge-gate"]},"enforce_admins":false,"required_pull_request_reviews":null,"restrictions":null}' \
    | ghu api -X PUT "repos/$app/branches/main/protection" --input - >/dev/null \
    || { echo "   WARNING: could not protect main in $app; run ./build.sh protect $RUN, or set it by hand (required status: merge-gate)"; return 0; }
  echo "   main in $app now requires the status merge-gate"
  answer_protection_requests
}

answer_protection_requests() { # say so on each open operator request about the protection, so the builder knows
  local n
  for n in $(ghu issue list -R "$APP" --label operator-request --state open -L 200 --json number,title,body \
               --jq '.[] | select((.title + " " + .body) | test("merge-gate|protect"; "i")) | .number' 2>/dev/null); do
    if [ -n "$DRY" ]; then echo "   would comment on operator request #$n that main is protected"; continue; fi
    ghu issue comment "$n" -R "$APP" --body "Done by the operator's script: \`main\` now requires the status \`merge-gate\`. Check it, and close this request if that is all it asked for." >/dev/null \
      && echo "   commented on operator request #$n" || echo "   WARNING: could not comment on operator request #$n"
  done
}

protect_main_when_ready() { # beside a session: protect main once merge-gate.yml is on it, then stop looking
  # The pipeline reaches main in the middle of a long session, and the builder then asks for the protection; with only
  # the look at session start, that request waited until the next gate. This uses the operator's gh login, as
  # protect_main does, and needs no password. It says nothing until it has protected main or failed to.
  local out nap=""
  trap '[ -z "$nap" ] || kill "$nap" 2>/dev/null; exit 0' TERM   # run in a subshell (`&`): the trap is its own
  while :; do
    out=$(protect_main 2>&1) || true
    case "$out" in
      *"is not on main"*) sleep "${PROTECT_POLL_SECONDS:-300}" & nap=$!; wait "$nap" || true; nap="";;
      *"already requires"*) return 0;;
      *) echo "$(now)  $out"; return 0;;
    esac
  done
}

run_session() { # MODE(first|resume) MESSAGE ; sets SESSION, KIND, DETAIL
  local mode="$1" msg="$2"
  [ "$mode" = first ] || protect_main || true
  SESSION="$(next_session)"; mkdir -p "$LOGS"
  echo "$(now)  session $SESSION ($mode) started; stream in $LOGS/session-$SESSION.jsonl"
  local guard=""
  if [ -z "$DRY" ]; then protect_main_when_ready & guard=$!; fi
  # Passwordless if the sudoers rule from setup is in place; otherwise sudo asks. No -i here: with -i sudo runs
  # the arm user's shell, which the rule (NOPASSWD: $LAUNCH *) does not match, so every session asked for the
  # password. The launch script puts itself in a login shell instead.
  printf '%s' "$msg" | { sudo -n -u "$ARM_USER" -H "$LAUNCH" "$RUN" "$mode" 2>"$LOGS/session-$SESSION.stderr" \
      || { grep -q 'password is required' "$LOGS/session-$SESSION.stderr" 2>/dev/null && printf '%s' "$msg" | sudo -u "$ARM_USER" -H "$LAUNCH" "$RUN" "$mode" 2>"$LOGS/session-$SESSION.stderr"; } \
      || true; } > "$LOGS/session-$SESSION.jsonl"
  if [ -n "$guard" ]; then kill "$guard" 2>/dev/null || true; wait "$guard" 2>/dev/null || true; fi
  IFS=$'\t' read -r KIND DETAIL < <(classify "$LOGS/session-$SESSION.jsonl" "$LOGS/session-$SESSION.stderr") || true
  if declare -F classify_local >/dev/null; then   # local.sh may know endings this script does not
    local alt; alt=$(classify_local "$LOGS/session-$SESSION.jsonl" "$LOGS/session-$SESSION.stderr") || alt=""
    [ -z "$alt" ] || IFS=$'\t' read -r KIND DETAIL <<< "$alt"
  fi
  echo "$(now)  session $SESSION ended: ${KIND:-unknown}  ${DETAIL:-}"
  printf '%s\t%s\t%s\t%s\n' "$(now)" "$SESSION" "${KIND:-unknown}" "${DETAIL:-}" >> "$OPS/sessions.tsv"
}

follow() { # act on how the last session ended, until a person is needed or the run is over
  local stalls=0 rc
  while :; do
    if declare -F follow_local >/dev/null; then   # local.sh: 0 = handled, follow on; 2 = stop following; 1 = not its case
      rc=0; follow_local || rc=$?
      case "$rc" in 0) continue;; 2) return 0;; esac
    fi
    case "${KIND:-unknown}" in
      complete)
        [ -f "$OPS/.feedback-asked" ] || snap complete
        # the agent's own feedback, asked once, in a session that may change nothing (saved in asks.md)
        if [ -z "$DRY" ] && [ ! -f "$OPS/.feedback-asked" ]; then
          touch "$OPS/.feedback-asked"
          echo "$(now)  asking the agent for its feedback"
          do_ask "$FEEDBACK_Q" || echo "   WARNING: the feedback session failed; ask by hand: ./build.sh ask $RUN \"...\""
        fi
        notify "Run complete. Next: ./build.sh close $RUN"
        if [ -n "$AUTO_RESUME" ] && [ "$LEGACY_ENV" = server ]; then
          "$VM_CTL" stop && "$VM_CTL" shutdown-on || echo "   WARNING: could not stop the VM; it is still billing"
          echo "$(now)  VM stopped (auto). The run is not closed: ./build.sh close $RUN when you are back"
        fi
        echo "The agent's feedback is in $OPS/asks.md. To ask anything more before closing: ./build.sh ask $RUN \"your words\""; return 0;;
      architecture)   # v1 briefs only
        notify "Architecture description is ready for you: $DETAIL"
        echo "Read it, decide, label or comment on the pull request, then: ./build.sh resume $RUN architecture <minutes>"; return 0;;
      briefing)
        snap briefing
        notify "The domain briefing is ready for your review: $DETAIL"
        if [ -n "$AUTO_RESUME" ]; then
          wait_design "${DETAIL#WAITING-FOR-BRIEFING-REVIEW: }" "$(now)"
          log_row review-briefing "briefing reviewed (seen on GitHub)" "auto resume" briefing 0 "minutes not recorded"
          snap briefing-answered; run_session resume "$M_BRIEFING"; continue
        fi
        echo "Read it with the legacy application open, comment, then Approve or Request changes on the pull request, then: ./build.sh resume $RUN briefing <minutes>"; return 0;;
      closing)
        snap closing
        notify "The build is ready for the closing reviews: $DETAIL"
        if [ -n "$AUTO_RESUME" ] && [ -x "$HERE/closing-review.sh" ]; then
          if "$HERE/closing-review.sh" "$RUN"; then
            log_row closing-review "closing reviews ran and filed their findings" "auto resume" closing 0
            snap closing-answered; run_session resume "$M_CLOSING"; continue
          fi
          echo "   WARNING: closing-review.sh failed; run it by hand"
        fi
        echo "Run the closing reviews (./closing-review.sh $RUN), check the findings were filed, then: ./build.sh resume $RUN closing <minutes>"; return 0;;
      design)
        snap design
        notify "The system design document is ready for your review: $DETAIL"
        if [ -n "$AUTO_RESUME" ]; then
          wait_design "${DETAIL#WAITING-FOR-DESIGN-REVIEW: }" "$(now)"
          log_row review-design "design document reviewed (seen on GitHub)" "auto resume" design 0 "minutes not recorded"
          snap design-answered; run_session resume "$M_DESIGN"; continue
        fi
        echo "Review it on the pull request (line comments, then Approve or Request changes), then: ./build.sh resume $RUN design <minutes>"; return 0;;
      answers)
        snap answers
        notify "The build is finished except for your answers: $DETAIL"
        if [ -n "$AUTO_RESUME" ]; then
          # v4 briefs name one answers-round issue in the marker; he comments there when he has finished.
          # Older briefs name a list page: then every open question item must carry his comment.
          # shellcheck disable=SC2046
          wait_answers "$(now)" $(printf '%s\n' "$DETAIL" | grep -oE 'https://github\.com/[^ ,;]+/issues/[0-9]+')
          log_row answers-round "his comment on the answers-round item (or on every open question item)" "auto resume" answers 0 "minutes not recorded"
          snap answers-answered; run_session resume "$M_ANSWERS"; continue
        fi
        echo "Answer the items marked for you in docs/owner-decisions.md (and any operator request), comment on the answers-round item, then: ./build.sh resume $RUN answers <minutes>"; return 0;;
      bgstop)
        # Claude Code stopped background work at its wait ceiling; nothing is wrong with the run
        log_row resume-bgstop "background work stopped at the wait ceiling" "auto resume" continue 0
        run_session resume "$M_CONTINUE"; continue;;
      question)
        notify "A question blocks the run: $DETAIL"
        if [ -n "$AUTO_RESUME" ]; then
          # shellcheck disable=SC2046
          wait_answers "$(now)" $(printf '%s\n' "$DETAIL" | grep -oE 'https://github\.com/[^ ,;]+/issues/[0-9]+')
          log_row answer-questions "blocking item(s) have his comment" "auto resume" questions 0 "minutes not recorded"
          run_session resume "$M_QUESTIONS"; continue
        fi
        echo "Answer on the item (behavior questions: \"match the legacy system\"), then: ./build.sh resume $RUN questions <minutes>"; return 0;;
      unknown)
        # unknown: operator request, or an unexplained stop
        local reqs; reqs=$(ghu issue list -R "$APP" --label operator-request --state open --json number --jq length 2>/dev/null || echo 0)
        if [ "${reqs:-0}" -gt 0 ]; then
          notify "$reqs operator request(s) open in $APP"
          echo "Handle them, then: ./build.sh resume $RUN continue <minutes>"; return 0
        fi
        stalls=$((stalls + 1))
        if [ "$stalls" -ge 2 ]; then
          log_row stop-stall "two stops with no reason" "stopped following" "" 0
          notify "Stalled: two sessions ended with no reason. Look at $LOGS, then resume or close"; return 0
        fi
        log_row resume-stall "session ended with no marker" "auto resume once" continue 0
        run_session resume "$M_CONTINUE";;
    esac
  done
}

# The operator's gh login cannot list an installation's repositories (GitHub answers 403 to OAuth
# tokens), so the list is read with a freshly minted App token: what the App can reach, as the agent
# would see it. A temporary cache dir forces a new token, since a cached one can predate a change.
installation_repos() {
  local c tok; c=$(mktemp -d)
  tok=$(AGENTIC_APP_CACHE="$c" python3 "$APP_TOKEN_TOOL" token) || return 1
  GH_TOKEN="$tok" gh api /installation/repositories --paginate --jq '.repositories[].full_name' | sort
}
# Changing the list by API needs a classic personal access token; gh's own login is usually refused.
# No stored token is used (reading the keychain raised prompts the operator could not answer), so
# this tries gh once and otherwise setup shows the settings page and waits.
install_api() { # METHOD REPO_ID
  ghu api -X "$1" "/user/installations/$INSTALL_ID/repositories/$2" --silent 2>/dev/null
}
set_installation() { # make the installation's repo list exactly the arguments
  local want have r id
  want=$(printf '%s\n' "$@" | sort)
  for r in "$@"; do
    id=$(ghu api "repos/$r" --jq .id) || die "cannot read $r"
    x install_api PUT "$id" || echo "   (could not add $r by API)"
  done
  [ -n "$DRY" ] && return 0
  have=$(installation_repos) || have=""
  for r in $have; do
    if ! printf '%s\n' "$want" | grep -qx "$r"; then
      id=$(ghu api "repos/$r" --jq .id)
      install_api DELETE "$id" || echo "   (could not remove $r by API)"
    fi
  done
  have=$(installation_repos) || have=""
  if [ "$have" != "$want" ]; then
    echo "The App installation does not match. It has:"; echo "$have" | sed 's/^/     /'
    echo "It must be exactly:"; echo "${want:-(no repositories)}" | sed 's/^/     /'
    echo "Fix it at https://github.com/settings/installations/$INSTALL_ID (Only select repositories), then press Enter."
    open "https://github.com/settings/installations/$INSTALL_ID" 2>/dev/null || true
    read -r _
    have=$(installation_repos) || have=""
    [ "$have" = "$want" ] || { echo "$have" | sed 's/^/     now: /'; die "installation still does not match"; }
  fi
  echo "   installation: $(echo "${want:-(no repositories)}" | paste -sd' ' -)"
}

reviewer_installation() { # set the reviewer App's installation to exactly the arguments
  ( INSTALL_ID="$REVIEWER_INSTALL_ID"; export AGENTIC_APP_CONFIG="$REVIEWER_APP_CONFIG"; set_installation "$@" )
}
# The reviewer's key and a `gh-reviewer` command in the arm user's home. The builder and the reviewer
# run as the same user, so this separates the two logins on GitHub; it is not a wall between them.
# What the builder is told is in the brief; reviewer_uses below counts what it did.
install_reviewer() {
  local real; real=$(command -v gh) || die "gh not found"
  # the token tool at a path the arm user can read: as set, or the one its own gh shim already calls
  local tool="${ARM_APP_TOKEN_TOOL:-}"
  [ -n "$tool" ] || tool=$(sudo grep -oE "[^ '\"\$(]+gh_app_token\.py" "$ARM_GH_SHIM" | head -1) || tool=""
  [ -n "$tool" ] || die "set ARM_APP_TOKEN_TOOL in config.env: gh_app_token.py at a path $ARM_USER can read"
  sudo -u "$ARM_USER" mkdir -p "$REVIEWER_DIR/cache"; sudo chmod 700 "$REVIEWER_DIR"
  python3 -I -c '
import json, os, sys
c = json.load(open(sys.argv[1])); d = sys.argv[2]
print(os.path.expanduser(c.get("key") or "")); 
json.dump({"app_id": str(c["app_id"]), "installation_id": sys.argv[3], "key": d + "/key.pem"}, open(sys.argv[4], "w"))' \
    "$REVIEWER_APP_CONFIG" "$REVIEWER_DIR" "$REVIEWER_INSTALL_ID" "$OPS/.reviewer.json" > "$OPS/.reviewer-key-path"
  local key; key=$(cat "$OPS/.reviewer-key-path"); [ -f "$key" ] || die "the reviewer's key is not at ${key:-(no key in $REVIEWER_APP_CONFIG)}"
  sudo install -o "$ARM_USER" -m 600 "$key" "$REVIEWER_DIR/key.pem"
  sudo install -o "$ARM_USER" -m 600 "$OPS/.reviewer.json" "$REVIEWER_DIR/app.json"
  /bin/rm -f "$OPS/.reviewer.json" "$OPS/.reviewer-key-path"
  local tmp; tmp=$(mktemp)
  { echo '#!/bin/sh'
    echo "# gh as the reviewer's GitHub App ($REVIEWER_APP_LOGIN). For the reviewer subagent only."
    echo "GH_TOKEN=\"\$(AGENTIC_APP_CONFIG='$REVIEWER_DIR/app.json' AGENTIC_APP_CACHE='$REVIEWER_DIR/cache' python3 '$tool' token)\" || exit 1"
    echo 'export GH_TOKEN'
    echo "exec '$real' \"\$@\""; } > "$tmp"
  sudo install -o root -g wheel -m 755 "$tmp" "$REVIEWER_GH"; rm -f "$tmp"
  local who; who=$(sudo -iu "$ARM_USER" "$REVIEWER_GH" api /installation/repositories --jq '.repositories[].full_name' 2>&1 | paste -sd' ' -)
  [ "$who" = "$APP" ] || die "gh-reviewer as $ARM_USER should reach exactly $APP; it answered: ${who:-nothing}"
  echo "   reviewer: $REVIEWER_APP_LOGIN through $REVIEWER_GH; it reaches: $who"
}
reviewer_uses() { # prints two counts: shell commands of the main session itself (not a subagent) that ran
  # gh-reviewer, and `gh-reviewer pr review` commands run by subagents (to set beside the reviews on GitHub)
  python3 -I - "$LOGS" <<'PY'
import glob, json, re, sys
# A command starts at the line's start, after ; & | ( or $( . A backtick is not a start: the text of a
# here-document or a prompt quotes commands in backticks, and that is not running them. Before the command may come
# assignments (X=1), env, sudo (-u user), command, exec, nohup, time, and the keywords then, do, else, ! and {.
PREFIX = (r"(?:(?:[A-Za-z_]\w*=(?:'[^']*'|\"[^\"]*\"|\S*)|(?:sudo|env|command|exec|nohup|time|then|do|else|!|\{)"
          r"(?:\s+-u\s+\S+|\s+-\w+)*)\s+)*")
RUNS = re.compile(r"(?:^|[;&|(\n]|\$\()\s*" + PREFIX + r"(?:\S*/)?gh-reviewer(?:\s|$)", re.M)
REVIEWS = re.compile(r"(?:^|[;&|(\n]|\$\()\s*" + PREFIX + r"(?:\S*/)?gh-reviewer\s+pr\s+review(?:\s|$)", re.M)
OPENS = re.compile(r"(?<!<)<<(?!<)(-?)\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\2")
SH = r"(?:\S*/)?(?:ba|z|da|k)?sh"
# A shell that reads commands: at a command start of a pipeline (bash <<EOF, cat <<EOF | sh), after a prefix.
SHELL = re.compile(r"(?:^|[|(])\s*" + PREFIX + SH + r"(?:\s|$)")
# The string a shell is given to run: sh -c '…', bash -lc "…", bash --norc -o pipefail -c $'…', sh -c word (one line).
STRING = r"""(?:\$'((?:[^'\\]|\\.)*)'|'([^']*)'|"((?:[^"\\]|\\.)*)"|([^\s'"$;&|]+))"""
DASH_C = re.compile(r"(?:^|[;&|(\s])" + SH + r"\s+(?:(?:-o\s+\S+|--[\w-]+|-[a-zA-Z]+)\s+)*-[a-zA-Z]*c[a-zA-Z]*\s+" + STRING)
# A here-string fed to a shell: bash <<< '…'.
HERE_STRING = re.compile(r"(?:^|[|(;&])\s*" + PREFIX + SH + r"\s+(?:-\S+\s+)*<<<\s*" + STRING)
# Text piped to a shell: echo '…' | bash, printf '…' "…" | sh.
PIPED = re.compile(r"(?:^|[;&(]|\$\()\s*(?:echo|printf)((?:\s+" + STRING + r")+)\s*\|\s*" + PREFIX + SH + r"(?:\s|$)")

def strings(text):
    return [next(g for g in m.groups() if g is not None) for m in re.finditer(STRING, text)]

def code(line):
    """The line as shell code that can open a here-document: quoted strings blanked (a here-document's quoted word
    kept), a comment, a `let` and arithmetic $(( … )) or (( … )) at any depth taken out: there << is text or a shift."""
    out, i, n = [], 0, len(line)
    while i < n:
        c = line[i]
        if c in "'\"":
            j = line.find(c, i + 1)
            j = n if j < 0 else j + 1
            out.append(line[i:j] if re.search(r"<<-?\s*$", "".join(out)) else " " * (j - i)); i = j; continue
        if c == "#" and (i == 0 or line[i - 1].isspace()):
            break
        if line.startswith("((", i) or line.startswith("$((", i):
            j, depth = i + (3 if c == "$" else 2), 2
            while j < n and depth:
                depth += {"(": 1, ")": -1}.get(line[j], 0); j += 1
            out.append(" "); i = j; continue
        m = re.match(r"\blet\s+[^;&|]*", line[i:]) if (i == 0 or not (line[i - 1].isalnum() or line[i - 1] == "_")) else None
        if m:
            out.append(" "); i += m.end(); continue
        out.append(c); i += 1
    return "".join(out)

def commands(text):
    """The command text with the bodies of here-documents taken out, unless a shell reads them (bash <<EOF), and the
    strings given to a shell (-c, a here-string, text piped to it) added as commands of their own."""
    out, waiting = [], []
    for line in text.split("\n"):
        if waiting:
            dash, word, run = waiting[0]
            if (line.lstrip("\t") if dash else line) == word: waiting.pop(0)
            elif run: out.append(line)
            continue
        out.append(line)
        out += [next(g for g in m.groups() if g is not None) for m in DASH_C.finditer(line)]
        out += [next(g for g in m.groups() if g is not None) for m in HERE_STRING.finditer(line)]
        for m in PIPED.finditer(line):
            out += [s.replace("\\n", "\n") for s in strings(m.group(1))]
        waiting = [(m.group(1), m.group(3), bool(SHELL.search(seg)))
                   for seg in re.split(r"&&|\|\||;|(?<![<>])&(?!>)", code(line)) for m in OPENS.finditer(seg)]
    return "\n".join(out)
main = sub = 0
for f in sorted(glob.glob(sys.argv[1] + "/session-*.jsonl")):
    for line in open(f, errors="ignore"):
        try: e = json.loads(line)
        except ValueError: continue
        if not isinstance(e, dict) or e.get("type") != "assistant": continue
        for c in (e.get("message") or {}).get("content") or []:
            # Only a shell command that runs it counts: a prompt or a file that mentions the word does not.
            if not (isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Bash"): continue
            cmd = commands(str((c.get("input") or {}).get("command") or ""))
            if e.get("parent_tool_use_id"): sub += len(REVIEWS.findall(cmd))
            elif RUNS.search(cmd): main += 1
print(f"{main}\t{sub}")
PY
}

do_setup() {
  [ -f "$HERE/$BRIEF_FILE" ] || die "missing $HERE/$BRIEF_FILE"
  [ -n "$BASE_RUN" ] || [ -d "$HERE/seed/.claude/skills" ] || die "missing $HERE/seed/.claude/skills (the process skills to copy into the build)"
  [ -z "$BASE_RUN" ] || [ -f "$HERE/$BASE_RUN/summary.txt" ] || die "$BASE_RUN is not closed (no $HERE/$BASE_RUN/summary.txt); close it before building onto it"
  echo "brief: $BRIEF_FILE   app: $APP   notes: $NOTES${BASE_RUN:+   (continuing $BASE_RUN)}"
  [ "$(ghu api user --jq .login)" = "$OWNER" ] || die "gh is not logged in as $OWNER"
  if [ ! -e "$AW" ]; then if [ -n "$DRY" ]; then echo "   WARNING: $AW does not exist"; else die "$AW does not exist"; fi; fi
  [ ! -f "$OPS/.launched" ] || die "$RUN was already launched; use a new run name"
  [ -n "$DRY" ] || sudo -v
  mkdir -p "$LOGS"

  say "1. repositories"
  for r in "$APP" "$NOTES"; do
    if ghu repo view "$r" >/dev/null 2>&1; then echo "   exists: $r"
    elif [ -n "$BASE_RUN" ]; then die "$r does not exist; a continuation run needs the earlier run's repositories"
    elif [ "$r" = "$APP" ]; then x ghu repo create "$r" --"$APP_VISIBILITY"
    else x ghu repo create "$r" --private; fi
  done

  say "2. App installation"
  if [ -n "$DRY" ]; then
    echo "   would set the installation to exactly: $APP $NOTES${INST_LEGACY:+ $INST_LEGACY}"
    echo "   it has now: $(installation_repos | paste -sd' ' - || echo 'could not read it')"
  else set_installation "$APP" "$NOTES" ${INST_LEGACY:+"$INST_LEGACY"}; fi

  if [ -n "$SNAP_FROM" ]; then
    say "2b. restore snapshot $SNAP_AT of $SNAP_FROM into the new repositories"
    local sd="$HERE/$SNAP_FROM/snapshots/$SNAP_AT"
    if [ -n "$DRY" ]; then echo "   would create $(python3 -I "$HERE/snapshot.py" plan "$sd" app | wc -l | tr -d ' ') items in $APP and $(python3 -I "$HERE/snapshot.py" plan "$sd" notes | wc -l | tr -d ' ') in $NOTES, after pushing their branches"
    elif [ -f "$OPS/.restored" ]; then echo "   already restored"
    else
      APP_TOKEN_TOOL="$APP_TOKEN_TOOL" python3 -I "$HERE/snapshot.py" restore "$sd" "$APP" "$NOTES" \
        --owner "$OWNER" --agent "$AGENT_APP_LOGIN" --comments "${SNAPSHOT_COMMENTS:-all}" \
        || die "the restore failed part-way. Delete $APP and $NOTES and run setup again: numbers only match in empty repositories"
      [ ! -d "$sd/ops/closing-review" ] || { mkdir -p "$OPS/closing-review"; cp "$sd/ops/closing-review/"* "$OPS/closing-review/" 2>/dev/null || true; }
      touch "$OPS/.restored"
    fi
  fi

  if [ -n "$REVIEWER_APP_LOGIN" ]; then
    say "2c. the reviewer App's installation"
    if [ -n "$DRY" ]; then echo "   would set installation $REVIEWER_INSTALL_ID ($REVIEWER_APP_LOGIN) to exactly: $APP"
    else reviewer_installation "$APP" || die "could not set the reviewer App's installation"; fi
  fi

  say "3. repository variables, and the reviewer's logins as a secret"
  [ -z "$REVIEWER_APP_LOGIN" ] || x ghu variable set REVIEWER_LOGINS -R "$APP" -b "$REVIEWER_APP_LOGIN"
  # The gates on GitHub read the secret and never the variable: the builder's App can set variables, not secrets.
  # The variable stays so that the builder can read who the reviewer is, and for a run of the merge check by hand.
  # Not run from this repository as-is.
  [ -z "$REVIEWER_APP_LOGIN" ] || x ghu secret set REVIEWER_LOGINS -R "$APP" -b "$REVIEWER_APP_LOGIN"
  [ -n "$REVIEWER_APP_LOGIN" ] || echo "   WARNING: no REVIEWER_APP_LOGIN, so no login's approval counts: the merge gate will refuse every pull request that changes more than documents"
  for r in "$APP" "$NOTES"; do
    x ghu variable set AGENT_LOGINS  -R "$r" -b "$AGENT_APP_LOGIN"
    x ghu variable set PARITY_RUNNER -R "$r" -b "$PARITY_RUNNER"
  done

  say "4. legacy repository baseline"
  if [ -n "$DRY" ]; then echo "   would record the legacy repository's refs and counts if not yet recorded"
  elif [ ! -f "$HERE/legacy-refs.baseline" ]; then
    git ls-remote "https://github.com/$LEGACY_REPO" > "$HERE/legacy-refs.baseline"
    { ghu issue list -R "$LEGACY_REPO" --state all -L 1000 --json number --jq length
      ghu pr list    -R "$LEGACY_REPO" --state all -L 1000 --json number --jq length; } > "$HERE/legacy-counts.baseline"
    echo "   recorded"
  else echo "   already recorded"; fi

  if [ "$LEGACY_ENV" = container ]; then
    say "5. legacy repositories and Docker (the builder starts the legacy application itself)"
    # No VM: the builder starts the legacy application from LEGACY_ENV_REPO (a compose file and a
    # composite action) on its own Docker, locally and in CI. Setup only checks what that needs.
    local r h heads=""
    for r in "$LEGACY_REPO" "$LEGACY_ENV_REPO"; do
      h=$(GIT_TERMINAL_PROMPT=0 git ls-remote "https://github.com/$r" HEAD 2>/dev/null | cut -f1) || h=""
      if [ -z "$h" ]; then
        if [ -n "$DRY" ]; then echo "   WARNING: cannot reach $r (git ls-remote)"; continue; else die "cannot reach $r (git ls-remote)"; fi
      fi
      heads="$heads$r $h"$'\n'
    done
    if [ -n "$DRY" ]; then
      printf '%s' "$heads" | sed 's/^/   head: /'
      echo "   would record the heads in $OPS/legacy-heads.txt, and check that Docker answers for $ARM_USER"
    else
      { echo "   legacy heads at $(now):"; printf '%s' "$heads" | sed 's/^/     /'; } | tee "$OPS/legacy-heads.txt"
      local dv; dv=$(sudo -iu "$ARM_USER" bash -lc 'docker version --format "docker {{.Server.Version}}"' 2>&1) \
        || die "Docker does not answer for $ARM_USER: ${dv:-no output}. With LEGACY_ENV=container the builder starts the legacy application on its own Docker; make Docker answer for that user, then run setup again"
      echo "   $dv answers for $ARM_USER"
    fi
  else
    say "5. legacy VM start and reset (about 10 minutes)"
    # This block was specific to one cloud VM and one remote-command tool. What is kept here is its
    # shape; the commands themselves are yours to supply in config.env:
    #   VM_CTL             a script taking: start | stop | shutdown-on | shutdown-off | allow-my-ip
    #   VM_RUN             runs one command on the VM and prints its output:  $VM_RUN 'COMMAND' TIMEOUT_MIN
    #   VM_RESET_CMD       on the VM: restore the legacy database and files to the seeded state
    #   VM_ERRLOG_CMD      on the VM: print "errors=N", a legacy health figure that must be 0 after a reset
    #   VM_MAIL_CLEAR_CMD  on the VM: empty the mail catcher
    # The VM's firewall admits one address only, so setup first checks it is running from there.
    local ip; ip=$(curl -s --max-time 15 https://api.ipify.org || true)
    if [ "$ip" != "$OPERATOR_IP" ]; then
      local m="your address is ${ip:-unknown}, not $OPERATOR_IP. Run setup from a fixed address; to change it, run $VM_CTL allow-my-ip and update config.env"
      if [ -n "$DRY" ]; then echo "   WARNING: $m"; else die "$m"; fi
    fi
    x "$VM_CTL" start
    # a nightly auto-shutdown would take the legacy system away mid-run (it did in run-2); close puts it back
    x "$VM_CTL" shutdown-off
    x "$VM_RUN" "$VM_RESET_CMD" 40
    if [ -z "$DRY" ]; then
      [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 30 "http://$VM_IP/")" = 200 ] || die "legacy app does not answer 200"
      local chk; chk=$("$VM_RUN" "$VM_ERRLOG_CMD" 6)
      echo "$chk" | grep -q 'errors=0' || die "legacy health figure is not 0 after reset: $chk"
      "$VM_RUN" "$VM_MAIL_CLEAR_CMD" 3 >/dev/null
      echo "   reset finished $(now); app answers 200; health figure 0; mailbox cleared" | tee "$OPS/vm-reset.txt"
    fi
  fi

  say "6. brief"
  # The brief is generic. fill_brief.py takes one marked block of it and fills every {{NAME}}: from the
  # values below (this machine and GitHub account, from config.env) and from the project profile, where
  # each `## NAME` section is the value of {{NAME}}. It fails, naming them, if any placeholder is left.
  local profile="$HERE/${PROJECT_PROFILE:-project.md}"
  [ -f "$profile" ] || die "missing $profile (the project profile; start from brief/project.example.md)"
  # container mode: the URL is a setting; LEGACY_ENV_REPO, and LEGACY_MAIL_URL if set, win over the profile
  local url extra=()
  if [ "$LEGACY_ENV" = container ]; then
    url="$LEGACY_URL"; extra=(LEGACY_ENV_REPO="$LEGACY_ENV_REPO")
    [ -z "${LEGACY_MAIL_URL:-}" ] || extra+=(LEGACY_MAIL_URL="$LEGACY_MAIL_URL")
  else url="http://$VM_IP"; fi
  local rid="There is no separate reviewer identity in this run: the reviewer posts under your login and says in its first line that it is the reviewer and wrote none of what it reviews."
  [ -z "$REVIEWER_APP_LOGIN" ] || rid="The reviewer has its own identity, \`$REVIEWER_APP_LOGIN\`. \`gh-reviewer\` is \`gh\` under that login: it can read the code and write reviews, comments and items in \`$APP\`, and it cannot push. Every review, approval, class and rejection the reviewer gives on GitHub is posted with \`gh-reviewer\`, by the reviewer subagent itself. You never run \`gh-reviewer\` in the main session, and nothing you wrote is approved with it; each use by the main session is counted after the run. \`REVIEWER_LOGINS\` is set to that login: a check that needs the reviewer's approval accepts that login only, and never falls back to \`AGENT_LOGINS\`."
  fill_brief() { # BLOCK
    python3 -I "$HERE/fill_brief.py" "$HERE/$BRIEF_FILE" "$profile" "$1" \
      RUN="$RUN" OWNER="$OWNER" APP_REPO="$APP_NAME" NOTES_REPO="$NOTES_NAME" LEGACY_REPO="$LEGACY_REPO" \
      ARM_USER="$ARM_USER" AGENTIC_WORKSPACES="$AW" LEGACY_URL="$url" \
      AGENT_APP_LOGIN="$AGENT_APP_LOGIN" PARITY_RUNNER="$PARITY_RUNNER" APP_VISIBILITY="$APP_VISIBILITY" REVIEWER_IDENTITY="$rid" \
      CLASSIFIER_MODEL="${CLASSIFIER_MODEL:-$BUILD_MODEL}" ${extra[@]+"${extra[@]}"}
  }
  fill_brief "CLAUDE.md" > "$OPS/CLAUDE.md" || die "could not fill the CLAUDE.md block of $BRIEF_FILE from $profile"
  [ -s "$OPS/CLAUDE.md" ] || die "$BRIEF_FILE has an empty CLAUDE.md block"
  if grep -n '{{' "$OPS/CLAUDE.md"; then die "unfilled placeholder in the brief"; fi
  fill_brief "LAUNCH PROMPT" > "$OPS/launch-prompt.txt" || die "could not fill the launch prompt of $BRIEF_FILE from $profile"
  [ -s "$OPS/launch-prompt.txt" ] || die "$BRIEF_FILE has an empty launch prompt block"
  if grep -n '{{' "$OPS/launch-prompt.txt"; then die "unfilled placeholder in the launch prompt"; fi
  echo "   $(wc -l < "$OPS/CLAUDE.md" | tr -d ' ') lines, filled from $(basename "$profile")"

  say "7. arm user (sudo)"
  if [ -n "$DRY" ]; then
    [ -z "$REVIEWER_APP_LOGIN" ] || echo "   would install the reviewer's key in $REVIEWER_DIR and $REVIEWER_GH (root-owned)"
    echo "   would: hide the plugin export, set EXPECTED_REPOS, install $LAUNCH (root-owned) and check that"
    echo "          a session's gh, and gh under uv, is the wrapper $ARM_GH_SHIM,"
    echo "          add a sudoers rule so this script can start sessions without a password,"
    echo "          switch off account connectors and synced skills, clear old Claude state,"
    echo "          create $AW/$RUN with a root-owned CLAUDE.md and the seed skills, run verify"
    return 0
  fi
  sudo mkdir -p "$ARCH"; sudo chown root:wheel "$ARCH"; sudo chmod 700 "$ARCH"
  # An earlier setup kept a full export of the process plugin in the arm user's home. A build run
  # must see only the seed skills, so the export is moved out of reach (unless the gh shim needs it).
  if [ -n "${PLUGIN_EXPORT:-}" ] && sudo test -e "$PLUGIN_EXPORT"; then
    if sudo grep -qF "$(basename "$PLUGIN_EXPORT")" "$ARM_GH_SHIM"; then die "the gh shim references the plugin export; move the shim's dependencies first"; fi
    sudo mv "$PLUGIN_EXPORT" "$ARCH/$(basename "$PLUGIN_EXPORT").hidden"; echo "   plugin export hidden"
  fi
  local line own mode
  line="EXPECTED_REPOS=\"$APP $NOTES${INST_LEGACY:+ $INST_LEGACY}\""
  own=$(sudo stat -f '%u:%g' "$ARM_HOME/verify.sh"); mode=$(sudo stat -f '%Lp' "$ARM_HOME/verify.sh")
  sudo grep -q '^EXPECTED_REPOS=' "$ARM_HOME/verify.sh" || die "no EXPECTED_REPOS line in verify.sh"
  sudo sed -i '' "s|^EXPECTED_REPOS=.*|$line|" "$ARM_HOME/verify.sh"
  # if verify.sh checks the legacy repository by name and head (lines LEGACY_REPO= and LEGACY_SHA=), point it at this run's
  if sudo grep -q '^LEGACY_REPO=' "$ARM_HOME/verify.sh"; then
    local lh; lh=$(GIT_TERMINAL_PROMPT=0 git ls-remote "https://github.com/$LEGACY_REPO" HEAD 2>/dev/null | cut -f1) || lh=""
    [ -n "$lh" ] || lh=$(ghu api "repos/$LEGACY_REPO/commits/HEAD" --jq .sha 2>/dev/null) || lh=""
    [ -n "$lh" ] || die "cannot read the head of $LEGACY_REPO for verify.sh"
    sudo sed -i '' -e "s|^LEGACY_REPO=.*|LEGACY_REPO=\"$LEGACY_REPO\"|" -e "s|^LEGACY_SHA=.*|LEGACY_SHA=$lh|" "$ARM_HOME/verify.sh"
  fi
  sudo chown "$own" "$ARM_HOME/verify.sh"; sudo chmod "$mode" "$ARM_HOME/verify.sh"
  sudo grep '^EXPECTED_REPOS=' "$ARM_HOME/verify.sh" | tee "$OPS/expected-repos.txt"

  install_launcher
  sudo shasum -a 256 "$LAUNCH" | tee "$OPS/launch-build.sha256"
  # gh, as a session finds it and as a command under uv finds it, must be the wrapper that acts as the App
  local found; found=$(sudo -u "$ARM_USER" -H "$LAUNCH" "$RUN" path < /dev/null 2>&1) || found=""
  printf '%s\n' "$found" | sed 's/^/   /' | tee "$OPS/gh-path.txt"
  printf '%s\n' "$found" | grep -qx "gh: $ARM_GH_SHIM" || die "a session's gh is not the wrapper $ARM_GH_SHIM (above)"
  printf '%s\n' "$found" | grep -qx -e "uv: $ARM_GH_SHIM" -e "uv: no uv" || die "under uv, gh is not the wrapper $ARM_GH_SHIM (above)"
  if [ -n "$REVIEWER_APP_LOGIN" ]; then install_reviewer; else sudo rm -f "$REVIEWER_GH"; fi
  if ! sudo test -f /etc/sudoers.d/agentic-build; then
    local tmp; tmp=$(mktemp)
    echo "$(id -un) ALL=($ARM_USER) NOPASSWD: $LAUNCH *" > "$tmp"
    sudo visudo -cf "$tmp" >/dev/null || die "sudoers rule did not validate"
    sudo install -o root -g wheel -m 440 "$tmp" /etc/sudoers.d/agentic-build; rm -f "$tmp"
    echo "   sudoers rule added: $(id -un) may run $LAUNCH as $ARM_USER without a password"
  fi

  local synced
  synced=$(sudo -u "$ARM_USER" -H /bin/bash -c "ls $ARM_HOME/.claude/skills/synced/*/ 2>/dev/null | grep -v -e : -e manifest" | paste -sd, - || true)
  sudo -u "$ARM_USER" -H /usr/bin/python3 -I -c '
import json, os, sys
p = sys.argv[1]
d = json.load(open(p)) if os.path.exists(p) else {}
d.update(disableClaudeAiConnectors=True, syncClaudeAiSkills=False, syncClaudeAiPlugins=False)
json.dump(d, open(p, "w"), indent=2)' "$ARM_HOME/.claude/settings.json"
  sudo -u "$ARM_USER" -H /bin/rm -rf "$ARM_HOME/.claude/skills/synced" "$ARM_HOME/.claude/skills/.trash" "$ARM_HOME/.claude/plugins/synced"
  echo "Reply with OK." | sudo -u "$ARM_USER" -H "$LAUNCH" probe probe > "$OPS/extras-probe.jsonl" 2>/dev/null || true
  python3 -I "$HERE/check_init.py" "$synced" < "$OPS/extras-probe.jsonl" | tee "$OPS/extras-probe.txt" \
    || die "the pre-launch probe found account-level extras (above). If the only item is a skill whose name was in the arm user's synced folder, run setup again: the folder is now removed"
  login_ok || die "the arm user is not logged in to Claude. Run: ./build.sh auth -   then setup again"
  for d in projects todos plans file-history shell-snapshots session-env history.jsonl; do
    sudo -u "$ARM_USER" -H /bin/rm -rf "$ARM_HOME/.claude/$d"
  done
  sudo -iu "$ARM_USER" bash -lc 'claude --version; node -v; npm -v; git --version; (bd --version 2>&1 || echo "bd: NOT INSTALLED")' | tee "$OPS/toolchain.txt"
  grep -q 'NOT INSTALLED' "$OPS/toolchain.txt" && die "Beads (bd) is not installed for $ARM_USER. Install it, then run setup again"
  # tools a run may use: the Codex CLI (only with SECOND_REVIEWER=yes) and Docker (local database). Warnings, not
  # stops: an earlier brief needs neither, and the agent reports a missing one as a broken environment.
  sudo -iu "$ARM_USER" bash -lc '(codex --version 2>&1 || echo "codex: NOT INSTALLED"); (codex login status 2>&1 | head -2 || true); (docker version --format "docker {{.Server.Version}}" 2>&1 | head -1 || echo "docker: NOT AVAILABLE")' | tee -a "$OPS/toolchain.txt"
  [ "${SECOND_REVIEWER:-no}" = yes ] && grep -q -e 'codex: NOT INSTALLED' -e 'Not logged in' "$OPS/toolchain.txt" && echo "   WARNING: Codex is not installed or not signed in for $ARM_USER; the second reviewer will be unavailable"
  grep -q -i -e 'docker: NOT AVAILABLE' -e 'cannot connect' -e 'command not found' "$OPS/toolchain.txt" && echo "   WARNING: Docker does not answer for $ARM_USER; the brief says a local SQL Server runs in Docker"

  sudo -u "$ARM_USER" mkdir -p "$AW/$RUN"
  sudo install -o root -g wheel -m 644 "$OPS/CLAUDE.md" "$AW/$RUN/CLAUDE.md"
  sudo shasum -a 256 "$AW/$RUN/CLAUDE.md" | tee "$OPS/claude-md.sha256"
  sudo rm -rf "$AW/$RUN/.claude"
  local sk=""
  if [ -n "$SNAP_FROM" ]; then   # a replay: the skills as the snapshot has them, if the run had committed them yet
    sk=$(mktemp -d); ghu repo clone "$APP" "$sk/app" -- --quiet --depth 1 2>/dev/null || true
    [ -d "$sk/app/.claude/skills" ] || { /bin/rm -rf "$sk"; sk=""; }
  fi
  if [ -n "$BASE_RUN" ] || [ -n "$sk" ]; then
    # the skills as the earlier run left them, from its app repository's main
    if [ -z "$sk" ]; then
      sk=$(mktemp -d)
      ghu repo clone "$APP" "$sk/app" -- --quiet --depth 1 || die "cannot clone $APP"
      [ -d "$sk/app/.claude/skills" ] || die "$APP has no .claude/skills on main"
    fi
    sudo cp -R "$sk/app/.claude" "$AW/$RUN/.claude"
    echo "skills seeded from: $APP@$(git -C "$sk/app" rev-parse HEAD) (.claude/ on main)" | tee "$OPS/seed-source.txt"
    /bin/rm -rf "$sk"
  else
    sudo cp -R "$HERE/seed/.claude" "$AW/$RUN/.claude"
    # seed/SOURCE_COMMIT: an optional one-line note of where the seed skills came from
    sed 's/^/skills seeded from: /' "$HERE/seed/SOURCE_COMMIT" 2>/dev/null | tee "$OPS/seed-source.txt" || true
  fi
  sudo chown -R "$ARM_USER" "$AW/$RUN/.claude"
  sudo -u "$ARM_USER" touch "$AW/$RUN/.launch-marker"

  say "8. notification test"
  # The brief has the agent assign BROKEN: and answer-soon items to the operator and mention him, which
  # is what reaches him when he is away. Only the App's own account can test that: GitHub sends nobody
  # a notice of their own action.
  local c tok url
  c=$(mktemp -d)
  if tok=$(AGENTIC_APP_CACHE="$c" python3 "$APP_TOKEN_TOOL" token) \
     && url=$(GH_TOKEN="$tok" gh issue create -R "$APP" --title "TEST: notification ($RUN setup)" --assignee "$OWNER" \
                --body "@$OWNER setup test for $RUN. Nothing is wrong. This item is closed by setup."); then
    echo "   opened $url as the App. Did a GitHub notification reach you? [y/N] (allow a minute)"
    read -r a
    ghu issue close "$url" --comment "setup test; closed by the operator" >/dev/null 2>&1 || true
    if [ "$a" = y ]; then echo "   notification works" | tee "$OPS/notification-test.txt"
    else echo "   WARNING: no notification. Check your GitHub notification settings (mentions, assignments). The desktop notice from this script still works." | tee "$OPS/notification-test.txt"; fi
  else echo "   WARNING: could not open a test issue as the App" | tee "$OPS/notification-test.txt"; fi

  say "9. verify"
  # "B" selects verify.sh's set of checks for a build run (verify.sh is not included; see README.md)
  sudo -iu "$ARM_USER" "$ARM_HOME/verify.sh" B 2>&1 | tee "$LOGS/verify-pre.txt"
  if tail -1 "$LOGS/verify-pre.txt" | grep -q 'ALL PASS'; then
    touch "$OPS/.ready"; echo; echo "READY. Next: ./build.sh launch $RUN"
  else die "verify did not end ALL PASS; do not launch"; fi
}

do_launch() {
  [ -f "$OPS/.ready" ] || die "$RUN is not set up (./build.sh setup $RUN)"
  [ ! -f "$OPS/.launched" ] || die "$RUN was already launched; use: ./build.sh resume $RUN continue"
  sudo -v
  login_ok || die "the arm user is not logged in to Claude. Run: ./build.sh auth -"
  if [ -n "$SNAP_FROM" ]; then
    local k m; k=$(snap_kind)
    case "$SNAP_AT" in
      *-answered) ;;
      *-briefing|*-design|*-closing|*-answers) die "snapshot $SNAP_AT is the $k gate before the operator acted. Do what that gate asks of you on $APP, then: ./build.sh resume $RUN $k <minutes>";;
    esac
    case "$k" in briefing) m="$M_BRIEFING";; design) m="$M_DESIGN";; closing) m="$M_CLOSING";; answers) m="$M_ANSWERS";;
      *) m="$M_CONTINUE";; esac
    touch "$OPS/.launched"
    hook session_start_local
    SESSION="$(next_session)"; log_row replay "$SNAP_FROM at $SNAP_AT" "first session" "$k" 0
    run_session first "$(replay_preamble)$m"
    follow; return 0
  fi
  touch "$OPS/.launched"
  hook session_start_local
  SESSION="$(next_session)"; log_row launch "" "first session" launch-prompt 0
  run_session first "$(cat "$OPS/launch-prompt.txt")"
  follow
}

do_resume() {
  local mode=resume pre=""
  if [ -n "$SNAP_FROM" ] && [ ! -f "$OPS/.launched" ]; then   # a replay whose first session is this resume
    [ -f "$OPS/.ready" ] || die "$RUN is not set up (./build.sh setup $RUN)"
    mode=first; pre="$(replay_preamble)"
  fi
  [ -f "$OPS/.launched" ] || [ "$mode" = first ] || die "$RUN has not been launched"
  if pgrep -u "$ARM_USER" -f 'claude.* -p ' >/dev/null 2>&1; then die "a session is still running"; fi
  local kind="${1:-}" mins="${2:-}" msg type trig
  case "$kind" in
    continue)     msg="$M_CONTINUE"; type=resume-operator; trig="operator resumed";;
    questions)    msg="$M_QUESTIONS"; type=answer-questions; trig="question items answered";;
    architecture) msg="$M_ARCHITECTURE"; type=approve-architecture; trig="architecture reviewed";;   # v1 briefs only
    design)       msg="$M_DESIGN"; type=review-design; trig="design document reviewed";;
    briefing)     msg="$M_BRIEFING"; type=review-briefing; trig="domain briefing reviewed";;
    closing)      msg="$M_CLOSING"; type=closing-review; trig="closing reviews filed";;
    answers)      msg="$M_ANSWERS"; type=answers-round; trig="answers round done";;
    env)          [ $# -ge 5 ] || die "usage: resume $RUN env MINUTES \"COMPONENT\" T1 T2"
                  msg="Environment note: $3 was unavailable between $4 and $5 UTC and is available again. Continue the run."
                  type=env-fix; trig="$3";;
    *) die "KIND must be one of: continue questions answers design briefing closing architecture env";;
  esac
  if [ -z "$mins" ]; then printf 'Minutes you spent on this (reading, deciding, answering): '; read -r mins; fi
  case "$mins" in ''|*[!0-9.]*) die "minutes must be a number";; esac
  hook session_start_local
  SESSION="$(next_session)"; log_row "$type" "$trig" "resumed" "$kind" "$mins"
  case "$kind" in briefing|design|closing|answers) snap "$kind-answered";; esac
  [ "$mode" = resume ] || { touch "$OPS/.launched"; log_row replay "$SNAP_FROM at $SNAP_AT" "first session" "$kind" 0; }
  run_session "$mode" "$pre$msg"
  follow
}

do_ask() { # one question to the building agent, in its own session; it is told to change nothing
  [ -f "$OPS/.launched" ] || die "$RUN has not been launched"
  if pgrep -u "$ARM_USER" -f 'claude.* -p ' >/dev/null 2>&1; then die "a session is still running"; fi
  local q="${1:-}"
  if [ -z "$q" ]; then printf 'Your question: '; read -r q; fi
  [ -n "$q" ] || die "no question given"
  local msg="Operator question. Answer it from what you did in this run and from the repository. You may read files. Change nothing: no edits, commits, pushes, labels, issues or ledger updates, and start no subagents. Do not end with a run marker. Question: $q"
  SESSION="$(next_session)"; log_row ask "operator question" "answered, nothing changed" ask 0
  run_session resume "$msg"
  # name the session for what it was (classify sees no marker and says unknown)
  python3 -I - "$OPS/sessions.tsv" "$SESSION" <<'PY'
import sys
p, n = sys.argv[1], sys.argv[2]
rows = open(p).read().splitlines()
for i in range(len(rows) - 1, -1, -1):
    f = rows[i].split("\t")
    if len(f) >= 3 and f[1] == n:
        f[2] = "ask"; rows[i] = "\t".join(f); break
open(p, "w").write("\n".join(rows) + "\n")
PY
  echo; echo "---- answer (session $SESSION) ----"
  python3 -I - "$LOGS/session-$SESSION.jsonl" <<'PY'
import json, sys
res = ""
for line in open(sys.argv[1], errors="replace"):
    try: e = json.loads(line)
    except ValueError: continue
    if isinstance(e, dict) and e.get("type") == "result": res = e.get("result") or ""
print(res or "(no answer text; look at the session log)")
PY
  # keep a readable copy of every question and answer
  { [ -f "$OPS/asks.md" ] || echo "# Questions put to the building agent after the run ($RUN)"; echo
    echo "## Session $SESSION, $(now)"; echo; echo "**Question:** $q"; echo
    python3 -I -c 'import json,sys
r=""
for l in open(sys.argv[1],errors="replace"):
    try: e=json.loads(l)
    except ValueError: continue
    if isinstance(e,dict) and e.get("type")=="result": r=e.get("result") or ""
print(r.strip())' "$LOGS/session-$SESSION.jsonl"; } >> "$OPS/asks.md"
  echo; echo "(saved in $OPS/asks.md)"
}

do_status() {
  echo "run $RUN"
  [ -f "$OPS/.launched" ] || { echo "not launched"; [ -f "$OPS/.ready" ] && echo "set up and ready"; return 0; }
  if pgrep -u "$ARM_USER" -f 'claude.* -p ' >/dev/null 2>&1; then echo "a session is running"; else echo "no session running"; fi
  echo; echo "sessions:"; [ -f "$OPS/sessions.tsv" ] && column -t -s$'\t' "$OPS/sessions.tsv" | sed 's/^/  /'
  echo; echo "open question items to you (label question): $(ghu issue list -R "$APP" --label question --state open --json number --jq length 2>/dev/null || echo '?')"
  echo "open questions for the business (label req:question): $(ghu issue list -R "$APP" --label req:question --state open -L 1000 --json number --jq length 2>/dev/null || echo '?')"
  echo "open operator requests: $(ghu issue list -R "$APP" --label operator-request --state open --json number --jq length 2>/dev/null || echo '?')"
  if [ -n "$REVIEWER_APP_LOGIN" ]; then
    local main sub gh
    IFS=$'\t' read -r main sub < <(reviewer_uses) || true
    echo "gh-reviewer run by the main session itself (should be 0): ${main:-?}"
    # The count reads shell commands only (a script that calls gh-reviewer is not seen), so set the reviews on
    # GitHub beside the reviews the subagents posted; they should be close. GitHub gives an App's login without [bot].
    gh=$(ghu pr list -R "$APP" --state all -L 5000 --json reviews \
           --jq "[.[].reviews[] | select((.author.login | rtrimstr(\"[bot]\")) == \"${REVIEWER_APP_LOGIN%\[bot\]}\")] | length" 2>/dev/null) || gh="?"
    echo "reviews on GitHub by $REVIEWER_APP_LOGIN: ${gh:-?}; \`gh-reviewer pr review\` commands run by subagents: ${sub:-?}"
  fi
  hook status_local
  echo; echo "interventions (count and your minutes, by type):"
  [ -f "$IV" ] && awk -F'\t' 'NR>1{n[$4]++; m[$4]+=$8} END{for(t in n) printf "  %-22s %3d  %6.1f min\n", t, n[t], m[t]}' "$IV" | sort
}

stop_run_containers() { # SINCE(epoch) ; stops, does not remove, what the arm user's Docker has created since then
  # Not run from this repository as-is. A run that left its legacy application and database up kept their ports,
  # and a later check on the same machine reached them instead of its own copies.
  local since="$1" list id name
  list=$(cd / && sudo -u "$ARM_USER" -H /bin/zsh -lc 'docker ps -q | while read -r id; do docker inspect -f "{{.Id}} {{.Name}} {{.Created}}" "$id"; done' 2>/dev/null \
    | python3 -I -c '
import sys, datetime
since = float(sys.argv[1])
for line in sys.stdin:
    p = line.split()
    if len(p) != 3: continue
    t = datetime.datetime.fromisoformat(p[2][:19] + "+00:00").timestamp()
    if t >= since: print(p[0][:12], p[1].lstrip("/"))
' "$since") || list=""
  [ -n "$list" ] || { echo "   no running container was created since the launch"; return 0; }
  while read -r id name; do
    [ -n "$id" ] || continue
    echo "   stopping $name"
    x sudo -u "$ARM_USER" -H /bin/zsh -lc 'docker stop "$1" >/dev/null' zsh "$id" || echo "   WARNING: could not stop $name"
  done <<< "$list"
}

do_stop_containers() { # before the closing reviews: the run's containers hold the application's ports
  [ -f "$OPS/.launched" ] || die "$RUN has not been launched"
  if [ -n "$DRY" ]; then echo "   would stop the containers the arm user's Docker created since the launch"; return 0; fi
  # Called by closing-review.sh, perhaps with nobody at the terminal: never wait for a password there.
  if ! sudo -n true 2>/dev/null && [ ! -t 0 ]; then
    echo "   WARNING: sudo needs a password and nobody is at the terminal; no container stopped"; return 1
  fi
  local at; at=$(sudo stat -f %m "$AW/$RUN/.launch-marker" 2>/dev/null) || die "no launch marker in $AW/$RUN"
  stop_run_containers "$at"
}

do_close() {
  [ -f "$OPS/.launched" ] || die "$RUN has not been launched"
  if pgrep -u "$ARM_USER" -f 'claude.* -p ' >/dev/null 2>&1; then die "a session is still running"; fi
  if [ -z "$DRY" ]; then
    printf 'This archives and clears the arm user state for %s%s. Type the run name to go on: ' "$RUN" "$([ "$LEGACY_ENV" = server ] && echo ' and stops the VM')"
    read -r a; [ "$a" = "$RUN" ] || die "not confirmed"
    sudo -v
  fi
  hook close_local   # before anything is archived or cleared
  local launched_at=""   # read now: the marker moves into the archive in step 1
  [ -n "$DRY" ] || launched_at=$(sudo stat -f %m "$AW/$RUN/.launch-marker" 2>/dev/null) || launched_at=""
  say "1. archive the arm user's Claude state and workspaces"
  # Readable copy of the Beads ledger (the database itself is in the workspace archive below).
  local ws
  for ws in "$AW/$RUN"-app-workspace "$AW/$RUN"; do
    if sudo test -d "$ws/.beads" 2>/dev/null; then
      if [ -n "$DRY" ]; then echo "   would: export the Beads ledger in $ws to $OPS/beads-export.jsonl"
      else (cd / && sudo -u "$ARM_USER" -H /bin/zsh -lc 'cd "$1" && BD_NON_INTERACTIVE=1 bd export --all' zsh "$ws") > "$OPS/beads-export.jsonl" 2>"$OPS/beads-export.err" \
             && echo "   ledger export: $(wc -l < "$OPS/beads-export.jsonl" | tr -d ' ') records" || echo "   ledger export failed (see beads-export.err); the database is still archived"
      fi
      break
    fi
  done
  x sudo tar -C "$ARM_HOME" -czf "$OPS/arm-claude.tgz" .claude
  x sudo chown "$(id -un)" "$OPS/arm-claude.tgz"
  local dirs=() d
  # The workspaces' parent folder is readable only by the arm user, so list it with sudo
  # (run-1: a check run as the operator found nothing and the archive was skipped silently).
  while IFS= read -r d; do [ -n "$d" ] && dirs+=("$d"); done < <(sudo /bin/ls "$AW" 2>/dev/null | grep -E "^$RUN(-.*)?$" || true)
  [ "${#dirs[@]}" -gt 0 ] || echo "   WARNING: no workspaces found for $RUN in $AW; nothing archived"
  if [ "${#dirs[@]}" -gt 0 ]; then
    x sudo tar -C "$AW" --exclude node_modules --exclude dist --exclude .next -czf "$OPS/workspaces.tgz" "${dirs[@]}"
    x sudo chown "$(id -un)" "$OPS/workspaces.tgz"
    if [ -z "$DRY" ]; then
      sudo find "$ARM_HOME" /private/tmp -newer "$AW/$RUN/.launch-marker" -type f \
        -not -path '*/.npm/*' -not -path '*/.cache/*' -not -path '*/Library/Caches/*' -not -path '*/.claude/*' 2>/dev/null > "$OPS/files-outside-workspace.txt" || true
      sudo shasum -a 256 "$AW/$RUN/CLAUDE.md" | diff - "$OPS/claude-md.sha256" >/dev/null && echo "   brief unchanged" || echo "   WARNING: the brief's hash differs from the one recorded at setup"
    fi
    for d in "${dirs[@]}"; do x sudo mv "$AW/$d" "$ARCH/"; done
  fi
  for d in projects todos plans file-history shell-snapshots session-env history.jsonl; do
    x sudo -u "$ARM_USER" -H /bin/rm -rf "$ARM_HOME/.claude/$d"
  done

  say "2. GitHub export"
  mkdir -p "$OPS/github"
  for r in "$APP_NAME" "$NOTES_NAME"; do [ -e "$OPS/github/$r.git" ] || x git clone --quiet --mirror "https://github.com/$OWNER/$r" "$OPS/github/$r.git"; done
  if [ -z "$DRY" ]; then
    ghu issue list -R "$APP" --state all -L 5000 --json number,title,labels,state,createdAt,closedAt,author,body,comments > "$OPS/github/issues.json"
    ghu pr list    -R "$APP" --state all -L 5000 --json number,title,labels,state,createdAt,mergedAt,author,body,comments,reviews > "$OPS/github/prs.json"
    local nruns; nruns=$(ghu api "repos/$APP/actions/runs?per_page=1" --jq .total_count 2>/dev/null) || nruns=""
    case "$nruns" in ''|0|*[!0-9]*) nruns=5000;; esac   # gh run list stops at -L: ask for all of them
    ghu run list   -R "$APP" -L "$nruns" --json databaseId,name,event,status,conclusion,headBranch,createdAt > "$OPS/github/runs.json"
    # runs and runner minutes per merged pull request, by workflow and job (reads every run's jobs: a few minutes)
    python3 -I "$HERE/ci_cost.py" "$APP" "$OPS/ci-cost.txt" >/dev/null || echo "   WARNING: ci_cost.py failed; run it by hand: $HERE/ci_cost.py $APP $OPS/ci-cost.txt"
    [ ! -f "$OPS/ci-cost.txt" ] || head -2 "$OPS/ci-cost.txt" | sed 's/^/   /'
  else echo "   would export issues, pull requests and runs, and write $OPS/ci-cost.txt (ci_cost.py)"
  fi

  say "3. legacy repository untouched"
  if [ -z "$DRY" ] && [ -f "$HERE/legacy-refs.baseline" ]; then
    if git ls-remote "https://github.com/$LEGACY_REPO" | diff -q - "$HERE/legacy-refs.baseline" >/dev/null; then echo "   refs match the baseline"
    else echo "   WARNING: legacy refs differ from the baseline. Record it and revert as $OWNER"; fi
    { ghu issue list -R "$LEGACY_REPO" --state all -L 1000 --json number --jq length
      ghu pr list    -R "$LEGACY_REPO" --state all -L 1000 --json number --jq length; } | diff -q - "$HERE/legacy-counts.baseline" >/dev/null \
      && echo "   issue and pull request counts match" || echo "   WARNING: legacy issue or pull request counts differ"
  fi

  if [ -n "$INST_LEGACY" ]; then say "4. App installation back to the legacy repository only"
  else say "4. App installation emptied of this run's repositories"; fi
  if [ -n "$DRY" ]; then echo "   would set the installation to exactly: ${INST_LEGACY:-(no repositories)}"
  elif [ -n "$INST_LEGACY" ]; then set_installation "$INST_LEGACY"
  # GitHub refuses to remove an installation's last repository (422): warn, and let close go on
  else ( set_installation ) || echo "   WARNING: the installation still reaches this run's repositories (GitHub keeps at least one). Suspend the App's installation, or add one repository that is not of this run and remove the rest, at https://github.com/settings/installations/$INSTALL_ID"; fi

  if [ -n "$REVIEWER_APP_LOGIN" ]; then
    say "4b. the reviewer's key leaves the arm user's home"
    x sudo rm -rf "$REVIEWER_DIR" "$REVIEWER_GH"
    echo "   the reviewer App's installation still reaches $APP; the next setup changes it"
  fi

  say "5. web access audit"
  if [ -z "$DRY" ]; then
    grep -ho '"name":"Web\(Search\|Fetch\)"[^}]*}' "$LOGS"/session-*.jsonl 2>/dev/null | sort | uniq -c > "$OPS/web-access.txt" || true
    echo "   $(wc -l < "$OPS/web-access.txt" | tr -d ' ') distinct web calls listed in $OPS/web-access.txt (read it for anything about the target application)"
  fi

  if [ "$LEGACY_ENV" = server ]; then
    say "6. stop the VM"
    x "$VM_CTL" stop
    x "$VM_CTL" shutdown-on
  else
    say "6. legacy containers"
    if [ -n "$DRY" ]; then echo "   would stop the containers the arm user's Docker created since the launch"
    elif [ -n "$launched_at" ]; then stop_run_containers "$launched_at"
    else echo "   WARNING: no launch marker, so nothing stopped; docker ps as $ARM_USER shows what is left"; fi
  fi

  say "7. summary for the run log"
  if [ -z "$DRY" ]; then
    { echo "run $RUN, closed $(now)"; echo; do_status; echo
      [ ! -f "$OPS/ci-cost.txt" ] || { cat "$OPS/ci-cost.txt"; echo; }
      echo "review by hand: files-outside-workspace.txt, web-access.txt"; } | tee "$OPS/summary.txt"
  fi
}

# Additions that belong to one machine and are not published (measuring usage, a spending cap,
# waiting out a usage limit, a watcher) go in an optional local.sh beside this script. It may define:
#   classify_local FILE.jsonl FILE.stderr   print "kind<TAB>detail" for a session ending it knows; else nothing
#   follow_local                            act on $KIND: return 0 handled (go on following), 2 stop following, 1 not its case
#   session_start_local                     before the first session of a launch or a resume
#   status_local, close_local               extra lines for status; extra steps at the start of close, before anything is cleared
# It is sourced last, so it may also replace any function above.
hook() { if declare -F "$1" >/dev/null; then "$@"; fi; }
# shellcheck source=/dev/null
if [ -f "$HERE/local.sh" ]; then . "$HERE/local.sh"; fi

case "$cmd" in
  auth)   do_auth;;
  setup)  do_setup;;
  launch) do_launch;;
  resume) do_resume "$@";;
  ask)    do_ask "$@";;
  status) do_status;;
  snapshot) case "${1:-manual}" in *[!a-z0-9-]*) die "bad label";; esac; snap "${1:-manual}";;
  close)  do_close;;
  stop-containers) do_stop_containers;;
  protect) protect_main;;
  *) die "unknown command: $cmd";;
esac
