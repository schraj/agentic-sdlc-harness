#!/usr/bin/env node
// Refuses a test switched off in the source: a skipped, focused, to-do, conditional or inverted test passes every job
// while checking nothing (an inverted test passes because its check fails). ci/junit-check.mjs refuses what the reports
// show at run time; this check refuses what they cannot show (Vitest's `it.fails` leaves no mark in its report) and
// stops the rest before anything runs. Node's standard library only.
//
//   node ci/test-switch-check.mjs [path...]        (default: the repository root, `.`)
//
// What it reads. In a test file (JavaScript or TypeScript: a name `*.test.*` or `*.spec.*`, or any file under a folder
// `test`, `tests`, `__tests__` or `e2e`) it reads tokens, not text: comments are dropped, and the contents of strings,
// template literals and regular expressions are data, so a comment, a fixture string such as "test.skip('x')" or a
// list ['skip', 'only'] is never refused. `\uXXXX` and `\xXX` escapes in names and in bracket keys are decoded first.
// What it refuses, on a test receiver (it, test, describe, suite, bench, context, specify, and every chain from one:
// test.describe, test.step, test.info(), it.each(…)):
//   - a member named skip, only, todo, fixme, fail, fails, failing, skipIf, runIf, todoIf or if, by dot, by `?.`, or
//     by a bracket whose key is a plain string (`it.skip`, `test.describe.only`, `it.todoIf(c)(…)`, `it['fails']`);
//   - any bracket whose key is not a plain string (`it[k]`, ``it[`${x}`]``): what it names cannot be read;
//   - `Reflect.get(<receiver>, …)`;
//   - destructuring of a name from a receiver (`const { fails } = it`, `const { skip: s } = test`);
//   - a receiver assigned to another name (`const x = it`, `const d = test.describe`; `context` is left out, being
//     Playwright's browser context in most suites);
//   - an option skip, only, todo, fails or fixme whose value is anything but `false`, in an object written as an
//     argument of a receiver's call (`it('a', { skip: true }, …)`);
//   - testInfo, ctx or t followed by .skip(, .fixme( or .fail( (a test's context switching it off as it runs);
//   - a Playwright annotation whose type is one of the names (`annotation: { type: 'fail' }`,
//     `annotations.push({ type: 'skip' })`).
// In a C# file (comments and strings dropped): `Skip =` (and xUnit's SkipWhen/SkipUnless) inside a test attribute
// ([Fact(…)], [Theory(…)], [Test…(…)], [TestMethod…]), and the attributes [Ignore…] and [Explicit…]; an object
// initialiser such as `new Page { Skip = 10 }` is not an attribute.
// What it cannot see: an options object built elsewhere and passed by name (`const o = { skip: true }; it('a', o, …)`);
// a receiver reached some other way (a namespace import `v.it.skip`, a fixture made by `test.extend` under a new name,
// a receiver passed to a function); `this.skip()` in Mocha; a runtime skip by a library call (xUnit's Assert.Skip);
// reflection other than Reflect.get. The tests' own reports still show a skipped test to ci/junit-check.mjs.
// Exit 0 when nothing is switched off, 1 when something is (each place is named), 2 on a usage error.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

export const NAMES = ['skip', 'only', 'todo', 'fixme', 'fail', 'fails', 'failing', 'skipIf', 'runIf', 'todoIf', 'if'];
export const RECEIVERS = ['it', 'test', 'describe', 'suite', 'bench', 'context', 'specify'];
/** A test's context, which can switch the test off as it runs: only these calls on it are refused. */
export const CONTEXTS = ['testInfo', 'ctx', 't'];
export const CONTEXT_CALLS = ['skip', 'fixme', 'fail'];
export const OPTIONS = ['skip', 'only', 'todo', 'fails', 'fixme'];
/** Receivers whose assignment to another name is refused (`context` is a browser context in most Playwright suites). */
const ALIASED = RECEIVERS.filter((r) => r !== 'context');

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

// ------------------------------------------------------------------------------------------------ JavaScript tokens

const PUNCT = ['>>>=', '...', '===', '!==', '**=', '<<=', '>>=', '>>>', '&&=', '||=', '??=', '=>', '==', '!=', '<=', '>=', '&&',
  '||', '??', '?.', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '++', '--', '<<', '>>', '**'];
