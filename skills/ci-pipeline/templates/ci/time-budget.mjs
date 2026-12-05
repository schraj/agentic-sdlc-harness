#!/usr/bin/env node
// Time budget per test and per spec file (the ci-pipeline skill, "Fast from the first commit"), from Playwright's
// JUnit reports. Writes the tests and files over budget and the slowest ones to $GITHUB_STEP_SUMMARY (stdout when
// unset) and one warning annotation per file over budget. It never fails the job: a file over budget is a ledger task.
//
//   node ci/time-budget.mjs [--test-budget 15] [--file-budget 120] <junit.xml>...
//
// Budgets in seconds; the defaults come from $E2E_TEST_BUDGET_S and $E2E_FILE_BUDGET_S when set.
import { appendFileSync, existsSync, readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/** Every test case of JUnit XML texts: { file, title, seconds }. */
export function testTimes(xmls) {
  const out = [];
  for (const xml of xmls) {
    for (const m of xml.matchAll(/<testcase\b([^>]*?)(?:\/>|>)/g)) {
      const attr = (n) => new RegExp(`\\b${n}="([^"]*)"`).exec(m[1])?.[1] ?? '';
      out.push({ file: attr('classname'), title: attr('name'), seconds: Number(attr('time')) || 0 });
    }
  }
  return out;
}

/** Tests and files over budget, and the slowest of each, slowest first. */
export function overBudget(tests, testBudget, fileBudget, top = 5) {
  const files = new Map();
  for (const t of tests) files.set(t.file, (files.get(t.file) ?? 0) + t.seconds);
  const fileList = [...files].map(([file, seconds]) => ({ file, seconds })).sort((a, b) => b.seconds - a.seconds);
  const testList = [...tests].sort((a, b) => b.seconds - a.seconds);
  return {
    tests: testList.filter((t) => t.seconds > testBudget), files: fileList.filter((f) => f.seconds > fileBudget),
    slowestTests: testList.slice(0, top), slowestFiles: fileList.slice(0, top),
    total: tests.reduce((s, t) => s + t.seconds, 0), count: tests.length,
  };
}

export function render(r, testBudget, fileBudget) {
  const s = (x) => `${x.toFixed(1)} s`;
  const lines = [`### Time budget (${testBudget} s a test, ${fileBudget} s a file)`, '',
    `${r.count} test(s), ${s(r.total)} of test time; ${r.tests.length} test(s) and ${r.files.length} file(s) over budget.`, ''];
  if (r.files.length || r.tests.length) {
    lines.push('Over budget (each a ledger task):', '');
    for (const f of r.files) lines.push(`- file \`${f.file}\`: ${s(f.seconds)}`);
    for (const t of r.tests) lines.push(`- test \`${t.file}\` › ${t.title}: ${s(t.seconds)}`);
    lines.push('');
  }
  lines.push('Slowest files: ' + r.slowestFiles.map((f) => `\`${f.file}\` ${s(f.seconds)}`).join(', '));
  lines.push('', 'Slowest tests: ' + r.slowestTests.map((t) => `${t.title} ${s(t.seconds)}`).join('; '));
  return lines.join('\n') + '\n';
}

function main(argv, env) {
  const opt = (n, d) => { const i = argv.indexOf(n); return i >= 0 ? argv[i + 1] : d; };
  const testBudget = Number(opt('--test-budget', env.E2E_TEST_BUDGET_S ?? 15));
  const fileBudget = Number(opt('--file-budget', env.E2E_FILE_BUDGET_S ?? 120));
  const files = argv.filter((a, i) => !a.startsWith('--') && !argv[i - 1]?.startsWith('--') && existsSync(a));
  const r = overBudget(testTimes(files.map((f) => readFileSync(f, 'utf8'))), testBudget, fileBudget);
  const md = render(r, testBudget, fileBudget);
  if (env.GITHUB_STEP_SUMMARY) appendFileSync(env.GITHUB_STEP_SUMMARY, md); else process.stdout.write(md);
  for (const f of r.files) console.log(`::warning title=over time budget::${f.file} took ${f.seconds.toFixed(1)} s (budget ${fileBudget} s)`);
  return 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2), process.env));
