#!/usr/bin/env node
// Refuses a test switched off in the source: a skipped, focused, to-do, conditional or inverted test passes every job
// while checking nothing (an inverted test passes because its check fails). ci/junit-check.mjs refuses a skipped or
// focused-away test afterwards, from the reports; an INVERTED test (Vitest's `it.fails`, Jest's and Bun's
// `test.failing`, an option `{ fails: true }`) leaves no mark in any report, so this check is the only thing that sees
// it. Node's standard library only.
//
//   node ci/test-switch-check.mjs [path...]        (default: the repository root, `.`)
//
// It reads every test file: JavaScript or TypeScript named `*.test.*` or `*.spec.*` or under a folder `test`, `tests`,
// `__tests__` or `e2e`, and C# files. Two layers read a script.
//
// Layer A, the inverted family, on the raw text (after decoding `\uXXXX`, `\u{…}` and `\xXX` escapes; comments and
// strings are NOT removed, and any receiver counts). It does not depend on the tokens of layer B, so a literal that
// layer B mis-reads cannot hide an inverted test. It refuses:
//   - a member fails, failing, fixme, skipIf, runIf or todoIf: `.fails`, `?.fails`, `. fails` with spaces, line breaks
//     or comments between, and a bracket with a string or template key (`['fails']`, ``[`fails`]``);
//   - a call or tagged use of xit, xdescribe, xtest, xcontext, fit or fdescribe (also with `.each`);
//   - fails or failing as an object key with a value other than `false`, quoted or computed (`{ ['fails']: 1 }`), or as
//     a name alone between `{`/`,` and `,`/`}`/`=` (shorthand, destructuring).
//   So a comment or a fixture string that contains `it.fails(` is refused too. Write such a fixture from two pieces:
//   `'it.fa' + 'ils('`. A test title that merely contains the word ("fails when the limit is exceeded") passes.
//
// Layer B, the rest (skip, only, todo, fail, if), on tokens: comments are dropped and strings, templates and regular
// expressions are data, so `"test.skip('x')"`, `['skip', 'only']` or `{ params: { skip: 0 } }` pass. A test receiver is
// it, test, describe, suite, bench, context or specify; also a receiver in parentheses `(it)`, a member of
// globalThis/global/window/self, of a namespace import or of `require(…)`, and a name it was given:
// `import { it as x }`, `const { it: x } = require(…)`, `const x = it`, `const x = (it)`, `const x = c && it`, a rest
// or array pattern `const { ...r } = it`, `const [x] = [it]`, and `const t = base.extend(…)` (a name given to `context`,
// Playwright's browser context in most suites, is not followed). Renaming is not refused
// (`import { test as base }` and `base.extend({…})` is the fixture pattern). It refuses:
//   - a member skip, only, todo, fail or if of a receiver (by dot, `?.` or a plain string in brackets) that is called,
//     tagged or chained (`test.skip(`, ``test.skip`…` ``, `describe.skip.each`), or stored (`const off = it.skip`,
//     `run = c ? it : it.skip`); read or assigned it passes (`if (test.skip)` on a loop variable, `suite.only = 3`);
//   - a used bracket whose key is not a plain string (`it[k](…)`): what it names cannot be read;
//   - `Reflect.get(<receiver>, …)`, also as `Reflect['get']` or through a name given to Reflect;
//   - destructuring a switch name from a receiver (`const { skip } = test`, `const { ['skip']: s } = it`);
//   - an option skip, only, todo, fixme, fails or failing whose value is anything but `false`, in an object written as
//     an argument of a receiver's call, also by a computed literal key or a spread object literal
//     (`it('a', { ['skip']: true }, …)`); not in `.extend(…)`, whose keys are fixtures;
//   - the context switching a test off as it runs: testInfo (and a test callback's second parameter) `.skip(`,
//     `.fixme(`, `.fail(`; ctx, context, t (and a test callback's first parameter) `.skip(`, `.todo(`; `skip`
//     destructured from a test callback's first parameter (`({ skip }) => skip()`). `t.fail('boom')` (AVA, tape)
//     passes. A callback of `.each`/`.for` takes its rows, not a context, and is left alone;
//   - a Playwright annotation whose type is skip, only, todo, fixme, fail, fails or failing.
// When a string, template, regular expression, comment or JSX element is still open at the end of the file (or a string
// or regular expression at the end of its line), the file is refused: the check could not read it.
//
// C# (comments and strings, interpolations included, blanked): the attributes [Ignore] and [Explicit] by exact name
// (`[Ignore("…")]`, also after another attribute in the same brackets; not [IgnoreDataMember], not an indexer
// `opts[IgnoreCase]`); in a test attribute ([Fact], [Theory], [Test…], also qualified as `global::Xunit.Fact` or
// sharing its brackets), a named argument Skip, SkipWhen, SkipUnless, Ignore or IgnoreReason, or Explicit other than
// `false`. `new Page { Skip = 10 }` is not an attribute.
//
// What it still does not see: a name built at run time (`it['fa' + 'ils']` is refused as unreadable, but
// `const k = 'fa' + 'ils'` read through reflection is not); reflection other than the forms above
// (`Object.getOwnPropertyDescriptor(it, k)`, `Reflect.get` under a name given to the function itself); a receiver passed
// to a function and switched there (`g(it)` with `r.skip(` inside; `r.fails(` is layer A's); an options object built
// elsewhere and passed by name (`const o = { skip: true }; it('a', o, …)`); Mocha's `this.skip()`; a context
// parameter with another name used from a nested function; in C#, a derived or aliased attribute (`class SkipFact :
// FactAttribute`, `using F = Xunit.FactAttribute`), `#if` around a test, NUnit's `[Platform(Exclude = …)]`, and a skip
// by a library call at run time (xUnit's `Assert.Skip`). A test skipped at run time still shows in its report, which
// ci/junit-check.mjs reads; an inverted one hidden this way does not.
// Exit 0 when nothing is switched off, 1 when something is (each place is named), 2 on a usage error.
import { readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/** Layer A: members that invert or condition a test, refused on any receiver in the raw text. */
export const INVERTED = ['fails', 'failing', 'fixme', 'skipIf', 'runIf', 'todoIf'];
/** Layer A: functions that skip or focus by their name alone. */
export const PREFIXED = ['xit', 'xdescribe', 'xtest', 'xcontext', 'fit', 'fdescribe'];
/** Layer B: members refused on a test receiver when used. */
export const NAMES = ['skip', 'only', 'todo', 'fail', 'if'];
export const RECEIVERS = ['it', 'test', 'describe', 'suite', 'bench', 'context', 'specify'];
export const OPTIONS = ['skip', 'only', 'todo', 'fixme', 'fails', 'failing'];
const SWITCHES = [...NAMES, ...INVERTED];
const ANNOTATIONS = ['skip', 'only', 'todo', 'fixme', 'fail', 'fails', 'failing'];
const INFO_CALLS = ['skip', 'fixme', 'fail'];
const CTX_CALLS = ['skip', 'todo'];
/** A test's context, which can switch the test off as it runs: only these calls on it are refused. */
export const CONTEXTS = { testInfo: INFO_CALLS, ctx: CTX_CALLS, context: CTX_CALLS, t: CTX_CALLS };
const GLOBALS = ['globalThis', 'global', 'window', 'self'];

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

// ------------------------------------------------------------------------------------------------ layer A: raw text

/** The text with `\uXXXX`, `\u{…}` and `\xXX` escapes decoded (a decoded line break is left as written). */
export function decodeEscapes(src) {
  return src.replace(/\\u\{([0-9a-fA-F]{1,6})\}|\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})/g, (m, a, b, c) => {
    const code = parseInt(a ?? b ?? c, 16);
    if (code > 0x10ffff || code === 10 || code === 13) return m;
    return String.fromCodePoint(code);
  });
}

