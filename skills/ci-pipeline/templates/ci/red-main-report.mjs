#!/usr/bin/env node
// The figures a part close reports (the ci-pipeline skill), from this workflow's run history: how often main went red,
// how long it stayed red, how many commits each search for the culprit had to cover, and waiting apart from working
// (minutes queued before a run's first job started, minutes from then to its last job's end). It reads every job of
// the runs on main (ci/run-history.mjs), so it works with two tiers on or off. Needs `gh` signed in and the full git history.
//
//   node ci/red-main-report.mjs [--limit 200] [--runs <file>] [--save <file>]
//
// --runs reads the history from a JSON file (as written by --save: [{ id, sha, branch, event, createdAt, outcome, times }])
// instead of GitHub. The agent's own minutes waiting on CI per work item are not in the run history: report them beside.
import { readFileSync, writeFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { git, isMainRun, readRuns, redSpells } from './run-history.mjs';

const fmtHours = (h) => (h < 48 ? `${h.toFixed(1)} h` : `${(h / 24).toFixed(1)} days`);
const median = (xs) => { const s = [...xs].sort((a, b) => a - b); return s[Math.floor((s.length - 1) / 2)]; };
const p90 = (xs) => { const s = [...xs].sort((a, b) => a - b); return s[Math.min(s.length - 1, Math.ceil(s.length * 0.9) - 1)]; };

/** The report as Markdown. `runs`: every completed run read, oldest first (pull requests included, for the times). */
export function report(runs, spells) {
  const main = runs.filter(isMainRun);
  const done = spells.filter((s) => s.until);
  const lines = [
    '# CI: red spells on main, and waiting apart from working',
    '',
    `${main.length} whole-suite run(s) of main read${main.length ? `, ${main[0].createdAt} to ${main.at(-1).createdAt}` : ''}; ` +
      `main went red ${spells.length} time(s)${spells.some((s) => !s.until) ? ' and is red now' : ''}.`,
  ];
  if (done.length) {
    const hours = done.map((s) => s.hours);
    lines.push(`Time red (ended spells): median ${fmtHours(median(hours))}, longest ${fmtHours(Math.max(...hours))}.`);
  }
  if (spells.length) {
    lines.push('', '| red at | since | green again at | red for | commits to search |', '|---|---|---|---|---|');
    for (const s of spells) {
      lines.push(`| ${s.redAt.slice(0, 10)} | ${s.since} | ${s.greenAgainAt ? `${s.greenAgainAt.slice(0, 10)} (${s.until})` : '**still red**'} | ` +
        `${fmtHours(s.hours)} | ${s.commitsToSearch ?? 'no green run before it'} |`);
    }
  }
  const timed = (rs) => rs.map((r) => r.times).filter(Boolean);
  const rows = [['pull requests', timed(runs.filter((r) => r.event === 'pull_request'))], ['main', timed(runs.filter((r) => r.event !== 'pull_request' && r.branch === 'main'))]]
    .filter(([, t]) => t.length);
  if (rows.length) {
    lines.push('', '| runs | count | queued, median | queued, p90 | working, median | working, p90 |', '|---|---|---|---|---|---|');
    for (const [name, t] of rows) {
      const q = t.map((x) => x.queued), w = t.map((x) => x.working);
      lines.push(`| ${name} | ${t.length} | ${median(q).toFixed(1)} min | ${p90(q).toFixed(1)} min | ${median(w).toFixed(1)} min | ${p90(w).toFixed(1)} min |`);
    }
  }
  return lines.join('\n') + '\n';
}

function main(argv) {
  const opt = (n) => { const i = argv.indexOf(n); return i >= 0 ? argv[i + 1] : undefined; };
  const runs = opt('--runs') ? JSON.parse(readFileSync(opt('--runs'), 'utf8')) : readRuns({ limit: Number(opt('--limit') ?? 200), branch: null });
  if (opt('--save')) writeFileSync(opt('--save'), JSON.stringify(runs, null, 2));
  const count = (a, b) => { try { return Number(git('rev-list', '--count', `${a}..${b}`)); } catch { return null; } };
  const main = runs.filter(isMainRun);
  process.stdout.write(report(runs, redSpells(main, count)));
  return 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2)));
