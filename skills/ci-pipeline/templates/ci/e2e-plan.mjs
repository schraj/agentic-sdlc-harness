#!/usr/bin/env node
// Which E2E jobs a run of .github/workflows/ci.yml starts, and whether the ones it started passed (the ci-pipeline skill,
// "Two tiers"). One switch: the repository variable E2E_TIERS. Node's standard library only. It runs in the `checks` job.
//
//   A pull request that changes only documents (DOCUMENTS below, as ci/merge-check.mjs counts them) starts no E2E or
//   legacy job: output `code=false`, and the workflow skips every job but `checks`. Every other event is code, and so is
//   a pull request that changes more files than GitHub lists (its file list is capped: what it leaves out may be code).
//
//   off (unset, or anything but `on`; the default): the whole suite, sharded (`e2e-full`), on every event.
//   on: a pull request runs `e2e-smoke` (the smoke set, the tests its contract cites, the spec files it changes), or
//       `e2e-full` instead with the label `e2e-full`, `parity` or `parity-full`, or when it runs the whole legacy suite
//       (the comparison reads the whole new suite's reports); every other event runs `e2e-full`; on main the
//       alarm (`main-red`) opens or closes the red-main item, and every pull request checks that main is not red.
//
//   node ci/e2e-plan.mjs           the plan: key=value lines to $GITHUB_OUTPUT (stdout when unset)
//   node ci/e2e-plan.mjs --gate    exit 1 unless every E2E job the plan started succeeded (the `e2e` job)
//
// Plan inputs (env): E2E_TIERS, EVENT, REF, LABELS (JSON list of the pull request's labels), FILES (every path the pull
// request touches, one per line: removed files and a renamed file's old name too), CHANGED (the paths it changes that
// still exist, for the spec selection), E2E_DIR, E2E_SHARDS, LEGACY_SHARDS, LEGACY_EVERY_PR (exactly `on`, set in the
// workflow's env as in merge-gate.yml: the whole legacy suite on every pull request and every push to main, as well as
// on the schedule, for a project whose legacy system starts in seconds; ci/merge-check.mjs then asks every pull request
// that changes more than documents for a passing legacy job), PR_CHANGED_FILES (the pull request's own count of the
// files it changes) and LISTED (how many of them the file list gave).
// Gate inputs (env): PLAN_RESULT, PLAN_SMOKE, PLAN_FULL, SMOKE_RESULT, FULL_RESULT (the `needs` results).
import { appendFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const FULL_LABELS = ['e2e-full', 'parity', 'parity-full'];
export const LEGACY_LABELS = ['parity', 'parity-full'];
/** The documents: the paths ci/merge-check.mjs merges without the reviewer's approval (UNREVIEWED_PATHS there). A
 * path ending in `/` is a folder, any other one file. Change both together. */
export const DOCUMENTS = ['docs/', 'AGENTS.md', 'CLAUDE.md', 'FINAL-REPORT.md'];
export const isDocument = (f) => DOCUMENTS.some((p) => (p.endsWith('/') ? f.startsWith(p) : f === p));

const range = (n) => Array.from({ length: n }, (_, i) => i + 1);
const count = (v, dflt) => { const n = Number(v ?? dflt); return Number.isInteger(n) && n >= 1 && n <= 32 ? n : NaN; };

/** Where the suite lives, relative to the repository root, from E2E_DIR ('.' or a folder). */
export function e2eRoot(e2eDir) {
  const d = (e2eDir ?? '.').trim().replace(/^\.\/?/, '').replace(/\/+$/, '');
  return d ? `${d}/` : '';
}

/**
 * When the legacy suite runs: 'all' on a schedule, by hand, or with the label `parity`/`parity-full`; on a pull
 * request that changes the suite, 'changed' when only spec files changed (those files), 'all' when anything else under
 * e2e/ or the Playwright config changed; otherwise 'none' (a push to main waits for the schedule). With `everyEvent`
 * (LEGACY_EVERY_PR), 'all' on every pull request and every push to main too.
 */
export function legacyPlan({ event, labels = [], changed = [], root = '', everyEvent = false }) {
  if (event === 'schedule' || event === 'workflow_dispatch') return { legacy: 'all', specs: [] };
  if (everyEvent && (event === 'pull_request' || event === 'push')) return { legacy: 'all', specs: [] };
  if (event !== 'pull_request') return { legacy: 'none', specs: [] };
  if (labels.some((l) => LEGACY_LABELS.includes(l))) return { legacy: 'all', specs: [] };
  const suite = changed.filter((f) => f.startsWith(`${root}e2e/`) || f === `${root}playwright.config.ts`);
  if (!suite.length) return { legacy: 'none', specs: [] };
  const spec = (f) => /\.spec\.[cm]?[jt]s$/.test(f) && (f.startsWith(`${root}e2e/specs/`) || f.startsWith(`${root}e2e/pending/`));
  if (suite.every(spec)) return { legacy: 'changed', specs: suite.map((f) => f.slice(root.length)).sort() };
  return { legacy: 'all', specs: [] };
}

/** Whether GitHub's list of a pull request's files may have left some out: it says it changes more files than were
 * listed, or its count is missing or not a number (then nothing says the list is whole). */
const COUNT = /^\s*\d+\s*$/;
export const listCut = (changedFiles, listed) => !COUNT.test(String(changedFiles ?? '')) || !COUNT.test(String(listed ?? ''))
  || Number(changedFiles) > Number(listed);

/** The plan. `tiers`: the variable's value; `labels`: the pull request's label names; `files`: every path a pull request
 * touches (an empty list is never taken for documents only); `changedFiles`, `listed`: the pull request's count of its
 * files and how many the list gave (a list that left some out, or a count that is missing or not a number, is never taken for documents only). */
export function e2ePlan({ tiers, event, ref, labels = [], files = [], changed = [], e2eDir = '.', shards = 2, legacyShards = 2,
  legacyEveryPr, changedFiles, listed }) {
  const on = (tiers ?? '').trim() === 'on';
  const pr = event === 'pull_request';
  const code = !pr || !files.length || files.some((f) => !isDocument(f)) || listCut(changedFiles, listed);
  const everyEvent = (legacyEveryPr ?? '').trim() === 'on';
  const lp = code ? legacyPlan({ event, labels, changed, root: e2eRoot(e2eDir), everyEvent }) : { legacy: 'none', specs: [] };
  // The comparison reads the whole new suite's reports, so a run that compares (the whole legacy suite) runs it too.
  const fullLabel = labels.some((l) => FULL_LABELS.includes(l)) || lp.legacy === 'all';
  const full = code && (!on || !pr || fullLabel);
  const nShards = count(shards, 2), nLegacy = count(legacyShards, 2);
  if (Number.isNaN(nShards) || Number.isNaN(nLegacy)) throw new Error('E2E_SHARDS and LEGACY_SHARDS must be whole numbers from 1 to 32');
  return {
    tiers: on,
    code,
    smoke: code && on && pr && !fullLabel,  // the whole suite covers the smoke set: never run both (one suite per event)
    full,
    mainRed: on && !pr && ref === 'refs/heads/main',
    checkMain: code && on && pr,
    shards: range(nShards),
    legacy: lp.legacy,
    legacySpecs: lp.specs,
    legacyShards: lp.legacy === 'all' ? range(nLegacy) : [1],
    legacyEveryPr: everyEvent,
  };
}

/** One line for the run's summary page. */
export function describe(p) {
  if (!p.code) return 'Documents only: the checks job alone; no unit, E2E or legacy job runs.';
  const legacy = { all: `; the legacy suite runs${p.legacyEveryPr ? ' (LEGACY_EVERY_PR: on every pull request and every push to main)' : ''}`, changed: `; the legacy suite runs the ${p.legacySpecs.length} changed spec file(s)`, none: '' }[p.legacy];
  if (!p.tiers) return `E2E: the whole suite in ${p.shards.length} shard(s) (two tiers off, the default)${legacy}.`;
  if (p.smoke) return `E2E: two tiers on; the smoke set and this pull request's tests; main must not be red${legacy}.`;
  if (p.checkMain) return `E2E: two tiers on; the whole suite (a label, or the comparison) in ${p.shards.length} shard(s); main must not be red${legacy}.`;
  return `E2E: two tiers on; the whole suite in ${p.shards.length} shard(s)${p.mainRed ? '; the red-main item is opened or closed from it' : ''}${legacy}.`;
}

/** The `e2e` job's verdict: every E2E job the plan started succeeded. Returns a list of reasons it did not. */
export function gateVerdict({ planResult, smoke, full, smokeResult, fullResult }) {
  if (planResult !== 'success') return [`checks: ${planResult || 'did not run'}`];
  const why = [];
  if (smoke === 'true' && smokeResult !== 'success') why.push(`e2e-smoke: ${smokeResult || 'did not run'}`);
  if (full === 'true' && fullResult !== 'success') why.push(`e2e-full: ${fullResult || 'did not run'}`);
  if (smoke !== 'true' && full !== 'true') why.push('the plan started no E2E job');
  return why;
}

export function parseLabels(s) {
  try { const v = JSON.parse(s || '[]'); return Array.isArray(v) ? v.filter((l) => typeof l === 'string') : []; } catch { return []; }
}

function main(argv, env) {
  if (argv.includes('--gate')) {
    const why = gateVerdict({ planResult: env.PLAN_RESULT, smoke: env.PLAN_SMOKE, full: env.PLAN_FULL,
      smokeResult: env.SMOKE_RESULT, fullResult: env.FULL_RESULT });
    for (const w of why) console.error(`e2e: ${w}`);
    if (!why.length) console.error('e2e: every E2E job this run planned has passed');
    return why.length ? 1 : 0;
  }
  const p = e2ePlan({ tiers: env.E2E_TIERS, event: env.EVENT, ref: env.REF, labels: parseLabels(env.LABELS),
    files: (env.FILES ?? '').split('\n').map((l) => l.trim()).filter(Boolean),
    changed: (env.CHANGED ?? '').split('\n').map((l) => l.trim()).filter(Boolean),
    e2eDir: env.E2E_DIR, shards: env.E2E_SHARDS, legacyShards: env.LEGACY_SHARDS, legacyEveryPr: env.LEGACY_EVERY_PR,
    changedFiles: env.PR_CHANGED_FILES, listed: env.LISTED });
  if (env.EVENT === 'pull_request' && listCut(env.PR_CHANGED_FILES, env.LISTED)) console.error(`checks: the pull request says it changes ${JSON.stringify(env.PR_CHANGED_FILES ?? null)} files and GitHub listed ${JSON.stringify(env.LISTED ?? null)}: taken for code`);
  const out = [
    `tiers=${p.tiers ? 'on' : 'off'}`, `code=${p.code}`, `smoke=${p.smoke}`, `full=${p.full}`, `main-red=${p.mainRed}`, `check-main=${p.checkMain}`,
    `shards=${JSON.stringify(p.shards)}`, `legacy=${p.legacy}`, `legacy-specs=${p.legacySpecs.join(' ')}`,
    `legacy-shards=${JSON.stringify(p.legacyShards)}`,
  ].join('\n') + '\n';
  if (env.GITHUB_OUTPUT) appendFileSync(env.GITHUB_OUTPUT, out); else process.stdout.write(out);
  if (env.GITHUB_STEP_SUMMARY) appendFileSync(env.GITHUB_STEP_SUMMARY, `${describe(p)}\n`);
  console.error(`checks: ${describe(p)}`);
  return 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2), process.env));
