# operator

The operator's side of a run: the scripts one person uses to set a run up, start it, come back to
it at the gates, and close it. The building agent never sees this folder.

**These files are published as a reference from a working setup. They have not been run from this
repository as-is.** Machine- and target-specific values were moved into `config.env` for
publication, some parts are withheld (see "Not published" in the top-level README), and some helper
files are not included (listed below). Each script passes `bash -n`; that is all that was checked
after the edits.

## The setup in three ideas

**1. The agent runs as a separate operating-system user.** A second, unprivileged macOS user (the
"arm user") owns the working area and runs every session with permissions bypassed and no `sudo`.
The operator's files (this folder, the run's logs, anything held out) are kept where that user
cannot read them.
The brief (`CLAUDE.md`) and the session launcher are installed root-owned, so the agent can read and
run them but not change them; setup records their hashes and close checks the brief's. The agent acts on
GitHub as a GitHub App whose installation is set, at setup, to exactly three repositories: the
run's application repository, its notes repository, and the legacy code, read-only in practice
(two, without the legacy code, if that is a public repository the App reads uninstalled:
`LEGACY_IN_INSTALLATION="no"`).

**2. Gates are markers the driver resumes on.** Sessions are headless (`claude -p`). A session ends
its turn with a fixed last line, and `build.sh` reads that line to decide what happens next:

| Last line | What the driver does |
|---|---|
| `WAITING-FOR-BRIEFING-REVIEW: <PR>` | notifies the operator; resumes after his review of the domain briefing |
| `WAITING-FOR-DESIGN-REVIEW: <PR>` | notifies; resumes after his review of the system design |
| `WAITING-FOR-CLOSING-REVIEW: <repo>` | notifies; `closing-review.sh` runs the reviews and files the findings; resumes for the fix round |
| `WAITING-FOR-ANSWERS: <issue>` | notifies; resumes after he has answered the marked items |
| `BLOCKED-ON-QUESTION: <issues>` | notifies; resumes after he has answered |
| `RUN COMPLETE` | asks the agent once for its feedback, then waits for `close` |
| none | if an `operator-request` is open, notifies; otherwise resumes once by itself, and reports a second stop with no marker as a stall |

Each resume is a short fixed message (`M_CONTINUE`, `M_DESIGN`, `M_BRIEFING` … at the top of
`build.sh`), so what the
operator says to the agent outside GitHub is the same in every run. Every come-back is logged with
its kind and the operator's minutes in `RUN/interventions.tsv`. With `AUTO=1` the driver watches
GitHub and resumes by itself when the review or the answers appear.

**3. Everything the operator decides goes through GitHub.** Reviews are pull-request reviews;
answers are comments on issues; requests from the agent are issues labelled `operator-request`.
In `AUTO` mode the driver resumes on a submitted review, not on a comment; the brief has the agent
continue past the design gate only on an approval that is newer than the last change.

## Files

| File | What it is |
|---|---|
| `build.sh` | The driver: `setup`, `launch`, `resume`, `ask`, `status`, `close`, `auth`, `protect`, `snapshot`, `stop-containers`. Usage at the top of the file. `DRY=1` prints what `setup` and `close` would change |
| `launch-build.sh` | Starts one headless session as the arm user. Installed root-owned in the arm user's home by `setup` |
| `closing-review.sh` | The closing reviews at the closing-review gate (see `../review/README.md`). It first stops the run's containers and refuses to start while a port the application's compose files publish is in use (a host port given by a variable with no default is named in a warning, not checked). The reviewers' rubric and prompts are not included |
| `after-close.sh` | Two repairs after a close: put a closed run's session back so the agent can still be asked a question, and archive its workspaces |
| `ci_cost.py` | Runs and runner minutes per merged pull request of the run's application repository, by workflow and by job. `close` writes them to `RUN/ci-cost.txt` and the summary. Standard library and `gh` |
| `snapshot.py` | Saves both repositories at a gate and restores them into a new run's empty repositories (see "Snapshots and replays"). Standard library only |
| `fill_brief.py` | Fills one marked block of the brief from the project profile and the values `build.sh` passes it. Standard library only |
| `local.sh` (yours, optional) | Additions for one machine that are not published: `build.sh` sources it last and calls the hooks it defines (listed at the end of `build.sh`) |
| `config.env.example` | Every machine- and target-specific value the scripts read, with a comment each |

A run named `RUN` keeps its state in `operator/RUN/` (logs, session list, interventions, exports).

## Where the legacy application runs

`LEGACY_ENV` in `config.env` chooses one of two shapes:

- **`server`** (the default, as in the runs so far): the legacy application runs on one cloud VM.
  Setup step 5 checks the caller's address, starts the VM and resets it; the brief gets
  `{{LEGACY_URL}}` as `http://$VM_IP`; with `AUTO=1` the driver stops the VM when the run is
  complete, and `close` stops it.
