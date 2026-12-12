#!/usr/bin/env node
// Fails a test job whose JUnit reports hold a skipped test, an inverted test, or no test at all: a test switched off,
// a test that passes because its check fails, or a run that found nothing to run, passes every other step while
// checking nothing. A failed test is the test runner's to report. Playwright marks an inverted test (`test.fail`, or
// the annotation `fail`) with the property `fail`; Vitest's `it.fails` leaves no mark in its report, so
// ci/test-switch-check.mjs refuses it in the source instead. Node's standard library only.
//
//   node ci/junit-check.mjs [--allow-empty] <report.xml>...
//
// --allow-empty: the reports may hold no test (a shard of a split suite can be empty; the suite as a whole is checked
// elsewhere). A skipped or inverted test, or a missing report, fails even then. Exit 0 when the reports pass, 1 when
// they do not, 2 on a usage error.
import { readFileSync, existsSync } from 'node:fs';

const args = process.argv.slice(2);
const allowEmpty = args.includes('--allow-empty');
const files = args.filter((a) => a !== '--allow-empty');
if (!files.length) { console.error('usage: node ci/junit-check.mjs [--allow-empty] <report.xml>...'); process.exit(2); }

const unescape = (s) => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&apos;/g, "'").replace(/&amp;/g, '&');
const CASE = /<testcase\b([^>]*?)(?:\/>|>([\s\S]*?)<\/testcase>)/g;
const attr = (attrs, name) => unescape(attrs.match(new RegExp(`\\b${name}="([^"]*)"`))?.[1] ?? '');

let total = 0;
const skipped = [];
const inverted = [];
const problems = [];
for (const file of files) {
  if (!existsSync(file)) { problems.push(`${file}: no such report`); continue; }
  for (const [, attrs, body] of readFileSync(file, 'utf8').matchAll(CASE)) {
    total++;
    const id = `${attr(attrs, 'classname')} :: ${attr(attrs, 'name')}`;
    if (/<skipped\b/.test(body ?? '')) skipped.push(id);
    if (/<property\s+name="fail"/.test(body ?? '')) inverted.push(id);
  }
}
if (skipped.length) problems.push(`${skipped.length} skipped test(s); a test is never switched off:\n${skipped.map((s) => `  - ${s}`).join('\n')}`);
if (inverted.length) problems.push(`${inverted.length} inverted test(s), which pass because their check fails:\n${inverted.map((s) => `  - ${s}`).join('\n')}`);
if (!total && !allowEmpty) problems.push(`no test in ${files.join(', ')}: a run that found nothing to run checks nothing`);
if (problems.length) {
  console.error(`junit-check: FAILED\n${problems.join('\n')}`);
  process.exit(1);
}
console.log(`junit-check: ${total} test(s), none skipped or inverted, in ${files.length} report(s)`);
