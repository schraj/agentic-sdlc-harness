#!/usr/bin/env node
// The merge rule (the brief, "The merge rule"), checked for one pull request. Run it by itself and act on its exit
// status: 0 may merge, 1 may not (it prints why), 2 usage.
//   node ci/merge-check.mjs <pull request number>
// Checks, on the pull request's head commit:
//   1. every check run has completed, none failed or was cancelled, and the required ones (REQUIRED_CHECKS) passed;
//      only the newest workflow run of each workflow on the head counts (a run that a newer run on the same commit
//      replaced, as the pull-request concurrency group does when a label is added, leaves cancelled check runs that
//      say nothing);
//   2. a pull request that changes the suite (e2e/ or the Playwright config) has a passing legacy job, every shard.
//      With LEGACY_EVERY_PR=on, for a pipeline that runs the whole legacy suite on every pull request, every pull
//      request needs it;
//   3. the last scheduled run on main is green (none yet counts as green; a run that failed only on infrastructure,
//      a failed step named "infra: …", does not count and the one before it decides); when it is red, only a pull
//      request labelled parity-full with a passing legacy job on its own head may merge;
//   4. no open "BROKEN: main is red" item, unless labelled fixes-main;
//   5. a pull request that changes a gate, the exceptions file or the pending allow-list (e2e/pending-allowed.yaml)
//      has an APPROVED review by a login in REVIEWER_LOGINS on its head commit;
//   6. a pull request that changes a gate changes nothing else. Allowed beside a gate: the gate's own tests (test/),
//      its wiring (package.json, package-lock.json) and .agent/, where the work item keeps its contract. The first
//      pipeline is exempt: it lands with the scaffold it tests (a pull request whose base has no
//      .github/workflows/ci.yml). The exceptions file and the pending allow-list are not gates here: an entry travels
//      with the spec it names, in the work item's pull request (the brief, "The merge rule"), and needs only the
//      review of rule 5.
// Settings (env), each a comma-separated list unless said otherwise; unset or empty means the default below:
//   GITHUB_REPOSITORY  owner/repository; unset: the repository of the current checkout (`gh repo view`)
//   REVIEWER_LOGINS    the reviewer's logins; unset: the repository variable of that name
//   REQUIRED_CHECKS    rule 1: the check runs that must have passed
//   LEGACY_EVERY_PR    rule 2: `on` when every pull request must have a passing legacy job
//   E2E_DIR            the folder that holds e2e/ and the Playwright config ('.' by default), as in the workflow
//   GATE_PATHS         rules 5 and 6: what counts as a gate (a path ending in `/` is a folder, any other one file)
//   REVIEWED_LISTS     rule 5: the files that need the reviewer's approval without being gates
//   GATE_COMPANIONS    rule 6: what a gate change may carry
import { execFileSync } from 'node:child_process';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const setting = (name, dflt) => {
  const v = (process.env[name] ?? '').split(',').map((s) => s.trim()).filter(Boolean);
  return v.length ? v : dflt;
};
// Where the suite lives, relative to the repository root ('' at the root), from E2E_DIR as ci/e2e-plan.mjs reads it.
const e2eDir = (process.env.E2E_DIR ?? '.').trim().replace(/^\.\/?/, '').replace(/\/+$/, '');
const ROOT = e2eDir ? `${e2eDir}/` : '';
const GATES = setting('GATE_PATHS', ['.github/workflows/', 'ci/', '.agentic/', `${ROOT}e2e/lint/`]);
const REVIEWED_LISTS = setting('REVIEWED_LISTS', [`${ROOT}e2e/parity-exceptions.yaml`, `${ROOT}e2e/pending-allowed.yaml`]);
const COMPANIONS = setting('GATE_COMPANIONS', ['test/', '.agent/', 'package.json', 'package-lock.json']);
const LEGACY_EVERY_PR = (process.env.LEGACY_EVERY_PR ?? '').trim() === 'on';
/** Whether a path list names the file: an entry ending in `/` is a folder, any other entry one file. */
const names = (paths, f) => paths.some((p) => (p.endsWith('/') ? f.startsWith(p) : f === p));
export const isGate = (f) => names(GATES, f);
/** Rule 5: the changed files call for the reviewer's APPROVED review on the head. */
export const needsReviewerApproval = (files) => files.some((f) => isGate(f) || REVIEWED_LISTS.includes(f));
/** Rule 6: what a gate change changes beside its gates and their companions. */
export const besideGates = (files) => files.filter((f) => !isGate(f) && !names(COMPANIONS, f));
/** Rule 2: the pull request changes the suite, as ci/e2e-plan.mjs decides it for the legacy job. */
export const changesSuite = (files) => files.some((f) => f.startsWith(`${ROOT}e2e/`) || f === `${ROOT}playwright.config.ts`);
/** Rule 1: the checks that must have passed on the head commit. The default is what the ci-pipeline workflow templates
 * run on every pull request; `parity` is not among them because those templates compare only when the whole legacy
 * suite ran. */