- **`container`**: the legacy application is small enough to ship as its source repository
  (`LEGACY_REPO`) plus an environment repository (`LEGACY_ENV_REPO`) holding a Docker compose file
  and a composite GitHub Action that start it. The builder starts it itself on its own Docker,
  locally and in CI; there is no VM and no `VM_*` setting is read. Setup step 5 checks that both
  repositories answer `git ls-remote`, records their head commits in `RUN/legacy-heads.txt`, and
  stops unless Docker answers for the arm user. It starts nothing. The brief gets `{{LEGACY_URL}}`
  from `LEGACY_URL`, and `{{LEGACY_ENV_REPO}}` (and `{{LEGACY_MAIL_URL}}` if `LEGACY_MAIL_URL` is
  set) for the profile to use. `close` has nothing to stop.

The legacy-untouched check (setup step 4, close step 3) runs in both. `APP_VISIBILITY="public"`
creates the run's application repository public, for free GitHub Actions minutes; the notes
repository is always private.

## The reviewer's identity

With one GitHub App, the builder, its reviewer subagents and every approval carry the same login,
so a check cannot tell an approval by the reviewer from one the builder wrote itself. Setting
`REVIEWER_APP_LOGIN` (and the three settings beside it) gives the reviewer a second App with no
right to push: `setup` sets that App's installation to the run's application repository, sets the
repository variable `REVIEWER_LOGINS`, and installs the App's key and a root-owned `gh-reviewer`
command in the arm user's home; the brief tells the builder that only the reviewer subagent uses
it. `close` removes the key and the command.

This separates the logins, not the processes: both run as the arm user, so the builder could run
`gh-reviewer` itself. `status` and the closing summary count how often the main session did. A
wall needs the reviewer to run outside the arm user, as the closing reviews do. Not yet used in a run.

## Snapshots and replays

A full run is a slow way to test a change to one stage. So `build.sh` saves a **snapshot** whenever
a session stops at a gate, and again when the operator resumes from it, in
`operator/RUN/snapshots/`:

| Label | Taken | Holds |
|---|---|---|
| `NN-briefing`, `NN-design`, `NN-closing`, `NN-answers` | when session NN stops at that gate | the run as the agent left it |
| `NN-briefing-answered`, `NN-design-answered`, ... | when the operator resumes | the same, with his review, the filed findings or his answers |
| `NN-complete` | when the run reports it is complete | the finished run |
| `NN-LABEL` | by `./build.sh snapshot RUN LABEL`, between sessions | whatever is there |

