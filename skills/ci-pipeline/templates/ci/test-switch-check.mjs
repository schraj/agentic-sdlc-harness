#!/usr/bin/env node
// Refuses a test switched off in the source: a skipped, focused, to-do, conditional or inverted test passes every job
// while checking nothing (an inverted test passes because its check fails). ci/junit-check.mjs refuses what the reports
// show at run time; this check refuses what they cannot show (Vitest's `it.fails` leaves no mark in its report) and
// stops the rest before anything runs. Node's standard library only.
//
//   node ci/test-switch-check.mjs [path...]        (default: the repository root, `.`)
//
// In a test file (JavaScript or TypeScript: a name `*.test.*` or `*.spec.*`, or any file under a folder `test`,
// `tests`, `__tests__` or `e2e`), it refuses any of the names skip, only, todo, fixme, fail, fails, skipIf, runIf:
//   - as a member, by dot, by bracket or by a template key (`it.skip`, `test.describe.skip`, `ctx.skip()`,
//     `test.fail`, `it['only']`, ``it[`fails`]``);
//   - as a key in braces: a name taken out by destructuring (`const { fails } = it`) or an option of a test call
//     (`{ skip: true }`, `{ 'only': true }`);
//   - as the type of a Playwright annotation (`{ annotation: { type: 'fail' } }`).
// In a C# file, an attribute that sets `Skip =` (`[Fact(Skip = "…")]`).
// The check reads text, not syntax: a comment or a call such as `assert.fail(…)` that uses one of the names is refused
// too. Name the variable otherwise, or throw. Exit 0 when nothing is switched off, 1 when something is (each place is
// named), 2 on a usage error.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const NAMES = ['skip', 'only', 'todo', 'fixme', 'fail', 'fails', 'skipIf', 'runIf'];
const W = `(?:${NAMES.join('|')})`;
/** Each form, with what the message calls it. */
export const FORMS = [
  ['a member', new RegExp(`\\.\\s*${W}\\b`, 'g')],
  ['a member by bracket', new RegExp(`\\[\\s*(['"\`])${W}\\1\\s*\\]`, 'g')],
  ['a key in braces (destructuring or an option)', new RegExp(`[{,]\\s*(['"]?)${W}\\1\\s*(?:[:,}]|=(?!=))`, 'g')],
  ['an annotation type', new RegExp(`\\bannotation\\s*:[^;]*?\\btype\\s*:\\s*(['"\`])${W}\\1`, 'g')],
];
export const DOTNET = ['an attribute that sets Skip', /\[[^\]]*\bSkip\s*=/g];

const SCRIPT = /\.[cm]?[jt]sx?$/;
const TEST_NAME = /\.(test|spec)\.[cm]?[jt]sx?$/;
const TEST_DIRS = new Set(['test', 'tests', '__tests__', 'e2e']);
const SKIP_DIRS = new Set(['node_modules', '.git', '.agentic', 'dist', 'build', 'out', 'coverage', 'test-results', 'playwright-report', 'bin', 'obj']);

/** Whether a path (relative, `/`-separated) is a file this check reads. */
export function isTestFile(f) {
  if (f.endsWith('.cs')) return true;
  if (!SCRIPT.test(f)) return false;
  return TEST_NAME.test(f) || f.split('/').slice(0, -1).some((d) => TEST_DIRS.has(d));
}

/** The places in one file's text where a test is switched off: [{ line, form, text }]. */
export function switchedOff(source, file) {
  const forms = file.endsWith('.cs') ? [DOTNET] : FORMS;
  const out = [];
  for (const [form, re] of forms) {
    for (const m of source.matchAll(re)) {
      const at = m.index + (m[0].match(/^[{,\s]*/)?.[0].length ?? 0);
      const line = source.slice(0, at).split('\n').length;
      out.push({ line, form, text: source.split('\n')[line - 1].trim() });
    }
  }
  return out.sort((a, b) => a.line - b.line);
}

function* walk(p, rel) {
  const st = statSync(p);
  if (st.isFile()) { yield [p, rel]; return; }
  for (const e of readdirSync(p, { withFileTypes: true })) {
    if (e.isDirectory() && SKIP_DIRS.has(e.name)) continue;
    yield* walk(path.join(p, e.name), rel ? `${rel}/${e.name}` : e.name);
  }
}

function main(argv) {
  if (argv.some((a) => a.startsWith('-'))) { console.error('usage: node ci/test-switch-check.mjs [path...]'); return 2; }
  let files = 0;
  const found = [];
  for (const root of argv.length ? argv : ['.']) {
    for (const [abs, rel] of walk(root, statSync(root).isFile() ? root : '')) {
      if (!isTestFile(rel)) continue;
      files++;
      for (const hit of switchedOff(readFileSync(abs, 'utf8'), rel)) found.push({ file: path.join(root, rel === root ? '' : rel), ...hit });
    }
  }
  if (found.length) {
    console.error(`test-switch-check: FAILED: a test is never switched off (no ${NAMES.join(', ')})`);
    for (const f of found) console.error(`  ${f.file}:${f.line}: ${f.form}: ${f.text}`);
    return 1;
  }
  console.log(`test-switch-check: ${files} test file(s), none switched off`);
  return 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2)));
