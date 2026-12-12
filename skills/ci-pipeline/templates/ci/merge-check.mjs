#!/usr/bin/env node
// The merge rule (the brief, "The merge rule"), checked for one pull request. Run it by itself and act on its exit
// status: 0 may merge, 1 may not (it prints why), 2 usage.
//   node ci/merge-check.mjs <pull request number>
// What decides a merge is the commit status `merge-gate` on the pull request's head commit, which the workflow
// .github/workflows/merge-gate.yml sets by running this script on GitHub, from the default branch:
//   MERGE_GATE=1 node ci/merge-check.mjs --all-open --status
// judges every open pull request and writes the status on each head: success, failure (the first reason), or pending
// while a check is still running. A status sits on a commit, not on a pull request: when several open pull requests
// share a head, the status written for it is the worst of their verdicts, whatever order they are judged in. A run by
// hand reports the same rule and sets nothing.
// Checks, on the pull request's head commit:
//   0. the pull request's base is the repository's default branch: one into another branch is refused, never passed
//      (its verdict would otherwise land on a head that a pull request into the default branch may share);
//   1. every check run has completed, none failed or was cancelled, and the required ones passed: the job `checks`
//      alone for a pull request that changes only documents (rule 5's documents; the pipeline skips every other job
//      for it), REQUIRED_CHECKS for any other;
//      only the newest workflow run of each workflow on the head counts (a run that a newer run on the same commit
//      replaced, as the pull-request concurrency group does when a label is added, leaves cancelled check runs that
//      say nothing);
//   2. a pull request that changes the suite (e2e/ or the Playwright config) has a passing legacy job, every shard.
//      With LEGACY_EVERY_PR=on, for a pipeline that runs the whole legacy suite on every pull request, every pull
//      request that changes more than documents needs it;
//   3. the last scheduled run on main is green (none yet counts as green; a run that failed only on infrastructure,
//      a failed step named "infra: …", does not count and the one before it decides); when it is red, only a pull
//      request labelled parity-full with a passing legacy job on its own head may merge;
//   4. no open "BROKEN: main is red" item, unless labelled fixes-main;
//   5. a pull request that changes more than documents has an APPROVED review by a login in REVIEWER_LOGINS on its
//      head commit. A file counts by its new path and, when renamed, by its old one (a code file moved into docs/ is
//      code; a pull request that changes more files than GitHub lists is code). Documents are the paths in UNREVIEWED_PATHS (docs/, AGENTS.md, CLAUDE.md, FINAL-REPORT.md: what
//      the brief does not count as a code change); everything else is reviewed: code, tests, their configuration,
//      package.json, a gate. A file in REVIEWED_LISTS (the exceptions file, the pending allow-list, the switch check's
//      allow-list ci/switch-allowed.txt) needs the review wherever it lives. A new commit needs a new review: only a review on the head counts, and of the reviewer's
//      reviews on the head the latest that is not a plain comment decides (a later request for changes, or a dismissal,
//      withdraws an approval);
//   6. a pull request that changes a gate changes nothing else. Allowed beside a gate: the gate's own tests (test/),
//      its wiring (package.json, package-lock.json) and .agent/, where the work item keeps its contract. The first
//      pipeline is exempt: it lands with the scaffold it tests (a pull request whose base has no
//      .github/workflows/ci.yml). The reviewed lists are not gates here, ci/switch-allowed.txt included although it
//      sits under ci/: an entry travels with the spec or the line it names, in the work item's pull request (the brief,
//      "The merge rule"; a switch-check entry that matches nothing fails that check, so it cannot land first), and
//      needs only the review of rule 5, as the spec does.
// Settings (env), each a comma-separated list unless said otherwise; unset or empty means the default below.
// Who can set them: whoever runs the script. So under MERGE_GATE=1 the five lists (REQUIRED_CHECKS, GATE_PATHS,
// REVIEWED_LISTS, GATE_COMPANIONS, UNREVIEWED_PATHS) are not read from the environment at all: the defaults in this file stand, and a
// project that needs others changes them here, in a gate pull request the reviewer approves. E2E_DIR and
// LEGACY_EVERY_PR are read, because the workflow file on the default branch sets them; REVIEWER_LOGINS is read from
// the environment only (the workflow passes the repository secret), never looked up as a repository variable.
//   MERGE_GATE         `1` on GitHub, set by the merge-gate workflow
//   GITHUB_REPOSITORY  owner/repository; unset: the repository of the current checkout (`gh repo view`)
//   REVIEWER_LOGINS    the reviewer's logins; unset, by hand only: the repository variable of that name
//   REQUIRED_CHECKS    rule 1: the check runs that must have passed on a pull request that changes more than documents
//   LEGACY_EVERY_PR    rule 2: `on` when every pull request must have a passing legacy job
//   E2E_DIR            the folder that holds e2e/ and the Playwright config ('.' by default), as in the workflow
//   GATE_PATHS         rule 6: what counts as a gate (a path ending in `/` is a folder, any other one file)
//   UNREVIEWED_PATHS   rule 5: the documents, which merge without the reviewer's approval (folders and files as above);
//                      ci/e2e-plan.mjs keeps the same list (DOCUMENTS) to skip the other jobs: change both together
//   REVIEWED_LISTS     rule 5: files that need the reviewer's approval even under an unreviewed path
//   GATE_COMPANIONS    rule 6: what a gate change may carry
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/** On GitHub, for the status that decides: the lists below are this file's, whatever the environment says. */
export const MERGE_GATE = (process.env.MERGE_GATE ?? '').trim() === '1';
const setting = (name, dflt) => {
  if (MERGE_GATE) return dflt;
  const v = (process.env[name] ?? '').split(',').map((s) => s.trim()).filter(Boolean);
  return v.length ? v : dflt;
};
// Where the suite lives, relative to the repository root ('' at the root), from E2E_DIR as ci/e2e-plan.mjs reads it.
const e2eDir = (process.env.E2E_DIR ?? '.').trim().replace(/^\.\/?/, '').replace(/\/+$/, '');
const ROOT = e2eDir ? `${e2eDir}/` : '';
const GATES = setting('GATE_PATHS', ['.github/workflows/', 'ci/', '.agentic/', `${ROOT}e2e/lint/`]);
const REVIEWED_LISTS = setting('REVIEWED_LISTS', [`${ROOT}e2e/parity-exceptions.yaml`, `${ROOT}e2e/pending-allowed.yaml`, 'ci/switch-allowed.txt']);
const UNREVIEWED = setting('UNREVIEWED_PATHS', ['docs/', 'AGENTS.md', 'CLAUDE.md', 'FINAL-REPORT.md']);
const COMPANIONS = setting('GATE_COMPANIONS', ['test/', '.agent/', 'package.json', 'package-lock.json']);
const LEGACY_EVERY_PR = (process.env.LEGACY_EVERY_PR ?? '').trim() === 'on';
/** Stands for the files GitHub left out of a pull request's list (it lists a capped number): never a document. */
export const UNLISTED = '(files beyond the list GitHub gives)';
/** Whether a path list names the file: an entry ending in `/` is a folder, any other entry one file. */
const names = (paths, f) => paths.some((p) => (p.endsWith('/') ? f.startsWith(p) : f === p));
/** A reviewed list is no gate even under a gate's folder (ci/switch-allowed.txt): its entries travel with the code. */
export const isGate = (f) => names(GATES, f) && !REVIEWED_LISTS.includes(f);
/** Rule 5: the changed files call for the reviewer's APPROVED review on the head: anything that is not a document,
 * and a gate or a reviewed list wherever it lives. */