const GAP = String.raw`(?:\s|\/\*[\s\S]*?\*\/|\/\/[^\n]*(?:\n|$))*`;
const Q = '[\'"`]';
const alt = (names) => names.join('|');
const RAW_RULES = [
  [new RegExp(String.raw`(?:\?\.|(?<!\.)\.)${GAP}(${alt(INVERTED)})(?![\w$])`, 'g'), 'an inverting or conditional member'],
  [new RegExp(String.raw`(?:([\w$]+)|[)\]])${GAP}(?:\?\.${GAP})?\[${GAP}(${Q})(${alt(INVERTED)})\2${GAP}\]`, 'g'), 'an inverting or conditional member, by bracket'],
  [new RegExp(String.raw`(?<![\w$.])(${alt(PREFIXED)})${GAP}(?:\(|\x60|\.${GAP}each(?![\w$]))`, 'g'), 'a skipping or focusing function'],
  [new RegExp(String.raw`[{,]${GAP}(?:(${Q}?)(fails|failing)\1(?![\w$])|\[${GAP}(${Q})(fails|failing)\3${GAP}\])${GAP}(?::(?!${GAP}false(?![\w$]))|(?=[,}]|=(?![=>])))`, 'g'), 'an inverting key'],
];
const NOT_A_MEMBER_BEFORE = new Set(['return', 'typeof', 'case', 'in', 'of', 'new', 'delete', 'void', 'throw', 'instanceof', 'yield', 'await', 'else', 'do']);

function rawSwitches(src) {
  const text = decodeEscapes(src), hits = [];
  const lineAt = (k) => text.slice(0, k).split('\n').length;
  for (const [re, form] of RAW_RULES) {
    for (const m of text.matchAll(re)) {
      if (form.endsWith('by bracket') && m[1] && NOT_A_MEMBER_BEFORE.has(m[1])) continue;   // an array literal
      if (form.startsWith('a skipping') && /\bfunction\s*$/.test(text.slice(0, m.index))) continue;  // its declaration
      const name = m.slice(1).filter(Boolean).find((g) => /^[a-z]/i.test(g) && !NOT_A_MEMBER_BEFORE.has(g) && (INVERTED.includes(g) || PREFIXED.includes(g)));
      hits.push({ line: lineAt(m.index + (name ? m[0].lastIndexOf(name) : 0)), form });
    }
  }
  return hits;
}

// ------------------------------------------------------------------------------------------------ layer B: tokens

const PUNCT = ['>>>=', '...', '===', '!==', '**=', '<<=', '>>=', '>>>', '&&=', '||=', '??=', '=>', '==', '!=', '<=', '>=', '&&',
  '||', '??', '?.', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '++', '--', '<<', '>>', '**'];
/** Keywords after which an expression starts (so `/` opens a regular expression and `{` an object). */
const EXPR_AFTER = new Set(['return', 'typeof', 'case', 'do', 'else', 'in', 'of', 'new', 'delete', 'void', 'throw', 'instanceof', 'yield', 'await']);
const OBJECT_AFTER = new Set([...EXPR_AFTER].filter((k) => k !== 'do' && k !== 'else'));
const CONDITIONS = new Set(['if', 'while', 'for', 'with']);
/** TypeScript without JSX: `<T>x` is a type assertion there. */
const NO_JSX = /\.[cm]?ts$/;

/** One escape at s[i] (s[i] === '\\'): [the character it stands for, the index after it]. */
function escape(s, i) {
  const c = s[i + 1];
  let m;
  if (c === 'u' && (m = /^\{([0-9a-fA-F]+)\}/.exec(s.slice(i + 2, i + 12)))) {
    const code = parseInt(m[1], 16);
    return [code <= 0x10ffff ? String.fromCodePoint(code) : '', i + 2 + m[0].length];
  }
  if (c === 'u' && (m = /^[0-9a-fA-F]{4}/.exec(s.slice(i + 2, i + 6)))) return [String.fromCharCode(parseInt(m[0], 16)), i + 6];
  if (c === 'x' && (m = /^[0-9a-fA-F]{2}/.exec(s.slice(i + 2, i + 4)))) return [String.fromCharCode(parseInt(m[0], 16)), i + 4];
  return [{ n: '\n', t: '\t', r: '\r', b: '\b', f: '\f', v: '\v', 0: '\0' }[c] ?? c ?? '', i + 2];
}