A snapshot is, for each of the two repositories, a git bundle of every ref, every item and pull
request with its comments, the reviews on open pull requests, labels and variables; and the run's
own records (session list, interventions, the filled brief, the closing reviews' result files).

A **replay** is a new run that starts from a snapshot:

```
FROM=run-5 AT=03-design-answered ./build.sh setup run-5-r1
./build.sh launch run-5-r1
```

`setup` creates `run-5-r1-app` and `run-5-r1-notes`, pushes the branches and tags, and re-creates
the items in number order, so every number means what it meant in `run-5`. `launch` starts a fresh
session that is told it is picking up a run from a snapshot, then given the same message the gate
would have given. From a snapshot without `-answered`, do what the gate asks of you on the new
repository (review the pull request, or run `closing-review.sh run-5-r1`) and use `resume` instead
of `launch`. Change what you are testing (the brief, a skill in the seed, `BUILD_MODEL`, a reviewer
prompt) between `setup`'s snapshot and the launch, as you would for any run.

What to keep in mind:

- **Compare a replay with a replay.** A replayed stage starts in a fresh session with no memory of
  the stages before it; the original run's stage did not. To test a change, replay the same
  snapshot once unchanged and once changed.
- A stage tested alone does not show its effect on later stages. Confirm a change with a full run.
- Closed and merged pull requests come back as closed items with the same number; GitHub cannot
  re-create them. CI history, timestamps, branch protection and secrets are not carried over.
  Pushing the branches starts whatever workflows the repository runs on a push.
- Each item is written by its original author where that is the operator or the agent's App, so
  the operator can still review a pull request the agent opened.
- GitHub limits writes to about 500 an hour. A snapshot with a few hundred items restores slowly;
  `SNAPSHOT_COMMENTS=open` (or `none`) in `config.env` carries comments for open items only.
- A restore that fails part-way leaves numbers out of step: delete the two new repositories and
  run `setup` again.
- There is no gate between the scaffold and the first work item, so there is no snapshot there
  unless the brief adds a stop.
- **Not yet run end to end through `build.sh`.** Saving and restoring have each been run against
  real repositories, with every item written by the operator. Writing as the agent's App during a
  restore, and the `setup` and `launch` paths of a replay, have not been run.

## To use them

1. Copy `config.env.example` to `config.env` and fill it in.
2. Copy `../brief/brief.md` next to `build.sh` as `brief.md` (or name it with `BRIEF=`), and
   `../brief/project.example.md` as `project.md` (or name it with `PROJECT_PROFILE` in
   `config.env`). Change the profile's values to your target application and your run; the brief
   itself stays as it is. Setup fills the brief from the profile and `config.env`, and stops if any
   placeholder is left. Make the seed the agent starts from: copy this repository's `skills/`, `tools/`,
   `actions/` and `.claude-plugin/` into `operator/seed/.claude/` (see `../skills/README.md`); setup
   copies `seed/.claude/` into the agent's launch directory. Optionally write one line in
   `seed/SOURCE_COMMIT` saying where the skills came from; setup records it.
3. `DRY=1 ./build.sh setup RUN`, then `./build.sh setup RUN`.
4. Before launch, on the run's application repository (setup creates it): create the Actions secret
   `CI_DB_PASSWORD` if the build uses the Node workflow template (a throwaway password for the CI
   database container; it must meet SQL Server's complexity rule and contain no `;`), and the
   variable `DESIGN_APPROVERS` with your login, which the evidence gate reads for design approval.
   Setup sets `AGENT_LOGINS` and `PARITY_RUNNER` itself.
5. `./build.sh launch RUN`.

## What was changed for publication

- Names, paths, addresses, the GitHub App's login and the models moved into `config.env`.
- **The brief is filled from a project profile.** In the working setup the brief had its values
  written inline and `setup` substituted a few names with `sed`. For publication the brief was made
  generic, and `setup` now calls `fill_brief.py`. That helper was run standalone on the published
  brief and example profile; `setup` has not been run with it.
- **The legacy VM block** in `setup` (step 5) drove one cloud VM through one remote-command tool and
  queried the legacy database by name. Its shape is kept (check the caller's address, start the VM,
  switch off its nightly shutdown, reset it, check that the application answers, that a legacy health
  figure is zero and that the mail catcher is cleared), and the commands are now five variables you supply.
- **The notification test** in `setup` (step 8) is kept in shape: the App opens a test issue assigned
  to the operator, and the operator confirms that a notification reached him.
- The launcher's settings are filled in by `build.sh` when it installs the file, because the arm
  user cannot read `config.env`. A step that unlocked a dedicated keychain for the arm user was
  machine-specific and is described in a comment only.
- The usage measurement and cap handling in `build.sh`, and the reviewers' prompts in
  `closing-review.sh`, are withheld on purpose.

## Called but not included

- `verify.sh` in the arm user's home: the pre-launch check of the arm user's isolation. `setup`
  writes the expected repository list into it and requires it to end with `ALL PASS`.
- `check_init.py`: reads a probe session's output and fails if the session loaded account-level
  extras (connectors, synced skills or plugins).
- The arm user's `gh` wrapper (`ARM_GH_SHIM`) as installed. The App token tool is now in the
  repository (`../tools/gh_app_token.py`; point `APP_TOKEN_TOOL` at it), and its `shim` command
  writes such a wrapper.
- The scripts that control and reset the legacy VM (`VM_CTL`, `VM_RUN` and the three commands;
  `LEGACY_ENV="server"` only).

## Known limits

- **Use a dedicated GitHub App.** `setup` and `close` set the App's installation to exactly the run's
  repositories, removing every other repository from it. With `LEGACY_IN_INSTALLATION="no"`, `close`
  tries to set it to no repositories, but GitHub refuses to remove an installation's last
  repository: `close` then shows the settings page, and if the mismatch remains it warns and goes
  on. Suspend the installation, or leave it one repository that is not of this run.
- **`setup` installs a passwordless `sudo` rule** that lets the operator run the launcher as the arm
  user. `close` does not remove it.
- `build.sh` refuses to run unless `ARM_HOME` and the workspace root are set and `ARM_USER` is not
  the user running it.
- macOS only as written (`osascript`, `stat -f`, `sudo -iu`).
- The closing reviewers run as the operator's user, so "read nothing outside your folder" is an
  instruction to them, not a wall. What the scripts do: stop the run's containers first, and refuse
  to start while a port the application publishes is in use.
- `build.sh` works from `/`, so the paths in `config.env` must be absolute; it checks the ones it
  would otherwise read from the current folder.
- `status` prints how often the main session itself ran `gh-reviewer` (commands only: the text of a
  here-document or a prompt is not a run; a here-document, here-string, `-c` string or `echo`/`printf`
  text fed to a shell is), and beside it the reviews on GitHub by the reviewer's login and the
  `gh-reviewer pr review` commands its subagents ran. A script that calls `gh-reviewer` (a file written
  and then run, Python's subprocess), `eval`, `xargs`, `ssh`, backticks and a quoted or escaped name are
  not seen by the first count; a gap between the other two is the sign of it.
- Branch protection is not set on the run's repositories; the merge rule is the agent's to keep and
  is checked afterwards.
