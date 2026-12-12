#!/usr/bin/env node
// The red-main item, with two tiers on (the ci-pipeline skill, "Two tiers"): one open issue "BROKEN: main is red at
// <sha>" while main is red: a run on main in which any job failed outside an `infra: …` step (ci/run-history.mjs).
//
//   node ci/red-main-issue.mjs alarm --sha <sha> --run-id <id> --suite success|failure [--junit <file>...] [--dry-run]
//       run by the `main-red` job after the unit jobs, the plan and the whole suite on main. failure: open the item, or
//       update the open one; it lists the failed jobs, the failing tests, the last green commit (from this workflow's run history), the commits since with their
//       pull requests, and the ci/find-culprit.sh command, and is assigned to the author of the newest merged pull
//       request among them. A job that failed in an `infra: …` step opens nothing (infrastructure, not a result).
//       success: close the open item with a comment naming this run, when this commit contains the red one.
//   node ci/red-main-issue.mjs check [--labels '<JSON list>']
//       run on every pull request: exit 1 while an item is open, unless the pull request carries the label `fixes-main`.
//
// Needs GH_TOKEN (alarm: issues: write, actions: read, pull-requests: read; check: issues: read) and, for alarm, the
// full git history. --dry-run prints what it would do and changes nothing.
import { readFileSync, existsSync, appendFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { culpritCommand, failedJobs, failedTests, gh, git, lastGreen, mainRuns, newestAuthor, runOutcome } from './run-history.mjs';

export const TITLE_PREFIX = 'BROKEN: main is red at ';
export const FIX_LABEL = 'fixes-main';
const MARK = /<!-- red-main-sha: ([0-9a-f]{40}) -->/;

/** The item's body. `jobs`: the names of the jobs that failed; `commits`: [{ sha, subject, prs: [{ number, author }] }],
 * newest first. */
export function issueBody({ sha, runUrl, jobs = [], failures, green, commits, assignee }) {
  const lines = [
    `<!-- red-main-sha: ${sha} -->`,
    `A run on \`main\` failed at ${sha} ([run](${runUrl})). **Merge nothing but the fix** (a pull request ` +
      `labelled \`${FIX_LABEL}\`) until a run on \`main\` passes with the whole suite; that run closes this item.`,
    assignee ? `Assigned to @${assignee}, author of the newest pull request merged in the range.` : '',
    '',
    `## Failed jobs (${jobs.length})`,
    ...jobs.map((j) => `- ${j}`),
    '',
    `## Failing tests (${failures.length})`,
    ...(failures.length ? failures.map((f) => `- \`${f.file}\` › ${f.title}`)
      : ['No failed test in the reports of the whole suite: a job failed outside its tests (a build, a unit job, the plan, a time-out). See the failed jobs and the run.']),
    '',
    '## Last green',
    green ? `${green.sha} ([run](${green.url}), ${green.createdAt})` : 'No green whole-suite run of main in the history read: search from the oldest commit you trust.',
    '',
    `## Commits since (${commits.length})`,
    ...commits.map((c) => `- ${c.sha.slice(0, 10)} ${c.subject}${c.prs.length ? ` (${c.prs.map((p) => `#${p.number}`).join(', ')})` : ''}`),
    '',
    '## Find the commit',
    'In a clone of its own (it checks out each commit), running only the failing tests:',
    '```bash',
    culpritCommand(green?.sha ?? null, sha, failures),
    '```',
    'Then **revert** the commit it names, unless the fix is small and obvious; reopen its work item with the failing test added to its contract.',
  ];
  return lines.filter((l, i) => l !== '' || lines[i - 1] !== '').join('\n') + '\n';
}

/** The red commit an item names (its marker), or null. */
export const itemSha = (body) => MARK.exec(body ?? '')?.[1] ?? null;

/** check: the reasons a pull request may not merge (empty when it may). */
export function checkVerdict(openItems, labels) {
  if (!openItems.length) return { ok: true, why: 'main is not red' };
  const list = openItems.map((i) => `#${i.number} ${i.title}`).join('; ');
  if (labels.includes(FIX_LABEL)) return { ok: true, why: `main is red (${list}); this pull request is labelled ${FIX_LABEL}` };
  return { ok: false, why: `main is red (${list}): merge nothing but the fix, labelled ${FIX_LABEL}` };
}

const openItems = () => JSON.parse(gh('issue', 'list', '--state', 'open', '--limit', '200', '--json', 'number,title,body'))
  .filter((i) => i.title.startsWith(TITLE_PREFIX));
const isAncestor = (a, b) => { try { git('merge-base', '--is-ancestor', a, b); return true; } catch { return false; } };
const summary = (line) => { if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, `${line}\n`); };

