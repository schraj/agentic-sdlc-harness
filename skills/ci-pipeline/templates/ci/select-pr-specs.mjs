#!/usr/bin/env node
// The E2E tests a pull request runs with two tiers on (the ci-pipeline skill, "Two tiers"):
//   - the smoke set: tests with `@smoke` in the title;
//   - the tests the work item's contract cites: the `test:` entries that live in the suite of the evidence files
//     (.agent/evidence/<item>.yaml) the pull request adds or changes, and the story ids (`stories:`) and design
//     statements (`design:`) of the contracts (.agent/contracts/<item>.yaml) it adds or changes, which test titles carry;
//   - every spec file the pull request adds or changes;
//   - whatever a line of the pull request's description beginning `e2e:` names: spec paths, folders or ids
//     (e.g. `e2e: checkout/ S-02.01 A11`). A repository without contracts uses this line instead.
// Nothing is guessed from changed source files.
//
//   node ci/select-pr-specs.mjs --base <sha> [--head HEAD] [--test-dir e2e/specs] [--body-file <file>]
//
// --test-dir is Playwright's testDir, relative to the repository root (default: $E2E_DIR/e2e/specs). The description
// may also come in $PR_BODY. Prints one Playwright `--grep` pattern on stdout; what was chosen and why goes to stderr.
// Playwright matches --grep against "<project> <file, relative to testDir> <describe titles> <test title>".
// Exit status: 0 ok; 2 usage, or a token on an `e2e:` line that names no spec path, folder or id (it says which).
import { execFileSync } from 'node:child_process';
import { existsSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const SMOKE_TAG = '@smoke';
export const CONTRACT_FILE = /^\.agent\/contracts\/[^/]+\.yaml$/;
export const EVIDENCE_FILE = /^\.agent\/evidence\/[^/]+\.yaml$/;
const ID = /^[A-Za-z]{1,6}-?\d+(\.\d+)*$/;            // S-02.01.03, S-02.01 (its stories), A11, QR-3
const SPEC = /\.spec\.[cm]?[jt]s$/;

export const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
const unquote = (s) => s.trim().replace(/\s+#.*$/, '').replace(/^(['"])(.*)\1$/, '$2').trim();

/** A pattern for a file or folder (relative to testDir) as it appears in the grep string. */
const filePattern = (rel) => (rel.endsWith('/') ? `(?:^| )${escape(rel)}` : `(?:^| )${escape(rel)}(?: |$)`);
/** A pattern for an id as a whole word; an id also selects the ids under it (S-02.01 selects S-02.01.03). */
export const idPattern = (id) => `(?<![\\w.-])${escape(id)}(?:\\.\\d+)*(?![\\w-]|\\.\\d)`;

/** The tokens of every `e2e:` line of a pull request description (separated by spaces or commas). */
export function e2eTokens(body) {
  return (body ?? '').split(/\r?\n/).flatMap((line) => {
    const m = /^\s*e2e:\s*(.*)$/i.exec(line);
    return m ? m[1].split(/[\s,]+/).filter(Boolean) : [];
  });
}

/** A top-level list in a small YAML file, flow (`key: [a, b]`) or block (`key:` then `- a` lines). */
export function yamlList(text, key) {
  const flow = new RegExp(`^${key}:\\s*\\[([^\\]]*)\\]`, 'm').exec(text ?? '');
  if (flow) return flow[1].split(',').map(unquote).filter(Boolean);
  const block = new RegExp(`^${key}:[ \\t]*(?:#.*)?\\r?\\n((?:[ \\t]+-.*\\r?\\n?)+)`, 'm').exec(text ?? '');
  return block ? [...block[1].matchAll(/^[ \t]+-[ \t]*(.+)$/gm)].map((m) => unquote(m[1])).filter(Boolean) : [];
}

/** The `test: <path>::<name>` references of an evidence manifest. */
export function evidenceTests(text) {
  return [...(text ?? '').matchAll(/^\s*(?:-\s*)?test:\s*(.+)$/gm)].map((m) => unquote(m[1]))
    .map((t) => { const i = t.indexOf('::'); return i > 0 ? { file: t.slice(0, i), name: t.slice(i + 2) } : null; })
    .filter(Boolean);
}

/**
 * The selection. `testDir`: Playwright's testDir relative to the repository root; `changed`: paths the pull request
 * adds or changes (repository-relative, deletions excluded); `body`: its description; `contracts`, `evidence`: the texts
 * of the contract and evidence files it adds or changes; `exists(rel)`: 'file' when testDir/rel is a spec file, 'dir'
 * when it is a folder, else false.
 */
export function selectSpecs({ testDir = 'e2e/specs', changed = [], body = '', contracts = [], evidence = [], exists = () => false }) {
  const root = `${testDir.replace(/^\.\/?/, '').replace(/\/+$/, '')}/`;
  const rel = (p) => {
    const t = p.replace(/^\.\//, '');
    return t.startsWith(root) ? t.slice(root.length) : t;
  };
  const files = [...new Set(changed.filter((f) => f.startsWith(root) && SPEC.test(f)).map(rel))].sort();
  const cited = [], outside = [];
  for (const t of evidence.flatMap(evidenceTests)) {
    if (t.file.replace(/^\.\//, '').startsWith(root)) cited.push({ file: rel(t.file), name: t.name });
    else outside.push(`${t.file}::${t.name}`);
  }
  const ids = contracts.flatMap((c) => [...yamlList(c, 'stories'), ...yamlList(c, 'design')]).filter((i) => ID.test(i));
  const paths = [], errors = [];
  for (const raw of e2eTokens(body)) {
    const t = rel(raw.replace(/\/+$/, ''));
    if (ID.test(t)) ids.push(t);
    else if (exists(t) === 'dir') paths.push(`${t}/`);
    else if (exists(t) === 'file') paths.push(t);
    else errors.push(`"${raw}" on the e2e: line is neither an id (a story, a feature, a statement) nor a spec file or folder under ${root}`);
  }
  const parts = [escape(SMOKE_TAG), ...files.map(filePattern), ...paths.map(filePattern),
    ...cited.map((c) => `${filePattern(c.file).replace(/\(\?: \|\$\)$/, ' ')}.*${escape(c.name)}`),
    ...[...new Set(ids)].map(idPattern)];
  return { pattern: [...new Set(parts)].join('|'), files, paths, cited, outside, ids: [...new Set(ids)], errors };
}

function main(argv, env) {
  const arg = (name, dflt) => { const i = argv.indexOf(name); return i >= 0 ? argv[i + 1] : dflt; };
  const base = arg('--base'), head = arg('--head', 'HEAD');
  if (!base) { console.error('usage: select-pr-specs.mjs --base <sha> [--head HEAD] [--test-dir DIR] [--body-file FILE]'); return 2; }
  const e2eDir = (env.E2E_DIR ?? '.').replace(/^\.\/?/, '').replace(/\/+$/, '');
  const testDir = arg('--test-dir', `${e2eDir ? `${e2eDir}/` : ''}e2e/specs`);
  const root = execFileSync('git', ['rev-parse', '--show-toplevel'], { encoding: 'utf8' }).trim();
  // Three dots: what the pull request changes since it left the base, not what the base gained meanwhile.
  const changed = execFileSync('git', ['diff', '--name-only', '--diff-filter=d', `${base}...${head}`], { cwd: root, encoding: 'utf8' })
    .split('\n').filter(Boolean);
  const read = (f) => (f && existsSync(path.join(root, f)) ? readFileSync(path.join(root, f), 'utf8') : '');
  const body = arg('--body-file') ? readFileSync(arg('--body-file'), 'utf8') : env.PR_BODY ?? '';
  const exists = (p) => {
    const full = path.join(root, testDir, p);
    if (!existsSync(full)) return false;
    if (statSync(full).isDirectory()) return 'dir';
    return SPEC.test(p) ? 'file' : false;
  };
  // The work items of this pull request: the contracts and evidence it adds or changes, not those already on the base.
  const s = selectSpecs({ testDir, changed, body, exists,
    contracts: changed.filter((f) => CONTRACT_FILE.test(f)).map(read),
    evidence: changed.filter((f) => EVIDENCE_FILE.test(f)).map(read) });
  for (const e of s.errors) console.error(`select-pr-specs: ${e}`);
  if (s.errors.length) return 2;
  console.error(`select-pr-specs: the smoke set (${SMOKE_TAG})`);
  for (const f of s.files) console.error(`select-pr-specs: changed in this pull request: ${f}`);
  for (const c of s.cited) console.error(`select-pr-specs: cited by the contract's evidence: ${c.file} › ${c.name}`);
  for (const o of s.outside) console.error(`select-pr-specs: cited, not in the E2E suite (run by its own job): ${o}`);
  for (const i of s.ids) console.error(`select-pr-specs: tests whose titles carry ${i}`);
  for (const p of s.paths) console.error(`select-pr-specs: named on the e2e: line: ${p}`);
  console.log(s.pattern);
  return 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2), process.env));