const REGEX_AFTER = new Set(['return', 'typeof', 'case', 'do', 'else', 'in', 'of', 'new', 'delete', 'void', 'throw', 'instanceof', 'yield', 'await']);

/** One escape at s[i] (s[i] === '\\'): [the character it stands for, the index after it]. */
function escape(s, i) {
  const c = s[i + 1];
  let m;
  if (c === 'u' && (m = /^\{([0-9a-fA-F]+)\}/.exec(s.slice(i + 2)))) return [String.fromCodePoint(parseInt(m[1], 16)), i + 2 + m[0].length];
  if (c === 'u' && (m = /^[0-9a-fA-F]{4}/.exec(s.slice(i + 2)))) return [String.fromCharCode(parseInt(m[0], 16)), i + 6];
  if (c === 'x' && (m = /^[0-9a-fA-F]{2}/.exec(s.slice(i + 2)))) return [String.fromCharCode(parseInt(m[0], 16)), i + 4];
  return [{ n: '\n', t: '\t', r: '\r', b: '\b', f: '\f', v: '\v', 0: '\0' }[c] ?? c ?? '', i + 2];
}

/** The tokens of a script: { t: 'id' | 'str' | 'tpl' | 'num' | 'p', v, line, dyn? }. Comments and regular expressions
 * are dropped; a string's and a static template's value is decoded; a template with a substitution is `dyn`, and the
 * tokens of its substitutions follow it. */
export function tokens(src) {
  const out = [];
  let i = 0, line = 1;
  const n = src.length;
  const templates = [];        // brace depths at which a template's substitution closes
  let depth = 0;
  const prev = () => out[out.length - 1];
  const regexAllowed = () => {
    const p = prev();
    if (!p) return true;
    if (p.t === 'id') return REGEX_AFTER.has(p.v);
    if (p.t === 'num' || p.t === 'str' || p.t === 'tpl') return false;
    return ![')', ']', '}'].includes(p.v);
  };
  const template = (start) => {          // i just past a backtick or a closing `}` of a substitution
    const tok = start ?? { t: 'tpl', v: '', line, dyn: false };
    if (!start) out.push(tok);
    while (i < n) {
      const c = src[i];
      if (c === '`') { i++; return; }
      if (c === '\\') { const [ch, j] = escape(src, i); tok.v += ch; if (ch === '\n') line++; i = j; continue; }
      if (c === '$' && src[i + 1] === '{') { tok.dyn = true; i += 2; templates.push({ depth, tok }); depth++; return; }
      if (c === '\n') line++;
      tok.v += c; i++;
    }
  };
  if (src.startsWith('#!')) while (i < n && src[i] !== '\n') i++;
  while (i < n) {
    const c = src[i];
    if (c === '\n') { line++; i++; continue; }
    if (/\s/.test(c)) { i++; continue; }
    if (c === '/' && src[i + 1] === '/') { while (i < n && src[i] !== '\n') i++; continue; }
    if (c === '/' && src[i + 1] === '*') {
      const end = src.indexOf('*/', i + 2);
      const stop = end < 0 ? n : end + 2;
      line += (src.slice(i, stop).match(/\n/g) ?? []).length; i = stop; continue;
    }
    if (c === '"' || c === "'") {
      const tok = { t: 'str', v: '', line };
      i++;
      while (i < n && src[i] !== c && src[i] !== '\n') {
        if (src[i] === '\\') { if (src[i + 1] === '\n') { line++; i += 2; continue; } const [ch, j] = escape(src, i); tok.v += ch; i = j; } else tok.v += src[i++];
      }
      if (src[i] === c) i++;
      out.push(tok); continue;
    }
    if (c === '`') { i++; template(); continue; }
    if (c === '/' && regexAllowed()) {
      let j = i + 1, cls = false;
      while (j < n && src[j] !== '\n') {
        if (src[j] === '\\') { j += 2; continue; }
        if (src[j] === '[') cls = true; else if (src[j] === ']') cls = false; else if (src[j] === '/' && !cls) break;
        j++;
      }
      i = j + 1;
      while (i < n && /[a-z]/i.test(src[i])) i++;
      out.push({ t: 'p', v: 'regex', line }); continue;
    }
    if (/[A-Za-z_$\\]/.test(c) || c.charCodeAt(0) > 127) {
      let v = '';
      while (i < n && (/[\w$]/.test(src[i]) || src[i] === '\\' || src.charCodeAt(i) > 127)) {
        if (src[i] === '\\') { const [ch, j] = escape(src, i); v += ch; i = j; } else v += src[i++];
      }
      out.push({ t: 'id', v, line }); continue;
    }
    if (/[0-9]/.test(c) || (c === '.' && /[0-9]/.test(src[i + 1] ?? ''))) {
      let j = i + 1;
      while (j < n && /[\w.]/.test(src[j])) j++;
      out.push({ t: 'num', v: src.slice(i, j), line }); i = j; continue;
    }
    if (c === '}' && templates.length && templates.at(-1).depth === depth - 1) {
      const { tok } = templates.pop();
      depth--; i++; template(tok); continue;
    }
    const p = PUNCT.find((q) => src.startsWith(q, i)) ?? c;
    if (p === '{') depth++;
    else if (p === '}') depth = Math.max(0, depth - 1);
    out.push({ t: 'p', v: p, line }); i += p.length;
  }
  return out;
}