function alarm(opt, junit, dry) {
  const sha = opt('--sha'), runId = opt('--run-id'), suite = opt('--suite');
  const repo = process.env.GITHUB_REPOSITORY ?? JSON.parse(gh('repo', 'view', '--json', 'nameWithOwner')).nameWithOwner;
  const server = process.env.GITHUB_SERVER_URL ?? 'https://github.com';
  const runUrl = `${server}/${repo}/actions/runs/${runId}`;
  const say = (line) => { console.log(line); summary(line); };

  if (suite === 'success') {
    for (const item of openItems()) {
      const red = itemSha(item.body);
      if (red && !isAncestor(red, sha)) { say(`#${item.number} stays open: ${sha.slice(0, 10)} does not contain the red commit ${red.slice(0, 10)}`); continue; }
      const note = `A run on \`main\` passed at ${sha}, the whole suite with it ([run](${runUrl})). Closing: merging may resume.`;
      if (!dry) gh('issue', 'close', String(item.number), '--comment', note);
      say(`${dry ? 'would close' : 'closed'} #${item.number}: ${note}`);
    }
    return 0;
  }

  const jobs = JSON.parse(gh('run', 'view', runId, '--json', 'jobs')).jobs ?? [];
  if (runOutcome(jobs) !== 'red') {
    say(`The run did not give a result at ${sha.slice(0, 10)}: a job failed in an \`infra:\` step (the environment did not start). ` +
      'An infrastructure failure, not a red main: no item opened. The next run on main decides.');
    return 0;
  }
  const failures = failedTests(junit.filter((f) => existsSync(f)).map((f) => readFileSync(f, 'utf8')));
  const thisRun = JSON.parse(gh('run', 'view', runId, '--json', 'createdAt'));
  const g = lastGreen(mainRuns(), thisRun.createdAt);
  const green = g && { ...g, url: `${server}/${repo}/actions/runs/${g.id}` };
  const rangeSpec = green ? `${green.sha}..${sha}` : `-20 ${sha}`;
  const commits = git('log', '--format=%H %s', ...rangeSpec.split(' ')).split('\n').filter(Boolean).map((l) => {
    const [c, ...s] = l.split(' ');
    const prs = JSON.parse(gh('api', `repos/${repo}/commits/${c}/pulls`, '--jq', '[.[] | {number, author: .user.login, mergedAt: .merged_at}]') || '[]');
    return { sha: c, subject: s.join(' '), prs };
  });
  const assignee = newestAuthor(commits.flatMap((c) => c.prs));
  const title = `${TITLE_PREFIX}${sha.slice(0, 10)}`;
  const body = issueBody({ sha, runUrl, jobs: failedJobs(jobs), failures, green, commits, assignee });
  if (dry) { console.log(`${title}\n\n${body}`); return 0; }

  const open = openItems()[0];
  if (open) {
    // One item for one red spell: it keeps its number. It moves to this commit only if this commit contains the one it
    // names (runs on main may finish out of order).
    const red = itemSha(open.body);
    if (!red || isAncestor(red, sha)) gh('issue', 'edit', String(open.number), '--title', title, '--body', body);
    if (assignee) { try { gh('issue', 'edit', String(open.number), '--add-assignee', assignee); } catch { /* e.g. an App's bot account */ } }
    gh('issue', 'comment', String(open.number), '--body', `Still red at ${sha} ([run](${runUrl}), ${failures.length} failing).`);
    say(`updated #${open.number}: ${title}`);
    return 0;
  }
  let url;
  try {
    url = gh('issue', 'create', '--title', title, '--body', body, ...(assignee ? ['--assignee', assignee] : []));
  } catch (e) {
    if (!assignee) throw e;
    // An account that cannot be assigned (an App's bot account): open it unassigned.
    url = gh('issue', 'create', '--title', title, '--body', body.replace(/^Assigned to @.*\n/m, `Not assigned: @${assignee} could not be assigned.\n`));
  }
  say(`opened ${url}`);
  return 0;
}

function main(argv) {
  const cmd = argv[0];
  const opt = (n) => { const i = argv.indexOf(n); return i >= 0 ? argv[i + 1] : undefined; };
  if (cmd === 'check') {
    let labels = [];
    try { labels = JSON.parse(opt('--labels') ?? process.env.LABELS ?? '[]') ?? []; } catch { labels = []; }
    const v = checkVerdict(openItems(), Array.isArray(labels) ? labels : []);
    (v.ok ? console.log : console.error)(`main-not-red: ${v.why}`);
    summary(`${v.ok ? '' : '**'}Main: ${v.why}${v.ok ? '' : '**'}`);
    return v.ok ? 0 : 1;
  }
  if (cmd === 'alarm') {
    if (!opt('--sha') || !opt('--run-id') || !['success', 'failure'].includes(opt('--suite'))) {
      console.error('usage: red-main-issue.mjs alarm --sha <sha> --run-id <id> --suite success|failure [--junit <file>...] [--dry-run]'); return 2;
    }
    const i = argv.indexOf('--junit');
    const junit = i >= 0 ? argv.slice(i + 1).filter((a) => !a.startsWith('--')) : [];
    return alarm(opt, junit, argv.includes('--dry-run'));
  }
  console.error('usage: red-main-issue.mjs alarm|check …  (see the header)');
  return 2;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2)));
