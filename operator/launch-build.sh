#!/bin/bash
# Published as a reference from a working setup. It has NOT been run from this repository as-is.
#
# usage: launch-build.sh <RUN> <first|resume|probe|path>   (prompt text on stdin)
# Installed by `build.sh setup` into the arm user's home, root-owned and mode 755, so the agent's
# user can run it but not change it. It runs as the arm user and cannot read config.env, so
# build.sh fills in the four @...@ values below from config.env when it installs the file.
# The process skills are in the launch directory's .claude/skills. "probe" runs in a throwaway
# directory; build.sh uses it to check the login and what a fresh session loads. "path" prints
# which gh a session finds, directly and under uv, and starts no session.
set -euo pipefail
# build.sh starts this with `sudo -u <arm user> -H`, not `sudo -i`, so that its sudoers rule matches and no
# password is asked. That leaves the caller's environment, so re-enter through the arm user's login shell once,
# from the home directory, to get that user's PATH and profile.
if [ -z "${AGENTIC_LOGIN_SHELL:-}" ]; then
  cd "$HOME" 2>/dev/null || cd /
  sh=$(dscl . -read "/Users/$(id -un)" UserShell 2>/dev/null | awk '{print $2}'); [ -x "${sh:-}" ] || sh=/bin/zsh
  AGENTIC_LOGIN_SHELL=1 exec "$sh" -lc 'exec "$0" "$@"' "$0" "$@"
fi
RUN="$1"; MODE="$2"
# The gh wrapper (which acts as the App) first on PATH, ahead of whatever the profile put there: a command the
# agent runs under `uv run` otherwise found the plain gh, which has no login.
export PATH="@ARM_GH_SHIM_DIR@:$PATH"
MODEL="@BUILD_MODEL@"
export AGENTIC_WORKSPACES="@AGENTIC_WORKSPACES@"
TOKEN_FILE="@ARM_TOKEN_FILE@"
export DISABLE_AUTOUPDATER=1
export ENABLE_CLAUDEAI_MCP_SERVERS=false
export CLAUDE_CODE_DISABLE_OFFICIAL_MARKETPLACE_AUTOINSTALL=1
# Headless sessions stop background subagents and shells 10 minutes after the main agent's last turn
# (run-1 lost a subagent's work this way, twice). Wait up to 2 hours instead.
export CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=7200000
# Subscription login for headless sessions: a long-lived token from `claude setup-token`, stored by
# `build.sh auth` in a file only the arm user can read.
if [ -r "$TOKEN_FILE" ]; then CLAUDE_CODE_OAUTH_TOKEN="$(cat "$TOKEN_FILE")"; export CLAUDE_CODE_OAUTH_TOKEN; fi
# The working setup also unlocked a dedicated, empty macOS keychain for the arm user at this point,
# so that Claude Code's keychain lookups raise no dialog in a session nobody is watching. That step
# is specific to the machine and is left out. LAUNCH_EXTRA in config.env names a file of shell lines
# that setup inserts after the next line; put such steps there.
# @LAUNCH_EXTRA@
NO_EXTRAS='{"disableClaudeAiConnectors":true,"syncClaudeAiSkills":false,"syncClaudeAiPlugins":false}'
case "$RUN" in ''|-*|*/*|.*) echo "bad run name" >&2; exit 2;; esac
case "$MODE" in
  # path: which gh a session finds, and which a command under uv finds (setup checks both are the wrapper)
  path) cd "$(mktemp -d)"; echo "gh: $(command -v gh || echo none)"
        echo "uv: $(uv run --no-project python -c 'import shutil; print(shutil.which("gh"))' 2>/dev/null || echo 'no uv')"; exit 0;;
  probe) cd "$(mktemp -d)";;
  first|resume) cd "$AGENTIC_WORKSPACES/$RUN";;
  *) echo "bad mode" >&2; exit 2;;
esac
args=(-p --permission-mode bypassPermissions --model "$MODEL" --output-format stream-json --verbose
      --settings "$NO_EXTRAS")
[ "$MODE" = resume ] && args+=(--continue)
prompt="$(cat)"
exec claude "${args[@]}" "$prompt"
