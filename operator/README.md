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
run's application repository, its notes repository, and the legacy code, read-only in practice.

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
| `build.sh` | The driver: `setup`, `launch`, `resume`, `ask`, `status`, `close`, `auth`. Usage at the top of the file. `DRY=1` prints what `setup` and `close` would change |
| `launch-build.sh` | Starts one headless session as the arm user. Installed root-owned in the arm user's home by `setup` |
| `closing-review.sh` | The closing reviews at the closing-review gate (see `../review/README.md`). The reviewers' rubric and prompts are not included |
| `after-close.sh` | Two repairs after a close: put a closed run's session back so the agent can still be asked a question, and archive its workspaces |
| `fill_brief.py` | Fills one marked block of the brief from the project profile and the values `build.sh` passes it. Standard library only |
| `config.env.example` | Every machine- and target-specific value the scripts read, with a comment each |

A run named `RUN` keeps its state in `operator/RUN/` (logs, session list, interventions, exports).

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
- The scripts that control and reset the legacy VM (`VM_CTL`, `VM_RUN` and the three commands).

## Known limits

- **Use a dedicated GitHub App.** `setup` and `close` set the App's installation to exactly the run's
  repositories, removing every other repository from it.
- **`setup` installs a passwordless `sudo` rule** that lets the operator run the launcher as the arm
  user. `close` does not remove it.
- `build.sh` refuses to run unless `ARM_HOME` and the workspace root are set and `ARM_USER` is not
  the user running it.
- macOS only as written (`osascript`, `stat -f`, `sudo -iu`).
- The closing reviewers run as the operator's user, so "read nothing outside your folder" is an
  instruction to them, not a wall.
- Branch protection is not set on the run's repositories; the merge rule is the agent's to keep and
  is checked afterwards.
