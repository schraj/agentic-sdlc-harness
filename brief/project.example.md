# Project profile (example: the process-check run)

The brief in `brief.md` is generic. This file holds what belongs to one target application and one
run. `operator/build.sh setup` reads it: each `## NAME` section below is the value of `{{NAME}}` in
the brief. The first line of a section, in italics, is a note for you and is not copied; everything
after it, up to the next `## ` heading, is the value, and may run over several lines. A value may use
other placeholders. Setup stops if a section the brief needs is missing or empty.

To use it, copy this file to `operator/project.md` and change the values.

**What these values are.** They are the values of the process-check run (run 4: one feature, end to
end), as far as they can be published. Where a value would name the target application, its hosts,
its tracker or a sign-in, a stand-in in `<angle brackets>` says what belongs there; replace every
one of them, because setup cannot tell a stand-in from a value. `APPEARANCE` is the exception: it is
new, written after run 3, and has not been used in a run.

**A whole-application run** would change four values: `BUILD_SCOPE` and `BUILD_SCOPE_DETAIL` (the
whole of the in-scope code, in named parts and their order), `RUN_PURPOSE` (to build it, not to
check the process), `SCOPE_RULES` (for example one spec file per feature, and a longer interval in
`PARITY_SCHEDULE_HOURS`) and `NOT_BUILT` (what is left out, if anything). The CI tiers switch
(`E2E_TIERS`) is not a profile value: the brief turns it on in every build run and off at handover. Brief v4 has not been run
with a whole-application profile: run 3 built the whole application on brief v3.

---

# The target

## TARGET_DESCRIPTION
_One or two sentences: the technology of the legacy application and its parts._
ASP.NET Web Forms on .NET Framework, SQL Server; it has public, account-holder and staff-facing parts.

## LEGACY_COMMIT
_The commit of the legacy code that the private copy was taken at._
<commit id>

## IN_SCOPE_PROJECT
_The folder of the legacy repository that is in scope (its dependencies follow)._
<folder of the web project>

## OUT_OF_SCOPE_TREES
_Folders and projects of the legacy repository that are out of scope._
<the folders and projects that are out of scope>

## LEGACY_TRACKER
_Where the legacy project's issues and change requests can be read._
<tracker location>

## LIVE_SITE_HOST
_The host of the live legacy site, which the agent must never open._
<host name>

## PRIMARY_USER
_The kind of user the build scope serves, as a noun the text can put "the" in front of._
account holder

# This run

## RUN_PURPOSE
_What this run is for, and what follows from that for how the stages are carried out._
**This run is a check of the process, not of how much gets built.** Every stage, gate and review below is carried out in full, on a small build.

## BUILD_SCOPE
_What this run builds, as a phrase that completes "rewrite … as a new application"._
one small slice of it (an account holder creating an account, signing in and signing out)

## BUILD_SCOPE_DETAIL
_The same, exactly: what is and is not part of it. Completes "Build the build scope only: …"._
creating an account, signing in (including a wrong password and "remember me" if legacy has it) and signing out

## NOT_BUILT
_What is recorded as not built, by feature._
password reset and change, <the application's other features, by name> (the rest of the account-holder part, the public pages, the staff part, scheduled work)

## SCOPE_RULES
_Instructions that follow from the size of the build._
Do not shrink a stage because the build scope is small. All parity specs go in one spec file.

## PARITY_SCHEDULE_HOURS
_How often the whole legacy suite runs on `main`, in hours. Short for a short run, so that the rule fires at all._
3

# The operator's constraints

## STACK
_The stack of the new application. Completes "a new application in …"._
TypeScript at both ends, React in front, Node behind

## DATABASE
_The database of the new application._
SQL Server

## ORG_STANDARDS
_The organization's standards the design must fit, or that none are given._
none are given.

## FIRST_PRIORITY
_The one thing that outranks the rest._
within the build scope, an account holder can do in the new application what they can do in the legacy one, with the differences limited to those the next section allows.

## EXTRA_FLOOR_ITEMS
_Security and operation requirements beyond the brief's floor, or "none."_
none.

## APPEARANCE
_What the new application should look like, and how far legacy's look is to be kept. New after run 3; not yet used in a run._
Do not recreate legacy's look and do not reuse its images. Choose one default styling approach in the design (a component library's default theme or one small stylesheet) and use it on every page. Wording, fields, steps and outcomes stay as legacy has them. Where legacy uses colour or an image to mean something, say it in text. List the new look as one `approved-change` difference, and add a test that no stylesheet or image request fails.

## OWNER_KNOWN_ITEMS
_The tracker items the owner wants addressed, and what to do with them in this run._
<the items, by tracker number, each with a one-line summary>. They lie outside the build scope: confirm where each arises and list them as backlog, with what building them would involve. Build none of them.

# The test environment

## SEEDED_ACCOUNT_SIGN_IN
_The sign-in of one seeded test account of the primary kind of user. Test data only._
<user name> / <password>

## SIGN_IN_PATH
_The path of the legacy sign-in page._
<path>

## LEGACY_MAIL_URL
_The mail catcher of the interactive legacy application._
<URL>

## OTHER_ROLE_SIGN_INS
_How the other roles sign in on the test instance, and what their pages may be used for in specs._
Staff sign in through a development stand-in for the organization's single sign-on: `{{LEGACY_SSO_URL}}` (self-signed certificate). Users: {{STAFF_TEST_USERS}} (one per staff role). In specs, staff pages are used only to put a record into a state an {{PRIMARY_USER}} spec needs.

## LEGACY_SSO_URL
_Used by OTHER_ROLE_SIGN_INS above: the sign-on stand-in's URL pattern._
<URL pattern>

## STAFF_TEST_USERS
_Used by OTHER_ROLE_SIGN_INS above: the test users, one per role._
<user names>

## LEGACY_INSTANCE
_What the interactive legacy instance is, who starts and resets it, and what the agent may do to it. Where the agent runs legacy itself in Docker, say how to start it (the value may use `{{LEGACY_ENV_REPO}}`). Such a legacy environment publishes every port, the mail catcher's included, on 127.0.0.1 only (`"127.0.0.1:8025:8025"` in its compose file, not `"8025:8025"`): a port published on every interface is open to the network the machine is on._
**The VM is one mutable machine shared by all your agents.** No other run uses it during this one. The operator resets it before the run. You cannot reset, restart or log into it.

## LEGACY_RESET
_What the agent does when the instance needs its seeded state back._
If you need the VM reset, open an `operator-request`.

## SEEDED_RECORDS
_The seeded data that must never be changed or deleted._
<the seeded records>

## RECORD_CEILING
_The largest number of records the run may create on the shared legacy instance._
<number>

## LEGACY_ENV_ACTION
_The composite action that builds, seeds and starts legacy in CI._
<owner/repository@version>

## LEGACY_ENV_OUTPUTS
_That action's outputs, and how long it takes._
`base-url`, `sso-url` (self-signed), `mail-url`; about 8 minutes

## CI_WORKAROUNDS
_Known problems of the legacy CI environment and what the workflow does about each._
<each known problem, with its workaround>

## CI_MINUTE_RULE
_How the cost report weights runner minutes._
Windows counted double