const OPEN = { '(': ')', '[': ']', '{': '}' };
/** The index of the token that closes the group opened at k (or the last token). */
function close(toks, k) {
  const want = [];
  for (let j = k; j < toks.length; j++) {
    const v = toks[j].t === 'p' ? toks[j].v : '';
    if (OPEN[v]) want.push(OPEN[v]);
    else if (v === want.at(-1)) { want.pop(); if (!want.length) return j; }
  }
  return toks.length - 1;
}
const isP = (tok, v) => tok?.t === 'p' && tok.v === v;
const plainKey = (tok) => (tok?.t === 'str' || (tok?.t === 'tpl' && !tok.dyn) ? tok.v : null);

/** The keys of an object or pattern written from toks[open] (a `{`) to its close, at its own level or at every level:
 * [{ key, k (the key's token index), value: [tokens] | null for a shorthand }]. */
function objectKeys(toks, open, deep = false) {
  const end = close(toks, open), keys = [];
  let level = 0;
  for (let j = open + 1; j < end; j++) {
    const v = toks[j].t === 'p' ? toks[j].v : '';
    if (OPEN[v]) { level++; continue; }
    if (v && Object.values(OPEN).includes(v)) { level--; continue; }
    if (level && !deep) continue;
    const before = toks[j - 1];
    if (!(isP(before, '{') || isP(before, ','))) continue;
    const key = toks[j].t === 'id' ? toks[j].v : plainKey(toks[j]);
    if (key === null) continue;
    const after = toks[j + 1];
    if (isP(after, ':')) {
      let e = j + 2, l = 0;
      for (; e < end; e++) {
        const w = toks[e].t === 'p' ? toks[e].v : '';
        if (OPEN[w]) l++; else if (w && Object.values(OPEN).includes(w)) { if (!l) break; l--; } else if (w === ',' && !l) break;
      }
      keys.push({ key, k: j, value: toks.slice(j + 2, e) });
    } else if (isP(after, ',') || isP(after, '}') || isP(after, '=')) keys.push({ key, k: j, value: null });
  }
  return keys;
}

/** Whether a Playwright annotation value (the tokens from k, a `{` or `[`) has a type among the names. */
function annotationType(toks, k) {
  if (!isP(toks[k], '{') && !isP(toks[k], '[')) return null;
  const end = close(toks, k);
  for (let j = k; j < end; j++) {
    if (toks[j].t === 'id' && toks[j].v === 'type' && isP(toks[j + 1], ':') && NAMES.includes(plainKey(toks[j + 2]))) return toks[j + 2];
  }
  return null;
}

