# evidence-gate action

Runs `skills/contract/scripts/evidence_gate.py gate` in CI on every contract the pull request adds since its merge base, and every one it reopens (`.agent/contracts/<item>.yaml`; a reopened contract gains or changes a criterion, and its evidence gains an entry for that criterion; a comment, a title or a mode change does not count; it fails when there is none): every criterion must have acceptable evidence in `.agent/evidence/<item>.yaml`, every cited test must have **passed in this run** (from your JUnit reports), the tier can't be below what `.agent/risk.yaml` requires for the changed files, and a full-tier contract needs the `contract-approved` label added by a human (one label signs off every full-tier contract of the pull request) or an APPROVED review on its design PR. Writes a per-criterion table per contract to the job summary. The input `contract` (with `evidence`) gates that one file instead.

```yaml
# .github/workflows/evidence-gate.yml
on:
  pull_request:
    types: [opened, synchronize, reopened, ready_for_review, labeled, unlabeled]
permissions:
  contents: read
  pull-requests: read
  issues: read
jobs:
  test-and-gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }          # the gate diffs against the PR base
      # … your build and tests, writing JUnit XML, e.g.:
      - run: pytest --junitxml=reports/junit.xml
      - uses: ./.agentic/actions/evidence-gate   # vendored into the repository by the ci-pipeline skill
        if: ${{ !cancelled() }}            # gate even when tests fail, so the summary shows which criteria
        with:
          junit: "reports/**/*.xml"
          agent-logins: my-agent-bot      # the account(s) your agent pushes and labels as
          design-approvers: your-login    # design-gated builds: whose APPROVED review on the design PR signs off
```

Make the job a required status check in branch protection.

**Sign-off is only as strong as identity separation.** The gate trusts that `agent-logins` lists every account the agent can act as. If the agent uses a person's own token, it could add the label as that person; give the agent its own bot account or GitHub App.

**Known limit:** editing the contract after sign-off doesn't remove the label. Reviewers should remove it when a full-tier contract changes (the change shows in the PR diff).