export const needsReviewerApproval = (files) => files.some((f) => !names(UNREVIEWED, f) || isGate(f) || REVIEWED_LISTS.includes(f));
/** Rule 5: whether the reviewer approves the head. `reviews` in the order GitHub lists them (oldest first); the
 * reviewer's logins count as one reviewer. The latest of their reviews on the head that is not a plain comment decides,
 * so a later request for changes (or a dismissal, which GitHub records as the review's state) withdraws an approval.
 * Returns that review's state, or null when there is none. */
export function reviewerVerdict(reviews, reviewers, head) {
  const decisive = reviews.filter((r) => reviewers.includes(r.user?.login) && r.commit_id === head && !['COMMENTED', 'PENDING'].includes(r.state));
  return decisive.at(-1)?.state ?? null;
}
/** Rule 6: what a gate change changes beside its gates and their companions. */
export const besideGates = (files) => files.filter((f) => !isGate(f) && !names(COMPANIONS, f));
/** Rule 2: the pull request changes the suite, as ci/e2e-plan.mjs decides it for the legacy job. */
export const changesSuite = (files) => files.some((f) => f.startsWith(`${ROOT}e2e/`) || f === `${ROOT}playwright.config.ts`);
/** Rule 1: the checks that must have passed on the head commit of a pull request that changes more than documents.
 * The default is what the ci-pipeline workflow templates run on every such pull request; `parity` is not among them
 * because those templates compare only when the whole legacy suite ran. */
