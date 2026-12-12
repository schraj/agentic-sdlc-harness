// The history of main, read from this workflow's own runs (the ci-pipeline skill, "Two tiers"). Used by
// ci/red-main-issue.mjs and ci/red-main-report.mjs. A run is red when any of its jobs failed (or timed out) outside a
// step named `infra: …`: a unit job, the plan, a shard of the whole suite, the legacy suite. A job that failed in an
// `infra: …` step (the environment did not start: an infrastructure failure, not a result) says nothing. The alarm's
// own job, `main-red`, is left out. A run is green when no job failed and every `e2e-full` shard succeeded; anything
// else (a shard cancelled or skipped, an infrastructure failure, no shard at all) is nothing.
// Needs `gh` (actions: read) and, for commit counts, the full git history. Writes nothing to the repository.
import { execFileSync } from 'node:child_process';

export const WORKFLOW = process.env.CI_WORKFLOW ?? 'ci.yml';
export const FULL_JOB = /^e2e-full\b/;
export const ALARM_JOB = 'main-red';
export const INFRA_STEP = /^infra:/;

const sh = (cmd, args, opts = {}) => execFileSync(cmd, args, { encoding: 'utf8', maxBuffer: 64 << 20, ...opts }).trim();
export const gh = (...args) => sh('gh', args);
export const git = (...args) => sh('git', args);

/** A job that failed outside an `infra: …` step: a result, not the environment. */
export const infraFailure = (j) => (j.steps ?? []).some((s) => INFRA_STEP.test(s.name) && ['failure', 'cancelled', 'timed_out'].includes(s.conclusion));
const failedJob = (j) => j.name !== ALARM_JOB && (j.conclusion === 'failure' || j.conclusion === 'timed_out');

/** The jobs of a run that failed outside an `infra: …` step (the alarm's own job left out), by name. */
export const failedJobs = (jobs) => jobs.filter((j) => failedJob(j) && !infraFailure(j)).map((j) => j.name);

/** 'green' | 'red' | null from a run's jobs ({ name, conclusion, steps: [{ name, conclusion }] }). */
export function runOutcome(jobs) {
  const failed = jobs.filter(failedJob);
  if (failed.some((j) => !infraFailure(j))) return 'red';
  if (failed.length) return null;
  const full = jobs.filter((j) => FULL_JOB.test(j.name));
  return full.length && full.every((j) => j.conclusion === 'success') ? 'green' : null;
}

/** Waiting apart from working for one run: minutes queued before its first job started, and minutes of work after. */
export function runTimes(run, jobs) {
  const t = (s) => (s ? Date.parse(s) : NaN);
  const starts = jobs.map((j) => t(j.startedAt)).filter((x) => !Number.isNaN(x));
  const ends = jobs.map((j) => t(j.completedAt)).filter((x) => !Number.isNaN(x));
  if (!starts.length || !ends.length) return null;
  const first = Math.min(...starts);
  return { queued: Math.max(0, (first - t(run.createdAt)) / 6e4), working: Math.max(0, (Math.max(...ends) - first) / 6e4) };
}

/** The completed runs of the workflow (on main unless `branch` is null), oldest first, with outcome and times. */
export function readRuns({ limit = 200, branch = 'main' } = {}) {
  const args = ['run', 'list', '--workflow', WORKFLOW, '--status', 'completed', '--limit', String(limit),
    '--json', 'databaseId,headSha,headBranch,createdAt,updatedAt,event,conclusion'];
  if (branch) args.push('--branch', branch);
  return JSON.parse(gh(...args)).map((r) => {
    const jobs = JSON.parse(gh('run', 'view', String(r.databaseId), '--json', 'jobs')).jobs ?? [];
    return { id: r.databaseId, sha: r.headSha, branch: r.headBranch, event: r.event, createdAt: r.createdAt, outcome: runOutcome(jobs), times: runTimes(r, jobs) };
  }).sort((a, b) => a.createdAt.localeCompare(b.createdAt));
}

/** The runs on main that say something: red, or green with the whole suite. */
export const isMainRun = (r) => r.event !== 'pull_request' && r.branch === 'main' && !!r.outcome;
export const mainRuns = (opts) => readRuns(opts).filter(isMainRun);

/** The newest green run created before `before` (an ISO time; runs oldest first), or null. */
export function lastGreen(runs, before) {
  for (let i = runs.length - 1; i >= 0; i--) if (runs[i].outcome === 'green' && runs[i].createdAt < before) return runs[i];
  return null;
}

/**
 * The red spells of main: from the first red run after a green one to the next green run (or still red). `count(a, b)`
 * is the number of commits after a up to b (git rev-list --count a..b): the commits a search for the culprit covers.
 */
export function redSpells(runs, count, now = new Date().toISOString()) {
  const spells = [];
  let green = null, open = null;
  for (const r of runs) {
    if (r.outcome === 'red' && !open) open = { from: r, lastGreen: green };
    if (r.outcome === 'green') {
      if (open) spells.push({ ...open, to: r });
      open = null; green = r;
    }
  }
  if (open) spells.push({ ...open, to: null });
  return spells.map((s) => ({
    redAt: s.from.sha, since: s.from.createdAt, greenAgainAt: s.to?.sha ?? null, until: s.to?.createdAt ?? null,
    hours: (Date.parse(s.to?.createdAt ?? now) - Date.parse(s.from.createdAt)) / 36e5,
    lastGreen: s.lastGreen?.sha ?? null, commitsToSearch: s.lastGreen ? count(s.lastGreen.sha, s.from.sha) : null,
  }));
}

/** The failed test cases of JUnit XML texts (Playwright's reporter): { file, title }. */
export function failedTests(xmls) {
  const out = [];
  for (const xml of xmls) {
    for (const m of xml.matchAll(/<testcase\b([^>]*?)(?:\/>|>([\s\S]*?)<\/testcase>)/g)) {
      if (!m[2] || !/<(failure|error)\b/.test(m[2])) continue;
      const attr = (n) => unescapeXml(new RegExp(`\\b${n}="([^"]*)"`).exec(m[1])?.[1] ?? '');
      out.push({ file: attr('classname'), title: attr('name') });
    }
  }
  return out;
}
const unescapeXml = (s) => s.replace(/&(lt|gt|quot|apos|amp);/g, (_, e) => ({ lt: '<', gt: '>', quot: '"', apos: "'", amp: '&' })[e]);

const reEscape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const shQuote = (s) => `'${s.replace(/'/g, `'\\''`)}'`;
/** The ci/find-culprit.sh command for these failures: their files, and a --grep of their titles. */
export function culpritCommand(good, bad, failures) {
  const files = [...new Set(failures.map((f) => f.file))].sort();
  const titles = [...new Set(failures.map((f) => reEscape(f.title.split(' › ').pop())))];
  const grep = titles.length ? ` --grep ${shQuote(titles.join('|'))}` : '';
  return `ci/find-culprit.sh ${good ?? '<LAST_GREEN_SHA>'} ${bad} --${files.length ? ` ${files.map(shQuote).join(' ')}` : ' <failing spec files>'}${grep}`;
}

/** The author of the newest merged pull request among `prs` ({ number, author, mergedAt }), or null. */
export function newestAuthor(prs) {
  const merged = prs.filter((p) => p.mergedAt && p.author).sort((a, b) => b.mergedAt.localeCompare(a.mergedAt));
  return merged[0]?.author ?? null;
}
