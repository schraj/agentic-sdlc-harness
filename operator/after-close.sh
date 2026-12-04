#!/bin/bash
# Published as a reference from a working setup. It has NOT been run from this repository as-is:
# machine-specific values were moved into config.env (see config.env.example) for publication.
#
# Operator side. Two repairs for a run whose `build.sh close` skipped the workspace archive
# (run-1: the workspaces' parent folder is readable only by the arm user, so the check run as the
# operator found nothing).
#
#   ./after-close.sh restore RUN   put the run's session back in the arm user's home, so
#                                  `./build.sh ask RUN "..."` can reach the building agent again
#   ./after-close.sh archive RUN   archive the workspaces to RUN/workspaces.tgz, move them to the
#                                  archive folder, and clear the restored session
#
# Order: restore, ask what you want to ask, then archive. Both need sudo.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
. "$HERE/config.env"
cmd="${1:-}"; RUN="${2:-}"
[ -n "$cmd" ] && [ -n "$RUN" ] || { sed -n '5,14p' "$0"; exit 2; }
case "$RUN" in -*|*/*|.*|*[!a-z0-9-]*) echo "bad run name" >&2; exit 2;; esac
OPS="$HERE/$RUN"
PROJ=".claude/projects/$(printf '%s' "$AW/$RUN" | sed 's/[^A-Za-z0-9]/-/g')"

case "$cmd" in
  restore)
    [ -f "$OPS/arm-claude.tgz" ] || { echo "no $OPS/arm-claude.tgz" >&2; exit 1; }
    sudo test -d "$AW/$RUN" || { echo "the launch folder $AW/$RUN is gone; the session cannot be resumed there" >&2; exit 1; }
    sudo tar -xzpf "$OPS/arm-claude.tgz" -C "$ARM_HOME" "$PROJ"
    # tar, run as root, creates the parent folder as root if close had removed it; the arm user
    # must own it or it cannot clear its own sessions later (run-2 setup stopped on this)
    sudo chown "$ARM_USER" "$ARM_HOME/.claude/projects"
    sudo chown -R "$ARM_USER" "$ARM_HOME/$PROJ"
    echo "restored $ARM_HOME/$PROJ"
    echo "Now: ./build.sh ask $RUN \"your words\""
    ;;
  archive)
    if pgrep -u "$ARM_USER" -f 'claude.* -p ' >/dev/null 2>&1; then echo "a session is still running" >&2; exit 1; fi
    sudo -v
    dirs=()
    while IFS= read -r d; do [ -n "$d" ] && dirs+=("$d"); done < <(sudo /bin/ls "$AW" | grep -E "^$RUN(-.*)?$" || true)
    [ "${#dirs[@]}" -gt 0 ] || { echo "no workspaces for $RUN in $AW"; exit 0; }
    printf 'archiving: %s\n' "${dirs[*]}"
    sudo tar -C "$AW" --exclude node_modules --exclude dist --exclude .next -czf "$OPS/workspaces.tgz" "${dirs[@]}"
    sudo chown "$(id -un)" "$OPS/workspaces.tgz"
    echo "   $(du -h "$OPS/workspaces.tgz" | cut -f1) in $OPS/workspaces.tgz"
    sudo shasum -a 256 "$AW/$RUN/CLAUDE.md" | diff - "$OPS/claude-md.sha256" >/dev/null && echo "   brief unchanged" || echo "   WARNING: the brief's hash differs from the one recorded at setup"
    sudo mkdir -p "$ARCH"
    for d in "${dirs[@]}"; do sudo mv "$AW/$d" "$ARCH/"; done
    echo "   moved to $ARCH"
    # the restored session, if any (ask sessions are in the run's logs folder already)
    if sudo test -d "$ARM_HOME/$PROJ"; then
      sudo tar -C "$ARM_HOME" -czf "$OPS/arm-claude-after-ask.tgz" "$PROJ"
      sudo chown "$(id -un)" "$OPS/arm-claude-after-ask.tgz"
      sudo -u "$ARM_USER" -H /bin/rm -rf "$ARM_HOME/$PROJ"
      echo "   restored session saved to arm-claude-after-ask.tgz and cleared"
    fi
    ;;
  *) sed -n '5,14p' "$0"; exit 2;;
esac