export const REQUIRED_CHECKS = setting('REQUIRED_CHECKS', ['backend', 'frontend', 'checks', 'e2e', 'evidence-gate']);
/** The job a pull request of documents only runs alone (the plan, the switch check, the design-change log). */
export const DOCUMENT_CHECKS = ['checks'];
/** Rule 1, per pull request: the checks that must have passed, from its files. */
export const requiredChecks = (files) => (needsReviewerApproval(files) ? REQUIRED_CHECKS : DOCUMENT_CHECKS);
/** The workflows that judge and say nothing about the code: the gate itself, which would otherwise wait for its own
 * run to finish, and the workflow that only starts it after a review. Named by their file, never by a job's name. */
export const GATE_WORKFLOWS = ['.github/workflows/merge-gate.yml', '.github/workflows/merge-gate-trigger.yml'];
/** Rule 1: the head's check runs less those of a workflow run that a newer run of the same workflow on the head
 * replaced, and less those of the gate's own workflows. Check runs that belong to no workflow run (another app) are
 * kept. */
export function currentCheckRuns(checkRuns, workflowRuns) {
  const newest = new Map();
  for (const w of workflowRuns) if (!newest.has(w.workflow_id) || newest.get(w.workflow_id).id < w.id) newest.set(w.workflow_id, w);
  const current = new Set([...newest.values()].map((w) => w.check_suite_id));
  const dropped = new Set(workflowRuns.filter((w) => !current.has(w.check_suite_id) || GATE_WORKFLOWS.includes(w.path)).map((w) => w.check_suite_id));
  return checkRuns.filter((r) => !dropped.has(r.check_suite?.id));
}
/** The commit status for a verdict: pending while the only reasons are checks still running, else failure with the
 * first reason. The description is cut to GitHub's limit of 140 characters. */
export function gateStatus(why) {
  const cut = (t) => (t.length > 140 ? `${t.slice(0, 137)}...` : t);
  if (!why.length) return { state: 'success', description: 'every rule of the merge rule holds' };
  const more = why.length > 1 ? ` (and ${why.length - 1} more)` : '';
  const waiting = why.every((w) => /: still \w+$/.test(w));
  return { state: waiting ? 'pending' : 'failure', description: cut(`${why[0]}${more}`) };
}
/** The order of the states, best first: a head shared by several pull requests gets the worst. */
export const STATE_RANK = ['success', 'pending', 'failure', 'error'];
/** Per head commit, the status to write: the worst of the verdicts of the pull requests that share it, named by the
 * pull request it comes from when there are several. `verdicts`: [{ number, head, status }] in any order. */
