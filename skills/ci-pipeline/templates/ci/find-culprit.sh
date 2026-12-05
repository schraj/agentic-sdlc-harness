#!/usr/bin/env bash
# Find the commit that broke tests on main (the ci-pipeline skill, "When main is red").
#
#   ci/find-culprit.sh LAST_GREEN_SHA BAD_SHA -- <playwright arguments selecting the failing tests>
#   e.g. ci/find-culprit.sh 1a2b3c4 HEAD -- specs/orders/cancel.spec.ts --grep "S-02\.01\.03"
#
# Bisects the commits after LAST_GREEN_SHA up to BAD_SHA (git bisect run), running only the given tests on the new
# target. At each commit: install (only when the lock file changed), build, then ci/start-app.sh on a port and a
# database of its own (APP_PORT, DB_NAME, APP_PIDFILE: the hook's contract, see the skill), the tests, and a stop of
# exactly the processes the hook recorded. A commit that does not build or start is skipped. BAD_SHA is tried first:
# if the tests pass there, there is nothing to search (a flaky test or the environment) and it stops.
#
# A database server must answer as ci/start-app.sh expects (ci/wait-db.sh is run once if it exists); every step uses a
# fresh database on it. The `new` target in e2e/targets.json must read its address from NEW_BASE_URL (baseURLEnv).
# Run it in a clone of its own: it checks out each commit. It refuses a dirty working tree; at the end, whatever
# happens, it stops what it started, ends the bisect and puts back the branch you were on.
#
# Settings (environment): CULPRIT_APP_PORT=3900  CULPRIT_DB_PREFIX=culprit  CULPRIT_START_TIMEOUT=300 (seconds)
#   CULPRIT_INSTALL="npm ci"  CULPRIT_LOCKFILE=package-lock.json  CULPRIT_BUILD="npm run build"  E2E_DIR=.
#   CULPRIT_LOGS (default: a new temporary folder, printed).
# Exit status: 0 the first bad commit was found and printed; 1 it could not be found; 2 usage, dirty tree or busy port.
set -uo pipefail

APP_PORT_C="${CULPRIT_APP_PORT:-3900}" DB_PREFIX="${CULPRIT_DB_PREFIX:-culprit}" START_TIMEOUT="${CULPRIT_START_TIMEOUT:-300}"
INSTALL="${CULPRIT_INSTALL:-npm ci}" LOCKFILE="${CULPRIT_LOCKFILE:-package-lock.json}" BUILD="${CULPRIT_BUILD:-npm run build}"
E2E_DIR="${E2E_DIR:-.}"

# --- one bisect step, run by `git bisect run` from a copy of this file outside the working tree ---
if [ "${1:-}" = "--step" ]; then
  shift; [ "${1:-}" = "--" ] && shift
  state="$CULPRIT_STATE" logs="$CULPRIT_LOGS"
  sha=$(git rev-parse --short HEAD) n=$(( $(cat "$state/n" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$state/n"
  log="$logs/step-$n-$sha.log" pids="$state/pids-$n"
  echo "find-culprit: step $n at $sha $(git log -1 --format=%s HEAD) (log: $log)" >&2
  lock=$(git hash-object "$LOCKFILE" 2>/dev/null || echo none)
  if [ "$lock" != "$(cat "$state/lock" 2>/dev/null)" ]; then
    bash -c "$INSTALL" >"$log" 2>&1 || { echo "find-culprit: install failed at $sha: skipped" >&2; rm -f "$state/lock"; exit 125; }
    echo "$lock" > "$state/lock"
  fi
  bash -c "$BUILD" >>"$log" 2>&1 || { echo "find-culprit: build failed at $sha: skipped" >&2; exit 125; }
  # The environment, with a time limit: a start that hangs is skipped, not waited for.
  APP_PORT="$APP_PORT_C" DB_NAME="${DB_PREFIX}_${n}_${sha}" APP_PIDFILE="$pids" ci/start-app.sh >>"$log" 2>&1 &
  starter=$!
  for _ in $(seq 1 "$START_TIMEOUT"); do kill -0 "$starter" 2>/dev/null || break; sleep 1; done
  if kill -0 "$starter" 2>/dev/null; then kill "$starter" 2>/dev/null; started=timeout; else wait "$starter"; started=$?; fi
  status=125
  if [ "$started" = 0 ]; then
    ( cd "$E2E_DIR" && NEW_BASE_URL="http://localhost:$APP_PORT_C" npx playwright test --project new --reporter list "$@" ) >>"$log" 2>&1
    case $? in 0) status=0 ;; 1) status=1 ;; *) status=125 ;; esac   # 1: tests failed; anything else: could not run
    # A test that does not exist yet at this commit cannot say good or bad.
    [ $status = 1 ] && grep -q 'No tests found' "$log" && status=125
  else
    [ "$started" = timeout ] && why="not within ${START_TIMEOUT} s" || why="ci/start-app.sh exited $started"
    echo "find-culprit: the app did not start at $sha ($why): skipped" >&2
  fi
  # Stop exactly what the hook recorded, by process id.
  [ -f "$pids" ] && while read -r p; do [ -n "$p" ] && kill "$p" 2>/dev/null; done < "$pids"
  [ -s "$pids" ] || echo "find-culprit: ci/start-app.sh recorded no process ids in APP_PIDFILE; the app may still hold port $APP_PORT_C" >&2
  echo "find-culprit: step $n at $sha: $([ $status = 0 ] && echo pass || { [ $status = 1 ] && echo FAIL || echo skipped; })" >&2
  exit $status