function scriptSwitches(src) {
  const toks = tokens(src), hits = [];
  const hit = (tok, form) => hits.push({ line: tok.line, form });
  const notMember = (k) => !isP(toks[k - 1], '.') && !isP(toks[k - 1], '?.');
  for (let k = 0; k < toks.length; k++) {
    const tok = toks[k];
    if (tok.t === 'id' && notMember(k) && RECEIVERS.includes(tok.v)) {
      // a chain from a test receiver: members, brackets and calls
      let j = k + 1, called = false;
      while (j < toks.length) {
        if ((isP(toks[j], '.') || isP(toks[j], '?.')) && toks[j + 1]?.t === 'id') {
          if (NAMES.includes(toks[j + 1].v)) hit(toks[j + 1], 'a switch name on a test receiver');
          j += 2;
        } else if (isP(toks[j], '?.') && (isP(toks[j + 1], '[') || isP(toks[j + 1], '('))) {
          j += 1;
        } else if (isP(toks[j], '[')) {
          const end = close(toks, j), key = end === j + 2 ? plainKey(toks[j + 1]) : null;
          if (key === null) hit(toks[j], 'a computed member of a test receiver (its name cannot be read)');
          else if (NAMES.includes(key)) hit(toks[j + 1], 'a switch name on a test receiver, by bracket');
          j = end + 1;
        } else if (isP(toks[j], '(')) {
          const end = close(toks, j);
          // the options of the call: an object written as one of its arguments
          for (let a = j + 1; a < end; a++) {
            if (isP(toks[a], '{') && (isP(toks[a - 1], '(') || isP(toks[a - 1], ',')) && close(toks, a) <= end) {
              for (const { key, k: at, value } of objectKeys(toks, a)) {
                if (OPTIONS.includes(key) && !(value && value.length === 1 && value[0].t === 'id' && value[0].v === 'false')) hit(toks[at], 'an option of a test call');
              }
              a = close(toks, a);
            } else if (OPEN[toks[a].t === 'p' ? toks[a].v : '']) a = close(toks, a);
          }
          called = true;
          j = end + 1;
        } else break;
      }
      // the receiver, or a member of it, under another name: `= it;`, `= test.describe,`
      if (!called && isP(toks[k - 1], '=') && !isP(toks[k - 2], '}') && !isP(toks[k - 2], ']') && ALIASED.includes(tok.v) && !isP(toks[j], '[')) hit(tok, 'a test receiver under another name');
      // destructuring from a receiver: `{ fails } = it`, `{ skip: s } = test.describe`
      if (isP(toks[k - 1], '=') && isP(toks[k - 2], '}')) {
        let open = k - 2, l = 0;
        for (; open >= 0; open--) { if (isP(toks[open], '}')) l++; else if (isP(toks[open], '{') && !--l) break; }
        if (open >= 0 && objectKeys(toks, open, true).some(({ key }) => NAMES.includes(key))) hit(tok, 'a switch name destructured from a test receiver');
      }
    }
    if (tok.t === 'id' && notMember(k) && CONTEXTS.includes(tok.v) && isP(toks[k + 1], '.') && CONTEXT_CALLS.includes(toks[k + 2]?.v) && isP(toks[k + 3], '(')) {
      hit(toks[k + 2], "a switch called on the test's context");
    }
    if (tok.t === 'id' && tok.v === 'Reflect' && isP(toks[k + 1], '.') && toks[k + 2]?.v === 'get' && isP(toks[k + 3], '(') && RECEIVERS.includes(toks[k + 4]?.v)) {
      hit(tok, 'Reflect.get on a test receiver');
    }
    if ((tok.t === 'id' && tok.v === 'annotation') || plainKey(tok) === 'annotation') {
      if (isP(toks[k + 1], ':')) { const t = annotationType(toks, k + 2); if (t) hit(t, 'an annotation type'); }
    }
    if (tok.t === 'id' && tok.v === 'annotations' && isP(toks[k + 1], '.') && toks[k + 2]?.v === 'push' && isP(toks[k + 3], '(')) {
      const end = close(toks, k + 3);
      for (let a = k + 4; a < end; a++) { const t = annotationType(toks, a); if (t) { hit(t, 'an annotation type'); break; } }
    }
  }
  return hits;
}

// ------------------------------------------------------------------------------------------------ C#