/** The tokens of a script: { t: 'id' | 'str' | 'tpl' | 'num' | 're' | 'jsx' | 'p', v, line }. Comments are dropped; a
 * string's and a template's text is decoded; a template with a substitution is `dyn` and the tokens of its
 * substitutions follow it (`end` is the index after them). A `)` closing a condition carries `cond`, a `}` closing a
 * block `block`, a label's or case's `:` `label`. When something is still open at the end, the array's `open` names
 * it: { line, what }. */
export function tokens(src, file = 'x.js') {
  const out = [];
  let i = 0, line = 1;
  const n = src.length;
  const jsxOn = !NO_JSX.test(file);
  const unreadable = (what, at) => { if (!out.open) out.open = { line: at, what }; i = n; };
  const last = () => out[out.length - 1];
  const memberAt = (k) => k > 0 && out[k - 1].t === 'p' && (out[k - 1].v === '.' || out[k - 1].v === '?.');

  const skipSpace = () => {
    while (i < n && /\s/.test(src[i])) { if (src[i] === '\n') line++; i++; }
  };
  const exprStart = (start) => {
    if (out.length === start) return true;
    const p = last();
    if (p.t === 'id') return EXPR_AFTER.has(p.v) && !memberAt(out.length - 1);
    if (p.t !== 'p') return false;
    if (p.v === ')') return !!p.cond;
    if (p.v === '}') return !!p.block;
    return !(p.v === ']' || p.v === '++' || p.v === '--');
  };
  const isBlock = (start, root) => {
    if (out.length === start) return root;
    const p = last();
    if (p.t === 'id') return memberAt(out.length - 1) || !OBJECT_AFTER.has(p.v);
    if (p.t !== 'p') return false;
    return [')', '=>', ';', '{', '}'].includes(p.v) || !!p.label;
  };

  function string(q) {
    const tok = { t: 'str', v: '', line };
    i++;
    while (i < n) {
      const c = src[i];
      if (c === q) { i++; out.push(tok); return; }
      if (c === '\n') break;
      if (c === '\\') {
        if (src[i + 1] === '\n') { line++; i += 2; continue; }
        if (src[i + 1] === '\r' && src[i + 2] === '\n') { line++; i += 3; continue; }
        const [ch, j] = escape(src, i); tok.v += ch; i = j; continue;
      }
      tok.v += c; i++;
    }
    out.push(tok);
    unreadable('a string', tok.line);
  }

  function template() {
    const tok = { t: 'tpl', v: '', line, dyn: false };
    out.push(tok);
    i++;
    while (i < n) {
      const c = src[i];
      if (c === '`') { i++; tok.end = out.length; return; }
      if (c === '\\') { const [ch, j] = escape(src, i); tok.v += ch; if (src[i + 1] === '\n') line++; i = j; continue; }
      if (c === '$' && src[i + 1] === '{') { tok.dyn = true; i += 2; js(true); continue; }
      if (c === '\n') line++;
      tok.v += c; i++;
    }
    tok.end = out.length;
    unreadable('a template literal', tok.line);
  }

  function regex() {
    const at = line;
    let j = i + 1, cls = false;
    for (;;) {
      if (j >= n || src[j] === '\n') { unreadable('a regular expression', at); return; }
      if (src[j] === '\\') { if (src[j + 1] === '\n') { unreadable('a regular expression', at); return; } j += 2; continue; }
      if (src[j] === '[') cls = true; else if (src[j] === ']') cls = false; else if (src[j] === '/' && !cls) break;
      j++;
    }
    i = j + 1;
    while (i < n && /[a-z]/i.test(src[i])) i++;
    out.push({ t: 're', v: '', line: at });
  }

  /** A JSX element at src[i] === '<'; false (nothing read) when it is not one. */
  function jsxElement() {
    const save = { i, line, len: out.length }, at = line;
    const back = () => { i = save.i; line = save.line; out.length = save.len; return false; };
    i++;
    skipSpace();
    if (src[i] === '>') { i++; jsxChildren(at); out.push({ t: 'jsx', v: '', line: at }); return true; }
    const name = /^[A-Za-z_$][\w$.:-]*/.exec(src.slice(i, i + 200));
    if (!name) return back();
    i += name[0].length;
    skipSpace();
    if (src[i] === ',' || src[i] === '=' || /^extends\b/.test(src.slice(i, i + 8))) return back();   // `<T,>(…) =>`
    for (;;) {
      skipSpace();
      if (i >= n) { unreadable('a JSX element', at); return true; }
      if (src.startsWith('/>', i)) { i += 2; break; }
      if (src[i] === '>') { i++; jsxChildren(at); break; }
      if (src[i] === '{') { i++; js(true); continue; }
      const attr = /^[A-Za-z_$][\w$:.-]*/.exec(src.slice(i, i + 200));
      if (!attr) return back();
      i += attr[0].length;
      skipSpace();
      if (src[i] !== '=') continue;
      i++;
      skipSpace();
      if (src[i] === '"' || src[i] === "'") {
        const q = src[i], e = src.indexOf(q, i + 1);
        if (e < 0) { unreadable('a JSX attribute', at); return true; }
        line += (src.slice(i, e).match(/\n/g) ?? []).length; i = e + 1;
      } else if (src[i] === '{') { i++; js(true); }
      else if (src[i] === '<') { if (!jsxElement()) return back(); }
      else return back();
    }
    out.push({ t: 'jsx', v: '', line: at });
    return true;
  }

  function jsxChildren(at) {
    while (i < n) {
      const c = src[i];
      if (c === '{') { i++; js(true); continue; }
      if (c === '<' && src[i + 1] === '/') {
        const e = src.indexOf('>', i);
        if (e < 0) break;
        i = e + 1; return;
      }
      if (c === '<') { if (!jsxElement()) i++; continue; }
      if (c === '\n') line++;
      i++;
    }
    unreadable('a JSX element', at);
  }

  /** Script tokens up to the end, or (inner) up to the `}` that closes a substitution or a JSX expression. */
  function js(inner) {
    const start = out.length;
    const at = line;
    const stack = [{ ch: '{', block: !inner, ternary: 0 }];
    while (i < n) {
      const c = src[i];
      if (c === '\n') { line++; i++; continue; }
      if (/\s/.test(c)) { i++; continue; }
      if (c === '/' && src[i + 1] === '/') { while (i < n && src[i] !== '\n') i++; continue; }
      if (c === '/' && src[i + 1] === '*') {
        const end = src.indexOf('*/', i + 2);
        if (end < 0) { unreadable('a comment', line); return; }
        line += (src.slice(i, end).match(/\n/g) ?? []).length; i = end + 2; continue;
      }
      if (c === '"' || c === "'") { string(c); continue; }
      if (c === '`') { template(); continue; }
      if (c === '/' && exprStart(start)) { regex(); continue; }
      if (c === '<' && jsxOn && exprStart(start) && /[A-Za-z_$>]/.test(src[i + 1] ?? '') && jsxElement()) continue;
      if (/[A-Za-z_$\\#]/.test(c) || c.charCodeAt(0) > 127) {
        let v = '';
        const from = i;
        while (i < n && (/[\w$#]/.test(src[i]) || src[i] === '\\' || src.charCodeAt(i) > 127)) {
          if (src[i] === '\\') { const [ch, j] = escape(src, i); v += ch; i = j; } else v += src[i++];
        }
        if (i === from) i++;
        out.push({ t: 'id', v, line }); continue;
      }
      if (/[0-9]/.test(c) || (c === '.' && /[0-9]/.test(src[i + 1] ?? ''))) {
        let j = i + 1;
        while (j < n && /[\w.]/.test(src[j])) j++;
        out.push({ t: 'num', v: src.slice(i, j), line }); i = j; continue;
      }
      const p = PUNCT.find((q) => src.startsWith(q, i)) ?? c;
      const tok = { t: 'p', v: p, line };
      const top = stack.at(-1);
      if (p === '}' && stack.length === 1 && inner) { i++; return; }
      if (p === '{') stack.push({ ch: '{', block: isBlock(start, !inner), ternary: 0 });
      else if (p === '(') stack.push({ ch: '(', cond: last()?.t === 'id' && CONDITIONS.has(last().v) && !memberAt(out.length - 1), ternary: 0 });
      else if (p === '[') stack.push({ ch: '[', ternary: 0 });
      else if (p === '}' || p === ')' || p === ']') {
        if (stack.length > 1 && top.ch === { '}': '{', ')': '(', ']': '[' }[p]) stack.pop();
        if (p === '}') tok.block = stack.length === 1 && top.ch !== '{' ? true : top.block;
        if (p === ')') tok.cond = !!top.cond;
      } else if (p === '?') top.ternary++;
      else if (p === ':') {
        if (top.ternary) top.ternary--;
        else if (top.ch === '{' && top.block) tok.label = true;
      }
      out.push(tok); i += p.length;
    }
    if (inner) unreadable('a template substitution or JSX expression', at);
  }

  if (src.startsWith('#!')) while (i < n && src[i] !== '\n') i++;
  js(false);
  return out;
}

const OPEN = { '(': ')', '[': ']', '{': '}' };
const CLOSERS = new Set(Object.values(OPEN));
const pv = (tok) => (tok?.t === 'p' ? tok.v : '');
/** The index of the token that closes the group opened at k (or the last token). */
function close(toks, k) {
  const want = [];
  for (let j = k; j < toks.length; j++) {
    const v = pv(toks[j]);
    if (OPEN[v]) want.push(OPEN[v]);
    else if (v === want.at(-1)) { want.pop(); if (!want.length) return j; }
  }
  return toks.length - 1;
}
/** The index of the token that opens the group closed at k (or 0). */
function opener(toks, k) {
  let l = 0;
  for (let j = k; j >= 0; j--) {
    const v = pv(toks[j]);
    if (CLOSERS.has(v)) l++;
    else if (OPEN[v] && !--l) return j;
  }
  return 0;
}
const isP = (tok, v) => tok?.t === 'p' && tok.v === v;
const isId = (tok, v) => tok?.t === 'id' && (v === undefined || tok.v === v);
const isDot = (tok) => isP(tok, '.') || isP(tok, '?.');
const plainKey = (tok) => (tok?.t === 'str' || (tok?.t === 'tpl' && !tok.dyn) ? tok.v : null);
/** Whether the token at k ends a statement before `next` on a later line (no operator joins them). */
const lineBreak = (toks, k, next) => next && toks[k] && next.line > toks[k].line
  && (['id', 'num', 'str', 'tpl', 're', 'jsx'].includes(toks[k].t) || [')', ']', '}', '++', '--'].includes(pv(toks[k])))
  && ['id', 'num', 'str', 'tpl', 're', 'jsx'].includes(next.t);

/** The keys of an object or pattern written from toks[open] (a `{`) to its close, at its own level or at every level,
 * a computed literal key (`['skip']`) and the keys of a spread object literal included:
 * [{ key, k (the key's token index), value: [tokens] | null for a shorthand, rest: true for `...name` }]. */
function objectKeys(toks, open, deep = false) {
  const end = close(toks, open), keys = [];
  let level = 0;
  for (let j = open + 1; j < end; j++) {
    const v = pv(toks[j]);
    const before = toks[j - 1];
    const atKey = level === 0 || deep;
    if (atKey && (isP(before, '{') || isP(before, ',')) && v === '...') {
      if (isP(toks[j + 1], '{')) { keys.push(...objectKeys(toks, j + 1, deep)); j = close(toks, j + 1); continue; }
      if (isId(toks[j + 1])) keys.push({ key: toks[j + 1].v, k: j + 1, value: null, rest: true });
      continue;
    }
    let key = null, after = j + 1;
    if (atKey && (isP(before, '{') || isP(before, ','))) {
      if (toks[j].t === 'id') key = toks[j].v;
      else if (plainKey(toks[j]) !== null) key = plainKey(toks[j]);
      else if (v === '[') { const e = close(toks, j); if (e === j + 2 && plainKey(toks[j + 1]) !== null) { key = plainKey(toks[j + 1]); after = e + 1; } }
    }
    if (key !== null) {
      if (isP(toks[after], ':')) {
        let e = after + 1, l = 0;
        for (; e < end; e++) {
          const w = pv(toks[e]);
          if (OPEN[w]) l++; else if (CLOSERS.has(w)) { if (!l) break; l--; } else if (w === ',' && !l) break;
        }
        keys.push({ key, k: j, value: toks.slice(after + 1, e) });
        if (!deep) { j = e - 1; continue; }
        j = after; continue;
      }
      if (isP(toks[after], ',') || isP(toks[after], '}') || isP(toks[after], '=')) keys.push({ key, k: j, value: null });
    }
    if (OPEN[v]) level++;
    else if (CLOSERS.has(v)) level--;
  }
  return keys;
}

/** Whether a Playwright annotation value (the tokens from k, a `{` or `[`) has a type among the names. */
function annotationType(toks, k) {
  if (!isP(toks[k], '{') && !isP(toks[k], '[')) return null;
  const end = close(toks, k);
  for (let j = k; j < end; j++) {
    if (toks[j].t === 'id' && toks[j].v === 'type' && isP(toks[j + 1], ':') && ANNOTATIONS.includes(plainKey(toks[j + 2]))) return toks[j + 2];
  }
  return null;
}

/** Type arguments `<…>` at k: the index after them, or k when there are none. */
function typeArgs(toks, k) {
  if (!isP(toks[k], '<')) return k;
  let l = 0;
  for (let j = k; j < toks.length && j < k + 200; j++) {
    const v = pv(toks[j]);
    if (v === '<') l++; else if (v === '>') l--; else if (v === '>>') l -= 2; else if (v === '>>>') l -= 3;
    else if (v === ';') return k;
    if (l <= 0) return l === 0 ? j + 1 : k;
  }
  return k;
}

/** A receiver's scope: the names that are test receivers, the namespaces and globals they are members of, Reflect's names. */
function scope(toks) {
  const recv = new Set(RECEIVERS), ns = new Set(GLOBALS), reflect = new Set(['Reflect']);
  // imports: `import { it as x }`, `import * as v from '…'`, `import t from 'node:test'`
  for (let k = 0; k < toks.length; k++) {
    if (!isId(toks[k], 'import')) continue;
    if (isP(toks[k + 1], '*') && isId(toks[k + 2], 'as') && isId(toks[k + 3])) ns.add(toks[k + 3].v);
    let j = k + 1;
    if (isId(toks[j]) && !['type', 'from'].includes(toks[j].v) && !isP(toks[j + 1], '(')) {
      let e = j; while (e < toks.length && !isId(toks[e], 'from') && !isP(toks[e], ';')) e++;
      if (/^(node:test|ava|tape)$/.test(plainKey(toks[e + 1]) ?? '')) recv.add(toks[j].v);
    }
    for (; j < toks.length && !isId(toks[j], 'from') && !isP(toks[j], ';'); j++) {
      if (isP(toks[j], '{')) {
        const end = close(toks, j);
        for (let a = j + 1; a < end; a++) if (isId(toks[a], 'as') && isId(toks[a - 1]) && RECEIVERS.includes(toks[a - 1].v) && isId(toks[a + 1])) recv.add(toks[a + 1].v);
        j = end;
      }
    }
  }
  for (let changed = true; changed;) {
    changed = false;
    const add = (set, name) => { if (!set.has(name)) { set.add(name); changed = true; } };
    for (let e = 1; e < toks.length; e++) {
      if (!isP(toks[e], '=')) continue;
      const value = valueAt(toks, e + 1);
      const target = toks[e - 1];
      if (isP(target, '}') || isP(target, ']')) {
        const open = opener(toks, e - 1);
        if (isP(target, '}')) {
          for (const { key, value: v, rest } of objectKeys(toks, open)) {
            const bound = v === null ? key : (v.length === 1 && isId(v[0]) ? v[0].v : null);
            if (!bound) continue;
            if (RECEIVERS.includes(key) && !rest) add(recv, bound);
            if (rest && bareReceivers(toks, value, recv, ns).length) add(recv, bound);
          }
        } else if (isP(toks[value.from], '[')) {
          const names = commaParts(toks, open).map((p) => (p.length === 1 && isId(p[0]) ? p[0].v : null));
          const vals = commaParts(toks, value.from);
          names.forEach((name, x) => { if (name && vals[x]?.length === 1 && isId(vals[x][0]) && recv.has(vals[x][0].v)) add(recv, name); });
        }
        continue;
      }
      if (!isId(target) || isDot(toks[e - 2])) continue;          // `exports.it = it` names no new receiver
      if (value.to === value.from + 1 && isId(toks[value.from]) && reflect.has(toks[value.from].v)) add(reflect, target.v);
      // `context` is Playwright's browser context in most suites: a name given to it is not followed
      if (bareReceivers(toks, value, recv, ns).some((j) => toks[j].v !== 'context') || extendsReceiver(toks, value, recv, ns)) add(recv, target.v);
    }
  }
  return { recv, ns, reflect };
}

/** The value of an assignment from k: { from, to } up to a `;` or `,` at its level, a closing bracket or a line break. */
function valueAt(toks, k) {
  let j = k;
  for (; j < toks.length; j++) {
    const v = pv(toks[j]);
    if (OPEN[v]) { j = close(toks, j); if (lineBreak(toks, j, toks[j + 1])) { j++; break; } continue; }
    if (CLOSERS.has(v) || v === ';' || v === ',') break;
    if (lineBreak(toks, j, toks[j + 1])) { j++; break; }
    if (toks[j].t === 'tpl' && toks[j].end > j + 1) j = toks[j].end - 1;
  }
  return { from: k, to: j };
}

/** The elements of a bracket group at open, split at its own commas: [[tokens]]. */
function commaParts(toks, open) {
  const end = close(toks, open), parts = [[]];
  for (let j = open + 1; j < end; j++) {
    if (isP(toks[j], ',')) { parts.push([]); continue; }
    parts.at(-1).push(toks[j]);
    if (OPEN[pv(toks[j])]) { const e = close(toks, j); parts.at(-1).push(...toks.slice(j + 1, e + 1)); j = e; }
  }
  return parts;
}

/** Whether toks[k] is a test receiver: a receiver's name not reached as a member, or a member of a namespace, a global
 * or `require(…)`; and not an object key. */
function receiverAt(toks, k, recv, ns) {
  const tok = toks[k];
  if (!isId(tok) || !recv.has(tok.v)) return false;
  if (isP(toks[k + 1], ':') && (isP(toks[k - 1], '{') || isP(toks[k - 1], ','))) return false;
  if (!isDot(toks[k - 1])) return !isId(toks[k - 1], 'function') && !isId(toks[k - 1], 'typeof');
  const obj = toks[k - 2];
  if (isId(obj) && ns.has(obj.v) && !isDot(toks[k - 3])) return true;
  return isP(obj, ')') && isId(toks[opener(toks, k - 2) - 1], 'require');
}

/** The receivers in a value that stand for the value itself: not inside a call, an array or an object, and not used
 * through a member or a call (`(it)`, `c && it`, `c ? it : x`). */
function bareReceivers(toks, { from, to }, recv, ns) {
  const found = [];
  for (let j = from; j < to; j++) {
    const v = pv(toks[j]);
    if (v === '(' && !(j > from && (isId(toks[j - 1]) || isP(toks[j - 1], ')') || isP(toks[j - 1], ']')))) continue;   // grouping
    if (OPEN[v]) { j = close(toks, j); continue; }
    if (!receiverAt(toks, j, recv, ns)) continue;
    let e = j + 1;
    while (isP(toks[e], ')')) e++;
    if (isDot(toks[e]) || isP(toks[e], '[') || isP(toks[e], '(') || toks[e]?.t === 'tpl') {
      // a chain of members only (`test.describe`) is still a receiver; a call makes something else
      let c = j + 1, plain = true;
      while (c < to) {
        if (isDot(toks[c]) && isId(toks[c + 1])) { if (SWITCHES.includes(toks[c + 1].v)) { plain = false; break; } c += 2; continue; }
        if (isP(toks[c], ')')) { c++; continue; }
        plain = false; break;
      }
      if (plain && c >= to) found.push(j);
      continue;
    }
    found.push(j);
  }
  return found;
}

/** Whether a value is a receiver chain ending in `.extend(…)` (a Playwright fixture: still a test receiver). */
function extendsReceiver(toks, { from, to }, recv, ns) {
  let j = from;
  if (isId(toks[j], 'await')) j++;
  if (!receiverAt(toks, j, recv, ns)) return false;
  const chain = walkChain(toks, j);
  const last = chain.elements.at(-1), before = chain.elements.at(-2);
  return chain.end >= to && last?.kind === 'call' && before?.kind === 'member' && before.name === 'extend';
}

/** The chain from a receiver at k: its members, brackets, calls and tagged templates, through parentheses around the
 * receiver. { elements: [{ kind: 'member', name, tok, computed } | { kind: 'call', open, end } | { kind: 'tag' }], end }. */
function walkChain(toks, k) {
  let pre = 0;
  for (let b = k - 1; isP(toks[b], '(') && !(isId(toks[b - 1]) || isP(toks[b - 1], ')') || isP(toks[b - 1], ']')); b--) pre++;
  let j = k + 1;
  while (pre > 0 && isP(toks[j], ')')) { j++; pre--; }
  const elements = [];
  while (j < toks.length) {
    if (isDot(toks[j]) && toks[j + 1]?.t === 'id') {
      elements.push({ kind: 'member', name: toks[j + 1].v, tok: toks[j + 1] });
      j = typeArgs(toks, j + 2);
    } else if (isP(toks[j], '?.') && (isP(toks[j + 1], '[') || isP(toks[j + 1], '('))) {
      j += 1;
    } else if (isP(toks[j], '[')) {
      const end = close(toks, j), key = end === j + 2 ? (toks[j + 1].t === 'num' ? toks[j + 1].v : plainKey(toks[j + 1])) : null;
      elements.push({ kind: 'member', name: key, tok: key === null ? toks[j] : toks[j + 1], computed: key === null });
      j = end + 1;
    } else if (isP(toks[j], '(')) {
      const end = close(toks, j);
      elements.push({ kind: 'call', open: j, end });
      j = end + 1;
    } else if (toks[j]?.t === 'tpl') {
      elements.push({ kind: 'tag' });
      j = toks[j].end ?? j + 1;
    } else break;
  }
  return { elements, end: j };
}

/** Whether the chain starting at s (with its parentheses) is the value of an assignment: `x = it.skip`. */
function stored(toks, s) {
  for (let j = s - 1; j >= 0; j--) {
    if (lineBreak(toks, j, toks[j + 1])) return false;
    const v = pv(toks[j]);
    if (CLOSERS.has(v)) { j = opener(toks, j); continue; }
    if (OPEN[v] || v === ';' || v === ',' || v === '=>' || isId(toks[j], 'return')) return false;
    if (v === '=') return true;
  }
  return false;
}

/** The parameters of a function written at k: [{ name } | { pattern: open index }], or null when none is written there. */
function functionParams(toks, k) {
  let j = k;
  if (isId(toks[j], 'async')) j++;
  if (isId(toks[j], 'function')) { j++; if (isId(toks[j])) j++; }
  if (isId(toks[j]) && isP(toks[j + 1], '=>')) return [{ name: toks[j].v }];
  if (!isP(toks[j], '(')) return null;
  const end = close(toks, j);
  if (!(isP(toks[end + 1], '=>') || isP(toks[end + 1], '{') || isP(toks[end + 1], ':'))) return null;
  const params = [];
  let at = j + 1;
  for (let a = j + 1; a <= end; a++) {
    if (OPEN[pv(toks[a])] && a !== j) { a = close(toks, a); continue; }
    if (isP(toks[a], ',') || a === end) {
      if (isId(toks[at])) params.push({ name: toks[at].v });
      else if (isP(toks[at], '{')) params.push({ pattern: at });
      else params.push({});
      at = a + 1;
    }
  }
  return params;
}

function scriptSwitches(src, file) {
  const toks = tokens(src, file), hits = [];
  const hit = (tok, form) => hits.push({ line: tok.line, form });
  if (toks.open) hits.push({ line: toks.open.line, form: `the check could not read this file from here: ${toks.open.what} is still open at the end` });
  const { recv, ns, reflect } = scope(toks);
  const contexts = new Map(Object.entries(CONTEXTS));
  for (let k = 0; k < toks.length; k++) {
    if (!receiverAt(toks, k, recv, ns)) continue;
    let s = k;
    while (isP(toks[s - 1], '(') && !(isId(toks[s - 2]) || isP(toks[s - 2], ')') || isP(toks[s - 2], ']'))) s--;
    if (isDot(toks[k - 1])) s = isP(toks[k - 2], ')') ? opener(toks, k - 2) - 1 : k - 2;
    const { elements, end } = walkChain(toks, k);
    const rows = elements.some((e) => e.kind === 'member' && (e.name === 'each' || e.name === 'for'));
    let extend = false;
    elements.forEach((el, x) => {
      if (el.kind === 'member') {
        if (el.name === 'extend') extend = true;
        const used = x < elements.length - 1;
        if (!el.computed && !NAMES.includes(el.name)) return;
        if (used) hit(el.tok, el.computed ? 'a computed member of a test receiver (its name cannot be read)' : 'a switch on a test receiver');
        else if (!el.computed && !isP(toks[end], '=') && stored(toks, s)) hit(el.tok, 'a switch on a test receiver, stored under another name');
        return;
      }
      if (el.kind !== 'call') return;
      // the call's arguments: an options object written there, and a test callback's parameters
      for (let a = el.open + 1; a < el.end; a++) {
        const first = isP(toks[a - 1], '(') || isP(toks[a - 1], ',');
        if (first && isP(toks[a], '{') && !extend) {
          for (const { key, k: at, value } of objectKeys(toks, a)) {
            if (OPTIONS.includes(key) && !(value && value.length === 1 && isId(value[0], 'false'))) hit(toks[at], 'an option of a test call');
          }
          a = close(toks, a); continue;
        }
        if (first && !rows && !extend) {
          const params = functionParams(toks, a);
          if (params) {
            if (params[0]?.name) contexts.set(params[0].name, CTX_CALLS);
            if (params[1]?.name) contexts.set(params[1].name, INFO_CALLS);
            if (params[0]?.pattern !== undefined && objectKeys(toks, params[0].pattern).some(({ key }) => key === 'skip')) hit(toks[params[0].pattern], "skip taken from the test's context");
          }
        }
        if (OPEN[pv(toks[a])]) a = close(toks, a);
      }
    });
    // destructuring from a receiver: `{ fails } = it`, `{ skip: s } = test.describe`
    if (isP(toks[s - 1], '=') && isP(toks[s - 2], '}') && elements.every((e) => e.kind === 'member')) {
      const open = opener(toks, s - 2);
      if (objectKeys(toks, open, true).some(({ key }) => SWITCHES.includes(key))) hit(toks[k], 'a switch name destructured from a test receiver');
    }
  }
  for (let k = 0; k < toks.length; k++) {
    const tok = toks[k];
    if (tok.t === 'id' && !isDot(toks[k - 1]) && contexts.has(tok.v) && isDot(toks[k + 1]) && contexts.get(tok.v).includes(toks[k + 2]?.v)
        && (isP(toks[k + 3], '(') || toks[k + 3]?.t === 'tpl')) {
      hit(toks[k + 2], "a switch called on the test's context");
    }
    if (tok.t === 'id' && reflect.has(tok.v) && !isDot(toks[k - 1])) {
      let j = k + 1;
      if (isDot(toks[j]) && isId(toks[j + 1], 'get')) j += 2;
      else if (isP(toks[j], '[') && plainKey(toks[j + 1]) === 'get' && isP(toks[j + 2], ']')) j += 3;
      else continue;
      if (isP(toks[j], '(') && receiverAt(toks, j + 1, recv, ns)) hit(tok, 'Reflect.get on a test receiver');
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

/** The index after a C# string or character literal starting at i, or -1 when none starts there. */
function csLiteral(src, i) {
  const n = src.length;
  const raw = /^(\$*)("{3,})/.exec(src.slice(i, i + 20));
  if (raw) { const e = src.indexOf(raw[2], i + raw[0].length); return e < 0 ? n : e + raw[2].length; }
  const verbatim = /^(?:@\$|\$@|@)"/.exec(src.slice(i, i + 3));
  const regular = /^\$?"/.exec(src.slice(i, i + 2));
  if (verbatim || regular) {
    const m = verbatim ?? regular, interpolated = m[0].includes('$');
    let j = i + m[0].length;
    while (j < n) {
      const c = src[j];
      if (verbatim && c === '"' && src[j + 1] === '"') { j += 2; continue; }
      if (c === '"') return j + 1;
      if (!verbatim && c === '\\') { j += 2; continue; }
      if (!verbatim && c === '\n') return j;
      if (interpolated && c === '{') {
        if (src[j + 1] === '{') { j += 2; continue; }
        j = csExpression(src, j + 1); continue;
      }
      j++;
    }
    return n;
  }
  if (src[i] === "'") {
    let j = i + 1;
    while (j < n && src[j] !== "'" && src[j] !== '\n') j += src[j] === '\\' ? 2 : 1;
    return src[j] === "'" ? j + 1 : j;
  }
  return -1;
}

/** The index after the `}` that closes an interpolation whose expression starts at j. */
function csExpression(src, j) {
  let depth = 1;
  while (j < src.length) {
    const e = csLiteral(src, j);
    if (e >= 0) { j = e; continue; }
    if (src[j] === '{') depth++;
    else if (src[j] === '}' && !--depth) return j + 1;
    j++;
  }
  return j;
}

/** C# source with comments and the contents of strings and characters blanked (lines kept). */
export function blankCsharp(src) {
  let out = '', i = 0;
  const n = src.length;
  const keep = (s) => s.replace(/[^\n]/g, ' ');
  while (i < n) {
    const c = src[i];
    if (c === '/' && src[i + 1] === '/') { const e = src.indexOf('\n', i); const stop = e < 0 ? n : e; out += keep(src.slice(i, stop)); i = stop; continue; }
    if (c === '/' && src[i + 1] === '*') { const e = src.indexOf('*/', i + 2); const stop = e < 0 ? n : e + 2; out += keep(src.slice(i, stop)); i = stop; continue; }
    if (c === '"' || c === "'" || ((c === '$' || c === '@') && /^[$@]*"/.test(src.slice(i, i + 4)))) {
      const e = csLiteral(src, i);
      if (e > i) { out += '"' + keep(src.slice(i + 1, e)); i = e; continue; }
    }
    out += c; i++;
  }
  return out;
}

const TEST_ATTRIBUTE = /^(?:Fact|Theory|Test\w*)$/;
const OFF_ATTRIBUTE = /^(?:Ignore|Explicit)$/;
const ATTRIBUTE = /^\s*((?:global::)?[A-Za-z_@][\w.]*(?:::[\w.]+)?)\s*(<[^()]*>)?\s*(?:\(([\s\S]*)\))?\s*$/;

function csharpSwitches(src) {
  const text = blankCsharp(src), hits = [];
  for (let i = 0; i < text.length; i++) {
    if (text[i] !== '[') continue;
    const before = /\S?\s*$/.exec(text.slice(Math.max(0, i - 200), i))[0].trim();
    if (/[\w)>]/.test(before)) continue;                    // an indexer or an array type: `opts[IgnoreCase]`, `int[]`
    // the attribute section that starts here: a list of `Name`, `Name<T>` or `Name(…)`, separated by commas
    let j = i + 1, l = 0;
    for (; j < text.length; j++) {
      if (text[j] === '(') l++; else if (text[j] === ')') l--; else if (text[j] === ']' && !l) break; else if (text[j] === '[' && !l) break;
    }
    if (text[j] !== ']') continue;
    const body = text.slice(i + 1, j).replace(/^\s*\w+\s*:(?!:)/, '');   // a target such as `method:`
    const parts = [];
    let depth = 0, from = 0;
    for (let k = 0; k <= body.length; k++) {
      if (body[k] === '(' || body[k] === '<') depth++; else if (body[k] === ')' || body[k] === '>') depth--;
      else if ((body[k] === ',' && !depth) || k === body.length) { parts.push(body.slice(from, k)); from = k + 1; }
    }
    const attrs = parts.map((p) => ATTRIBUTE.exec(p));
    if (!attrs.length || attrs.some((m) => !m)) continue;      // not an attribute section: an array, a collection
    const line = text.slice(0, i).split('\n').length;
    for (const [, full, , args] of attrs) {
      const name = full.split(/::|\./).at(-1).replace(/Attribute$/, '');
      if (OFF_ATTRIBUTE.test(name)) hits.push({ line, form: 'an attribute that switches the test off' });
      else if (TEST_ATTRIBUTE.test(name) && args !== undefined) {
        if (/\b(?:Skip|SkipWhen|SkipUnless|Ignore|IgnoreReason)\s*=(?!=)/.test(args)) hits.push({ line, form: 'a test attribute that skips or ignores it' });
        else if (/\bExplicit\s*=(?!=)\s*(?!false\b)/.test(args)) hits.push({ line, form: 'a test attribute that makes it explicit' });
      }
    }
  }
  return hits;
}

/** The places in one file's text where a test is switched off: [{ line, form, text }], one per line. */
export function switchedOff(source, file) {
  const lines = source.split('\n');
  const hits = file.endsWith('.cs') ? csharpSwitches(source) : [...rawSwitches(source), ...scriptSwitches(source, file)];
  const seen = new Set();
  return hits.sort((a, b) => a.line - b.line).filter((h) => !seen.has(h.line) && seen.add(h.line))
    .map((h) => ({ ...h, text: (lines[h.line - 1] ?? '').trim() }));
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
    console.error('test-switch-check: FAILED: a test is never switched off (skipped, focused, to-do, conditional or inverted)');
    for (const f of found) console.error(`  ${f.file}:${f.line}: ${f.form}: ${f.text}`);
    return 1;
  }
  console.log(`test-switch-check: ${files} test file(s), none switched off`);
  return 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2)));