fi

# --- the search ---
usage() { sed -n '2,22p' "$0" | sed 's/^# \{0,1\}//' >&2; exit 2; }
[ $# -ge 3 ] && [ "$3" = "--" ] || usage
GOOD="$1" BAD="$2"; shift 3
[ $# -ge 1 ] || { echo "find-culprit: name the failing tests after --" >&2; exit 2; }
cd "$(git rev-parse --show-toplevel)" || exit 2
GOOD=$(git rev-parse --verify "$GOOD^{commit}") || exit 2
BAD=$(git rev-parse --verify "$BAD^{commit}") || exit 2
[ -z "$(git status --porcelain)" ] || { echo "find-culprit: the working tree has changes; commit or stash them first" >&2; git status --short >&2; exit 2; }
git merge-base --is-ancestor "$GOOD" "$BAD" || { echo "find-culprit: $GOOD is not an ancestor of $BAD" >&2; exit 2; }
[ "$GOOD" != "$BAD" ] || { echo "find-culprit: no commits between the two" >&2; exit 2; }
[ -x ci/start-app.sh ] || { echo "find-culprit: ci/start-app.sh is missing or not executable" >&2; exit 2; }
if (exec 3<>"/dev/tcp/127.0.0.1/$APP_PORT_C") 2>/dev/null; then echo "find-culprit: port $APP_PORT_C is in use; set CULPRIT_APP_PORT" >&2; exit 2; fi
git rev-parse --verify -q refs/bisect/bad >/dev/null && { echo "find-culprit: a git bisect is already running here" >&2; exit 2; }

ORIG=$(git symbolic-ref -q --short HEAD || git rev-parse HEAD)
export CULPRIT_STATE; CULPRIT_STATE=$(mktemp -d)
export CULPRIT_LOGS="${CULPRIT_LOGS:-$(mktemp -d)}"; mkdir -p "$CULPRIT_LOGS"
export CULPRIT_APP_PORT="$APP_PORT_C" CULPRIT_DB_PREFIX="$DB_PREFIX" CULPRIT_START_TIMEOUT="$START_TIMEOUT"
export CULPRIT_INSTALL="$INSTALL" CULPRIT_LOCKFILE="$LOCKFILE" CULPRIT_BUILD="$BUILD" E2E_DIR
cp "$0" "$CULPRIT_STATE/step.sh"; chmod +x "$CULPRIT_STATE/step.sh"

cleanup() {
  trap - EXIT INT TERM
  for f in "$CULPRIT_STATE"/pids-*; do [ -f "$f" ] && while read -r p; do [ -n "$p" ] && kill "$p" 2>/dev/null; done < "$f"; done
  git bisect reset >/dev/null 2>&1
  git checkout -q "$ORIG" 2>/dev/null
  rm -rf "$CULPRIT_STATE"
  echo "find-culprit: back on $ORIG (rebuild it before using it); logs in $CULPRIT_LOGS" >&2
}
trap cleanup EXIT
trap 'exit 130' INT TERM

echo "find-culprit: $(git rev-list --count "$GOOD..$BAD") commit(s) after ${GOOD:0:10} up to ${BAD:0:10}; tests: $*" >&2
[ -x ci/wait-db.sh ] && { ci/wait-db.sh >"$CULPRIT_LOGS/wait-db.log" 2>&1 || { echo "find-culprit: no database server answers (ci/wait-db.sh)" >&2; exit 1; }; }

git checkout -q --detach "$BAD"
"$CULPRIT_STATE/step.sh" --step -- "$@"; s=$?
if [ $s = 0 ]; then echo "find-culprit: the tests pass at ${BAD:0:10}: nothing to search (a flaky test, or the environment?)" >&2; exit 1; fi
if [ $s != 1 ]; then echo "find-culprit: could not run the tests at ${BAD:0:10}; see the log" >&2; exit 1; fi

git bisect start "$BAD" "$GOOD" >"$CULPRIT_LOGS/bisect-start.log" 2>&1 || { echo "find-culprit: git bisect start failed:" >&2; cat "$CULPRIT_LOGS/bisect-start.log" >&2; exit 1; }
git bisect run "$CULPRIT_STATE/step.sh" --step -- "$@" > "$CULPRIT_LOGS/bisect.log" 2>&1
first=$(sed -n 's/^\([0-9a-f]\{40\}\) is the first bad commit$/\1/p' "$CULPRIT_LOGS/bisect.log" | head -n1)
grep '^find-culprit:' "$CULPRIT_LOGS/bisect.log" >&2
if [ -z "$first" ]; then
  echo "find-culprit: no single first bad commit (skipped commits?); the end of git bisect's output:" >&2
  tail -n 15 "$CULPRIT_LOGS/bisect.log" >&2; exit 1
fi
echo "first bad commit: $(git log -1 --format='%H %s' "$first")"
echo "steps: $(cat "$CULPRIT_STATE/n" 2>/dev/null || echo 0); commits covered: $(git rev-list --count "$GOOD..$BAD")"