/** C# source with comments and the contents of strings and characters blanked (lines kept). */
export function blankCsharp(src) {
  let out = '', i = 0;
  const n = src.length;
  const keep = (s) => s.replace(/[^\n]/g, ' ');
  while (i < n) {
    const c = src[i];
    if (c === '/' && src[i + 1] === '/') { const e = src.indexOf('\n', i); const stop = e < 0 ? n : e; out += keep(src.slice(i, stop)); i = stop; continue; }
    if (c === '/' && src[i + 1] === '*') { const e = src.indexOf('*/', i + 2); const stop = e < 0 ? n : e + 2; out += keep(src.slice(i, stop)); i = stop; continue; }
    const raw = /^\$*"""/.exec(src.slice(i, i + 8));
    if (raw) { const e = src.indexOf('"""', i + raw[0].length); const stop = e < 0 ? n : e + 3; out += '"' + keep(src.slice(i + 1, stop - 1)) + '"'; i = stop; continue; }
    const verbatim = /^(?:@\$|\$@|@)"/.exec(src.slice(i, i + 3));
    if (verbatim) {
      let j = i + verbatim[0].length;
      while (j < n && !(src[j] === '"' && src[j + 1] !== '"')) j += src[j] === '"' ? 2 : 1;
      out += '"' + keep(src.slice(i + 1, j)) + '"'; i = j + 1; continue;
    }
    if (c === '"' || c === "'" || (c === '$' && src[i + 1] === '"')) {
      const s = c === '$' ? i + 1 : i, q = src[s];
      let j = s + 1;
      while (j < n && src[j] !== q && src[j] !== '\n') j += src[j] === '\\' ? 2 : 1;
      out += src.slice(i, s + 1) + keep(src.slice(s + 1, j));
      if (src[j] === q) { out += q; j++; }
      i = j; continue;
    }
    out += c; i++;
  }
  return out;
}

const TEST_ATTRIBUTE = /^(?:Fact|Theory|Test\w*)$/;
const OFF_ATTRIBUTE = /^(?:Ignore|Explicit)\w*$/;

function csharpSwitches(src) {
  const text = blankCsharp(src), hits = [];
  for (let i = 0; i < text.length; i++) {
    if (text[i] !== '[') continue;
    // the attribute section that starts here: a list of `Name` or `Name(…)`, separated by commas
    let j = i + 1, l = 0;
    for (; j < text.length; j++) {
      if (text[j] === '(') l++; else if (text[j] === ')') l--; else if (text[j] === ']' && !l) break; else if (text[j] === '[' && !l) break;
    }
    if (text[j] !== ']') continue;
    const body = text.slice(i + 1, j).replace(/^\s*\w+\s*:(?!:)/, '');   // a target such as `method:`
    const parts = [];
    let depth = 0, from = 0;
    for (let k = 0; k <= body.length; k++) {
      if (body[k] === '(') depth++; else if (body[k] === ')') depth--;
      else if ((body[k] === ',' && !depth) || k === body.length) { parts.push(body.slice(from, k)); from = k + 1; }
    }
    const attrs = parts.map((p) => /^\s*([A-Za-z_][\w.]*)\s*(?:\(([\s\S]*)\))?\s*$/.exec(p));
    if (!attrs.length || attrs.some((m) => !m)) continue;      // not an attribute section: an indexer, an array
    const line = text.slice(0, i).split('\n').length;
    for (const [, full, args] of attrs) {
      const name = full.split('.').at(-1).replace(/Attribute$/, '');
      if (OFF_ATTRIBUTE.test(name)) hits.push({ line, form: 'an attribute that switches the test off' });
      else if (TEST_ATTRIBUTE.test(name) && args !== undefined && /\bSkip(?:When|Unless)?\s*=/.test(args)) hits.push({ line, form: 'an attribute that sets Skip' });
    }
  }
  return hits;
}

/** The places in one file's text where a test is switched off: [{ line, form, text }]. */
export function switchedOff(source, file) {
  const lines = source.split('\n');
  const hits = file.endsWith('.cs') ? csharpSwitches(source) : scriptSwitches(source);
  const seen = new Set();
  return hits.filter((h) => !seen.has(`${h.line}\0${h.form}`) && seen.add(`${h.line}\0${h.form}`))
    .map((h) => ({ ...h, text: (lines[h.line - 1] ?? '').trim() }))
    .sort((a, b) => a.line - b.line);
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
    console.error(`test-switch-check: FAILED: a test is never switched off (no ${NAMES.join(', ')} on a test receiver)`);
    for (const f of found) console.error(`  ${f.file}:${f.line}: ${f.form}: ${f.text}`);
    return 1;
  }
  console.log(`test-switch-check: ${files} test file(s), none switched off`);
  return 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2)));