export const REQUIRED_CHECKS = setting('REQUIRED_CHECKS', ['backend', 'frontend', 'e2e', 'evidence-gate', 'design-changes']);
/** Rule 1: the head's check runs less those of a workflow run that a newer run of the same workflow on the head
 * replaced. Check runs that belong to no workflow run (another app) are kept. */
export function currentCheckRuns(checkRuns, workflowRuns) {
  const newest = new Map();
  for (const w of workflowRuns) if (!newest.has(w.workflow_id) || newest.get(w.workflow_id).id < w.id) newest.set(w.workflow_id, w);
  const current = new Set([...newest.values()].map((w) => w.check_suite_id));
  const superseded = new Set(workflowRuns.map((w) => w.check_suite_id).filter((id) => !current.has(id)));
  return checkRuns.filter((r) => !superseded.has(r.check_suite?.id));
}
/** Rule 1, over the head's check runs: the latest run of each name; why it may not merge (empty when it may). */
export function checkRunProblems(runs, head) {
  const latest = new Map();
  for (const r of runs) if (!latest.has(r.name) || latest.get(r.name).id < r.id) latest.set(r.name, r);
  const why = [];
  for (const r of latest.values()) {
    if (r.status !== 'completed') why.push(`${r.name}: still ${r.status}`);
    else if (!['success', 'skipped', 'neutral'].includes(r.conclusion)) why.push(`${r.name}: ${r.conclusion}`);
  }
  for (const name of REQUIRED_CHECKS) {
    const r = latest.get(name);
    if (!r) why.push(`${name}: no run on the head commit ${head.slice(0, 7)} (required)`);
    else if (r.status === 'completed' && r.conclusion !== 'success') why.push(`${name}: ${r.conclusion} (required)`);
  }
  return { latest, why };
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) {
  const pr = process.argv[2];
  if (!/^\d+$/.test(pr ?? '')) { console.error('usage: merge-check.mjs <pull request number>'); process.exit(2); }
  const repo = (process.env.GITHUB_REPOSITORY || (() => {
    try { return execFileSync('gh', ['repo', 'view', '--json', 'nameWithOwner', '--jq', '.nameWithOwner'], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }); } catch { return ''; }
  })()).trim();
  if (!/^[\w.-]+\/[\w.-]+$/.test(repo)) { console.error('merge-check.mjs: set GITHUB_REPOSITORY to owner/repository, or run it in a checkout that `gh repo view` can name'); process.exit(2); }
  const api = (p) => JSON.parse(execFileSync('gh', ['api', '--paginate', '--slurp', p], { encoding: 'utf8' })).flatMap((x) => x.check_runs ?? x.workflow_runs ?? x);
  const one = (p) => JSON.parse(execFileSync('gh', ['api', p], { encoding: 'utf8' }));
  const reviewers = (process.env.REVIEWER_LOGINS || execFileSync('gh', ['variable', 'get', 'REVIEWER_LOGINS', '-R', repo], { encoding: 'utf8' }))
    .split(',').map((s) => s.trim()).filter(Boolean);

  const why = [];
  const p = one(`repos/${repo}/pulls/${pr}`);
  const head = p.head.sha;
  const labels = p.labels.map((l) => l.name);
  const files = api(`repos/${repo}/pulls/${pr}/files?per_page=100`).map((f) => f.filename);

  // 1
  const runs = currentCheckRuns(api(`repos/${repo}/commits/${head}/check-runs?per_page=100`),
    api(`repos/${repo}/actions/runs?head_sha=${head}&per_page=100`));
  const rule1 = checkRunProblems(runs, head);
  const latest = rule1.latest;
  why.push(...rule1.why);
  // 2
  const legacyRuns = [...latest.values()].filter((r) => r.name.startsWith('parity-legacy'));
  const legacyGreen = legacyRuns.length > 0 && legacyRuns.every((r) => r.conclusion === 'success');
  const legacyState = legacyRuns.length ? `: ${legacyRuns.map((r) => `${r.name} ${r.conclusion ?? r.status}`).join(', ')}` : ' (no run)';
  if (LEGACY_EVERY_PR) {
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
    const ok = reviews.some((r) => reviewers.includes(r.user.login) && r.state === 'APPROVED' && r.commit_id === head);
    if (!ok) why.push(`the pull request changes a gate, the exceptions file or the pending allow-list and has no APPROVED review on ${head.slice(0, 7)} by ${reviewers.join(' or ') || '(REVIEWER_LOGINS empty)'}`);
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

  if (why.length) {
    console.log(`#${pr} may NOT merge (head ${head.slice(0, 7)}):`);
    for (const w of why) console.log(`  - ${w}`);
    process.exit(1);
  }
  console.log(`#${pr} may merge (head ${head.slice(0, 7)}): every rule holds`);
}