export function statusPerHead(verdicts) {
  const byHead = new Map();
  for (const v of verdicts) byHead.set(v.head, [...(byHead.get(v.head) ?? []), v]);
  const out = new Map();
  for (const [head, vs] of byHead) {
    const worst = vs.reduce((a, b) => (STATE_RANK.indexOf(b.status.state) > STATE_RANK.indexOf(a.status.state)
      || (b.status.state === a.status.state && b.number < a.number) ? b : a));
    const cut = (t) => (t.length > 140 ? `${t.slice(0, 137)}...` : t);
    out.set(head, vs.length > 1 ? { ...worst.status, description: cut(`#${worst.number}: ${worst.status.description}`) } : worst.status);
  }
  return out;
}
/** Rule 1, over the head's check runs: the latest run of each name; why it may not merge (empty when it may). */
export function checkRunProblems(runs, head, required = REQUIRED_CHECKS) {
  const latest = new Map();
  for (const r of runs) if (!latest.has(r.name) || latest.get(r.name).id < r.id) latest.set(r.name, r);
  const why = [];
  for (const r of latest.values()) {
    if (r.status !== 'completed') why.push(`${r.name}: still ${r.status}`);
    else if (!['success', 'skipped', 'neutral'].includes(r.conclusion)) why.push(`${r.name}: ${r.conclusion}`);
  }
  for (const name of required) {
    const r = latest.get(name);
    if (!r) why.push(`${name}: no run on the head commit ${head.slice(0, 7)} (required)`);
    else if (r.status === 'completed' && r.conclusion !== 'success') why.push(`${name}: ${r.conclusion} (required)`);
  }
  return { latest, why };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const args = process.argv.slice(2);
  const allOpen = args.includes('--all-open'), setStatus = args.includes('--status');
  const given = args.filter((a) => !a.startsWith('--'));
  const usage = 'usage: merge-check.mjs <pull request number> | --all-open [--status]';
  if (args.some((a) => a.startsWith('--') && !['--all-open', '--status'].includes(a))) { console.error(usage); process.exit(2); }
  if (allOpen ? given.length : given.length !== 1 || !/^\d+$/.test(given[0])) { console.error(usage); process.exit(2); }
  if (setStatus && !MERGE_GATE) { console.error('merge-check.mjs: --status is for the merge-gate workflow (MERGE_GATE=1); by hand the script only reports'); process.exit(2); }
  const repo = (process.env.GITHUB_REPOSITORY || (() => {
    try { return execFileSync('gh', ['repo', 'view', '--json', 'nameWithOwner', '--jq', '.nameWithOwner'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }); } catch { return ''; }
  })()).trim();
  if (!/^[\w.-]+\/[\w.-]+$/.test(repo)) { console.error('merge-check.mjs: set GITHUB_REPOSITORY to owner/repository, or run it in a checkout that `gh repo view` can name'); process.exit(2); }
  const api = (p) => JSON.parse(execFileSync('gh', ['api', '--paginate', '--slurp', p], { encoding: 'utf8' })).flatMap((x) => x.check_runs ?? x.workflow_runs ?? x);
  const one = (p) => JSON.parse(execFileSync('gh', ['api', p], { encoding: 'utf8' }));
  const reviewers = (process.env.REVIEWER_LOGINS || (MERGE_GATE ? '' : execFileSync('gh', ['variable', 'get', 'REVIEWER_LOGINS', '-R', repo], { encoding: 'utf8' })))
    .split(',').map((s) => s.trim()).filter(Boolean);

  let defaultBranch;
  /** One pull request against the six rules: its head commit, and why it may not merge (empty when it may). */
  const judge = (pr) => {
    const why = [];
    const p = one(`repos/${repo}/pulls/${pr}`);
    const head = p.head.sha;
    const labels = p.labels.map((l) => l.name);
    // 0
    defaultBranch ??= one(`repos/${repo}`).default_branch;
    if (!defaultBranch || p.base?.ref !== defaultBranch) why.push(`the base is not the default branch (${p.base?.ref ?? 'unknown'} into which it merges; the gate passes only pull requests into ${defaultBranch || 'the default branch'})`);
    // A renamed file counts by both its names: a code file moved under docs/ is still a change to code.
    // GitHub lists a capped number of a pull request's files (paginated here): when the pull request says it changes more
    // than were listed, what was left out may be code, so it stands in the list as a file that is not a document.
    const listed = api(`repos/${repo}/pulls/${pr}/files?per_page=100`);
    const files = [...new Set(listed.flatMap((f) => [f.filename, f.previous_filename].filter(Boolean)))];
    // A count that is missing or not a number says nothing about what was left out: taken for code too.
    const count = p.changed_files;
    if (!(Number.isInteger(count) || (typeof count === 'string' && /^\s*\d+\s*$/.test(count))) || Number(count) > listed.length) files.push(UNLISTED);

    // 1
    const runs = currentCheckRuns(api(`repos/${repo}/commits/${head}/check-runs?per_page=100`),
      api(`repos/${repo}/actions/runs?head_sha=${head}&per_page=100`));
    const rule1 = checkRunProblems(runs, head, requiredChecks(files));
    const latest = rule1.latest;
    why.push(...rule1.why);
    // 2
    const legacyRuns = [...latest.values()].filter((r) => r.name.startsWith('parity-legacy'));
    const legacyGreen = legacyRuns.length > 0 && legacyRuns.every((r) => r.conclusion === 'success');
    const legacyState = legacyRuns.length ? `: ${legacyRuns.map((r) => `${r.name} ${r.conclusion ?? r.status}`).join(', ')}` : ' (no run)';
    if (LEGACY_EVERY_PR && needsReviewerApproval(files)) {
      if (!legacyGreen) why.push(`the legacy job has not passed on ${head.slice(0, 7)}${legacyState}`);
    } else if (changesSuite(files) && !legacyGreen) why.push(`the pull request changes the suite and the legacy job has not passed on ${head.slice(0, 7)}${legacyState}`);
    // 3
    const infraOnly = (run) => {
      const jobs = one(`repos/${repo}/actions/runs/${run.id}/jobs?per_page=100`).jobs;
      return jobs.some((j) => (j.steps ?? []).some((s) => s.conclusion === 'failure' && /^infra:/.test(s.name)));
    };
    const sched = api(`repos/${repo}/actions/workflows/ci.yml/runs?event=schedule&branch=main&status=completed&per_page=20`)
      .find((r) => r.conclusion !== 'skipped' && (r.conclusion === 'success' || !infraOnly(r)));
    if (sched && sched.conclusion !== 'success') {
      if (!(labels.includes('parity-full') && legacyGreen)) why.push(`the last scheduled run on main is ${sched.conclusion} (${sched.html_url}): only the fix may merge, labelled parity-full with a passing legacy job on its head`);
    }
    // 4
    const broken = one(`search/issues?q=${encodeURIComponent(`repo:${repo} is:issue is:open in:title "BROKEN: main is red"`)}`).items;
    if (broken.length && !labels.includes('fixes-main')) why.push(`main is red (#${broken.map((i) => i.number).join(', #')}); only a pull request labelled fixes-main may merge`);
    // 5
    if (needsReviewerApproval(files)) {
      const reviews = api(`repos/${repo}/pulls/${pr}/reviews?per_page=100`);
      const latest = reviewerVerdict(reviews, reviewers, head);
      if (latest !== 'APPROVED') {
        why.push(`the pull request changes more than documents and has no APPROVED review on ${head.slice(0, 7)} by ${reviewers.join(' or ') || '(REVIEWER_LOGINS empty)'}` +
          (latest ? ` (the reviewer's latest review on it is ${latest})` : ''));
      }
    }
    // 6
    const firstPipeline = (() => {
      // Exempt only when the base certainly has no workflow (404); any other failure (a rate limit) is not an exemption.
      try { execFileSync('gh', ['api', `repos/${repo}/contents/.github/workflows/ci.yml?ref=${p.base.sha}`], { stdio: 'pipe' }); return false; } catch (e) {
        if (/HTTP 404/.test(String(e.stderr ?? ''))) return true;
        throw new Error(`could not tell whether the base has a pipeline: ${String(e.stderr ?? e).trim()}`, { cause: e });
      }
    })();
    if (files.some(isGate) && !firstPipeline) {
      const others = besideGates(files);
      if (others.length) why.push(`the pull request changes a gate and also changes ${others.join(', ')}; a gate change changes nothing else`);
    }

    return { head, why };
  };
  const say = (pr, { head, why }) => {
    if (!why.length) { console.log(`#${pr} may merge (head ${head.slice(0, 7)}): every rule holds`); return; }
    console.log(`#${pr} may NOT merge (head ${head.slice(0, 7)}):`);
    for (const w of why) console.log(`  - ${w}`);
  };

  if (!allOpen) {
    const verdict = judge(given[0]);
    say(given[0], verdict);
    if (!MERGE_GATE) console.log('This run only reports the rule. What decides is the commit status `merge-gate` on the head commit, which GitHub sets (.github/workflows/merge-gate.yml).');
    process.exit(verdict.why.length ? 1 : 0);
  }
  // Every open pull request, so one run is enough whatever started it (a pipeline run that ended, a review, a label,
  // main going red or green) and a run that was replaced in the queue loses nothing.
  let failed = false;
  const target = process.env.GITHUB_RUN_ID ? `${process.env.GITHUB_SERVER_URL ?? 'https://github.com'}/${repo}/actions/runs/${process.env.GITHUB_RUN_ID}` : '';
  const verdicts = [];
  for (const open of api(`repos/${repo}/pulls?state=open&per_page=100`)) {
    let verdict, status;
    try { verdict = judge(String(open.number)); say(open.number, verdict); status = gateStatus(verdict.why); } catch (e) {
      failed = true;
      console.log(`#${open.number} could not be judged: ${String(e.stderr ?? e.message ?? e).trim()}`);
      verdict = { head: open.head.sha }; status = { state: 'error', description: 'the merge rule could not be checked; see the merge-gate run' };
    }
    verdicts.push({ number: open.number, head: verdict.head, status });
  }
  if (setStatus) {
    // One status per head, the worst of the pull requests that share it: the status sits on the commit.
    for (const [head, status] of statusPerHead(verdicts)) {
      try {
        execFileSync('gh', ['api', '-X', 'POST', `repos/${repo}/statuses/${head}`, '-f', `state=${status.state}`, '-f', 'context=merge-gate',
          '-f', `description=${status.description}`, ...(target ? ['-f', `target_url=${target}`] : [])], { stdio: ['ignore', 'ignore', 'pipe'] });
        console.log(`merge-gate on ${head.slice(0, 7)}: ${status.state}`);
      } catch (e) { failed = true; console.log(`could not set merge-gate on ${head.slice(0, 7)}: ${String(e.stderr ?? e).trim()}`); }
    }
  }
  process.exit(failed ? 1 : 0);
}
