#!/usr/bin/env node
// Refuses a test switched off in the source: a skipped, focused, to-do, conditional or inverted test passes every job
// while checking nothing (an inverted test passes because its check fails). Node's standard library only.
//
//   node ci/test-switch-check.mjs [path...]        (default: the repository root, `.`)
//
// What it is: a tripwire, one of three guards. ci/junit-check.mjs fails a job on a skipped test, an empty or missing
// report, or an inverted Playwright test; the reviewer reads every code pull request for a test removed, skipped,
// weakened or excluded by configuration. An inverted unit test (Vitest's `it.fails`, Jest's and Bun's `test.failing`,
// an option `fails: true`) leaves no mark in any report, so for that family this check is the only mechanical guard.
// It sees the plain forms wherever the file sits; forms that need deliberate obfuscation are the reviewer's.
//
// Which files. Layer A reads every JavaScript and TypeScript source file (.js .mjs .cjs .jsx .ts .mts .cts .tsx, not a
// declaration file .d.ts). Layer B reads the test files: `*.test.*`, `*.spec.*`, `*_test.*`, `test-*.*`, `*.cy.*`,
// `*.setup.*`, `setupTests.*`, and scripts under a folder test, tests, __tests__, e2e, spec or cypress. C# is read in a
// test project only: a .cs file with a `using Xunit;`, `using NUnit.Framework;` or
// `using Microsoft.VisualStudio.TestTools.UnitTesting;` line, or under a .csproj that references xunit, NUnit or MSTest.
// Left out: node_modules and .git at any depth; dist, build, out, coverage, bin, obj, .agentic, test-results and
// playwright-report at the repository's root and at the root of a package (a folder with a package.json or a .csproj),
// not deeper in the source. When it finds no test file at all it fails: a repository under this pipeline has one.
//
// Layer A, the inverted family, on the raw text (after decoding `\uXXXX`, `\u{…}` and `\xXX` escapes and joining line
// continuations; comments and strings are NOT removed, so a mis-read literal cannot hide it). It refuses fails,
// failing, fixme, skipIf, runIf and todoIf
//   - as a member that is used: followed (after spaces, comments, a TypeScript `!` or `?.`) by a call `(`, or, directly
//     or across a line break, by `.` or `[`; also as a bracket with a string or template key (`it['fails']`) used so;
//   - taken as a value from a test receiver's name: after `=`, `(`, `,`, `?`, `:`, `[`, `&&`, `||`, `=>`, return,
//     default, yield or await (an alias exported from a helper, an argument, a branch of a conditional).
//   In a test file also a call of xit, xdescribe, xtest, xcontext, xspecify, fit or fdescribe with a title (a string or
//   template first), tagged, or with `.each`; `fit(xs, ys)` on a function of your own passes.
//   So `let fails = 0`, `{ passes: 3, fails: 1 }`, `summary.failing`, `${fails} failed`, a CSS class `.failing` or a
//   title "fails when the limit is exceeded" pass; a comment or a fixture string that contains a used form (the member
//   and a call) is refused. Write such a fixture from two pieces: `'it.fa' + 'ils('`.
//
// Layer B, the rest (skip, only, todo, fail, if), in test files, on tokens: comments are dropped and strings, templates
// and regular expressions are data, so `"test.skip('x')"`, `['skip', 'only']` or `{ params: { skip: 0 } }` pass. A test
// receiver is it, test, describe, suite, bench, context or specify; also one in parentheses `(it)`, under a cast
// `(it as any)` or a non-null `it!`, a member of globalThis/global/window/self, of a namespace import, of `require(…)`
// or of a namespace held in a variable (`const v = await import('vitest')`, `const g = require('@jest/globals')`; the
// variable itself for node:test, ava and tape), and a name it was given: `import { it as x }`,
// `const { it: x } = require(…)`, `const x = it`, `const x: typeof it = it`, `const x = (it)`, `const x = c && it`, a
// rest or array pattern, `const t = base.extend(…)`, and a name imported from the project's own module (`./`, `../`,
// `@/`, `~/`, `#`) that the file calls with a title and a function, or chains with a switch and a title
// (`authedTest.only('a', …)`). A name given to `context`, Playwright's browser context in most suites, is not followed.
// It refuses:
//   - a member skip, only, todo or fail (by dot, `?.` or a plain string in brackets), or one of layer A's, on a receiver
//     when it is called, tagged or chained (`test.skip(`, ``test.skip`…` ``, `describe.skip.each`), and skip, only,
//     todo, fail or if when it is taken as a value in any other way (`const off = it.skip`, `(c ? it.only : it)(…)`,
//     `() => it.skip`, `run(it.skip)`, `export default it.skip`); assigned it passes (`suite.only = 3`), and so does a
//     read through a name the file binds to something else (a loop variable or parameter `test`, `const test = make()`);
//   - a used bracket whose key is not a plain string (`it[k](…)`): what it names cannot be read;
//   - `Reflect.get(<receiver>, …)`, also as `Reflect['get']` or through a name given to Reflect;
//   - destructuring a switch name from a receiver (`const { skip } = test`, `const { ['skip']: s } = it`);
//   - in the arguments of a receiver's call, an object with a key skip, only, todo, fixme, fails or failing (also quoted
//     or a computed literal) whose value is anything but `false`, or with a computed key that is not a literal
//     (`{ [mode]: true }`). An argument that is a function, and a function's body, is the test's code and is not
//     read, nor are the rows of `.each`/`.for`, the fixtures of `.extend(…)`, or an object that is a property's value;
//     a sub-test's options (`t.test('sub', { skip: true }, …)`) are read the same way;
//   - a receiver called with a title and nothing else (`it('adds two numbers')`): a to-do;
//   - the context switching a test off as it runs: testInfo (a test callback's second parameter, a fixture's third)
//     calling skip, fixme or fail; ctx, context, t (a test or hook callback's first parameter, the second of a `.for`
//     callback) calling skip or todo; `skip` destructured from that parameter (`({ skip }) => skip()`); Mocha's
//     `this.skip()` in a `function` given to a test or a hook; Jasmine's `pending()` unless the file declares or
//     imports a `pending` of its own. `t.fail('boom')` (AVA, tape) passes. A callback of `.each` takes its rows, not a
//     context, and is left alone;
//   - a Playwright annotation whose type is skip, only, todo, fixme, fail, fails or failing.
// When a string, template, regular expression, comment or JSX element is still open at the end of the file (or a string
// or regular expression at the end of its line), the file is refused: the check could not read it. Line terminators
// are a line feed, a carriage return (alone or before a line feed), U+2028 and U+2029.
//
// C# (comments, strings, interpolations and preprocessor lines blanked), in a test project: the attributes [Ignore],
// [Explicit], [SkippableFact], [SkippableTheory], [ConditionalFact…] and [ConditionalTheory…] by exact name (also after
// another attribute in the same brackets; not [IgnoreDataMember]); in any attribute a named argument Skip, SkipWhen,
// SkipUnless, Ignore, IgnoreReason or IgnoreMessage, or Explicit other than `false` (`[InlineData(1, Skip = "x")]`,
// `[DataRow(1, IgnoreMessage = "x")]`); the calls Assert.Ignore, Assert.Inconclusive, Assert.Skip, Assert.SkipWhen,
// Assert.SkipUnless, Skip.If and Skip.IfNot. An attribute section starts a declaration (after `{`, `}`, `;` or another
// section), so an indexer `opts[Mode.Ignore]`, a collection expression `[NullValueHandling.Ignore]` and an argument
// `Check([Mode.Ignore])` pass, and so does `new Page { Skip = 10 }`.
//
// A false refusal is allowed by an entry in ci/switch-allowed.txt, which the reviewer approves like any change: one
// line per entry, the file's path from the repository root, a tab, and the text of the refused line (trimmed). A
// refusal on that line of that file is printed as allowed; an entry that matches no refusal fails the check, so a stale
// one cannot stay. Use it for what the check cannot tell from a test: a validation library's `v.fails` call, a mock
// runner `const test = makeRunner(); test.skip('x')`, a Lambda-style `context.fail(err)`. Do not rename code to dodge
// a refusal.
//
// What it does not see (the reviewer's, who reads every code pull request for it):
//   - configuration: a runner's exclude, testIgnore, testPathIgnorePatterns, grepInvert, passWithNoTests,
//     allowOnly/forbidOnly, retries, a filter by category or trait; lock these in the runner's configuration
//     (forbid-only on every runner that has it), where the reviewer checks them;
//   - options built elsewhere and passed by name (`const o = { fails: true }; it('a', o, …)`), read from a JSON file,
//     built with Object.fromEntries or by a class;
//   - a name built at run time (`it['fa' + 'ils']` is refused as unreadable, but `const k = 'fa' + 'ils'` read through
//     reflection is not), and reflection other than the forms above (`Object.getOwnPropertyDescriptor(it, k)`,
//     `Reflect.get` under a name given to the function itself);
//   - a receiver or a test's context passed into a function and switched there (`g(it)` with `r.skip(` inside,
//     `off(testInfo)` with a fail call on it inside; a used `r.fails` is layer A's);
//   - in C#, a derived or aliased attribute (`class SkipFact : FactAttribute`, `using F = Xunit.FactAttribute`), `#if`
//     around a test, and NUnit's `[Platform(Exclude = …)]`.
// A test skipped at run time still shows in its report, which ci/junit-check.mjs reads; an inverted one does not.
// Exit 0 when nothing is switched off, 1 when something is (each place is named), a stale or malformed entry is in the
// allow-list, or no test file is found; 2 on a usage error.
import { existsSync, readdirSync, readFileSync, statSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

/** Layer A: members that invert or condition a test, refused on any receiver in the raw text when used. */
export const INVERTED = ['fails', 'failing', 'fixme', 'skipIf', 'runIf', 'todoIf'];
/** Layer A, test files only: functions that skip or focus by their name alone, called with a title. */
export const PREFIXED = ['xit', 'xdescribe', 'xtest', 'xcontext', 'xspecify', 'fit', 'fdescribe'];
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
const HOOKS = ['beforeEach', 'afterEach', 'beforeAll', 'afterAll'];
const GLOBALS = ['globalThis', 'global', 'window', 'self'];
/** Modules whose namespace holds the test receivers; of the second kind the module itself is the test function. */
const RUNNER_MODULES = /^(?:vitest|@jest\/globals|bun:test|node:test|@playwright\/test|mocha|ava|tape)$/;
const CALLABLE_MODULES = /^(?:node:test|ava|tape)$/;
/** The project's own modules: a test function imported from one under another name is followed when used as one. */
const LOCAL_MODULE = /^(?:\.{1,2}\/|[@~]\/|#)/;

const SCRIPT = /\.[cm]?[jt]sx?$/;
const DECLARATION = /\.d\.[cm]?ts$/;
const TEST_NAME = /(?:\.(?:test|spec|cy|setup)|_test)\.[cm]?[jt]sx?$|(?:^|\/)(?:test-[^/]*|setupTests)\.[cm]?[jt]sx?$/;
const TEST_DIRS = new Set(['test', 'tests', '__tests__', 'e2e', 'spec', 'cypress']);
/** Left out at any depth. */
const NOT_SOURCE = new Set(['node_modules', '.git']);
/** Left out at the repository's root and at the root of a package (a folder with a package.json or a .csproj). */
const OUTPUT_DIRS = new Set(['dist', 'build', 'out', 'coverage', 'bin', 'obj', '.agentic', 'test-results', 'playwright-report']);
const CS_TEST_USING = /^\s*(?:global\s+)?using\s+(?:static\s+)?(?:Xunit|NUnit\.Framework|Microsoft\.VisualStudio\.TestTools\.UnitTesting)\s*;/m;
const CS_TEST_PACKAGE = /<(?:PackageReference|Using)\s[^>]*Include\s*=\s*"(?:xunit|nunit|mstest|Microsoft\.VisualStudio\.TestTools)/i;
export const ALLOW_LIST = 'ci/switch-allowed.txt';

/** Whether a script (a relative, `/`-separated path) is one layer A reads: JavaScript or TypeScript, not declarations. */
export const isSourceFile = (f) => SCRIPT.test(f) && !DECLARATION.test(f);
/** Whether a path is a test file, which layer B reads too. A C# file is one when its project is a test project. */
export function isTestFile(f, csharpTestProject = false) {
  if (f.endsWith('.cs')) return csharpTestProject;
  if (!isSourceFile(f)) return false;
  return TEST_NAME.test(f) || f.split('/').slice(0, -1).some((d) => TEST_DIRS.has(d));
}

// ------------------------------------------------------------------------------------------------ layer A: raw text

/** The text with `\uXXXX`, `\u{…}` and `\xXX` escapes decoded (a decoded line break is left as written). */
export function decodeEscapes(src) {
  return src.replace(/\\u\{([0-9a-fA-F]{1,6})\}|\\u([0-9a-fA-F]{4})|\\x([0-9a-fA-F]{2})/g, (m, a, b, c) => {
    const code = parseInt(a ?? b ?? c, 16);
    if (code > 0x10ffff || code === 10 || code === 13 || code === 0x2028 || code === 0x2029) return m;
    return String.fromCodePoint(code);
  });
}

// A block comment, read one way only: it ends at its first closing mark (so a failed match cannot try every split).
const BLOCK = String.raw`\/\*[^*]*\*+(?:[^/*][^*]*\*+)*\/`;
const GAP = String.raw`(?:\s|${BLOCK}|\/\/[^\n\u2028\u2029]*(?![^\n\u2028\u2029]))*`;
/** A gap with a line break or a comment in it. */
const BREAK = String.raw`[^\S\n]*(?:\n|${BLOCK}|\/\/[^\n\u2028\u2029]*(?![^\n\u2028\u2029]))${GAP}`;
/** Used: followed by a call or `?.`, or (directly or across a line break) by a member or a bracket. */
const USED = String.raw`(?=(?:${GAP}!)?(?:${GAP}(?:\?\.|\()|(?:${BREAK})?[.[]))`;
const Q = '[\'"`]';
const alt = (names) => names.join('|');
const RAW_RULES = [
  [new RegExp(String.raw`(?:\?\.|(?<!\.)\.)${GAP}(${alt(INVERTED)})(?![\w$])${USED}`, 'g'), 'an inverting or conditional member'],
  [new RegExp(String.raw`(?:(?<![\w$])([\w$]+)|[)\]])${GAP}(?:!${GAP})?(?:\?\.${GAP})?\[${GAP}(${Q})(${alt(INVERTED)})\2(?:${GAP}as${GAP}[\w$]+)?${GAP}\]${USED}`, 'g'), 'an inverting or conditional member, by bracket'],
  [new RegExp(String.raw`(?:[=(,?:[&|]|=>|(?<![\w$])(?:return|default|yield|await))${GAP}(?<![\w$.])(?:${alt(RECEIVERS)})${GAP}(?:!${GAP})?(?:\??\.${GAP}(${alt(INVERTED)})(?![\w$])|\[${GAP}(${Q})(${alt(INVERTED)})\2${GAP}\])(?!${GAP}${Q})`, 'g'), 'an inverting or conditional member, taken as a value'],
];
const PREFIXED_RULE = new RegExp(String.raw`(?<![\w$.])(${alt(PREFIXED)})${GAP}(?:\(${GAP}${Q}|\x60|\.${GAP}each(?![\w$]))`, 'g');
const NOT_A_MEMBER_BEFORE = new Set(['return', 'typeof', 'case', 'in', 'of', 'new', 'delete', 'void', 'throw', 'instanceof', 'yield', 'await', 'else', 'do']);

/** The raw text: escapes decoded, line continuations removed, and the line of an index in it. */
function rawText(src) {
  const decoded = decodeEscapes(src), removed = [];
  let text = '', from = 0;
  for (const m of decoded.matchAll(/(\\+)\n/g)) {
    if (m[1].length % 2 === 0) continue;
    text += decoded.slice(from, m.index) + m[1].slice(1);
    removed.push(text.length);
    from = m.index + m[0].length;
  }
  text += decoded.slice(from);
  const breaks = [];
  for (let k = text.indexOf('\n'); k >= 0; k = text.indexOf('\n', k + 1)) breaks.push(k);
  const before = (list, k) => { let lo = 0, hi = list.length; while (lo < hi) { const mid = (lo + hi) >> 1; if (list[mid] < k) lo = mid + 1; else hi = mid; } return lo; };
  return { text, lineAt: (k) => 1 + before(breaks, k) + before(removed, k + 1) };
}

function rawSwitches(src, test) {
  const { text, lineAt } = rawText(src), hits = [];
  for (const [re, form] of test ? [...RAW_RULES, [PREFIXED_RULE, 'a skipping or focusing function']] : RAW_RULES) {
    for (const m of text.matchAll(re)) {
      if (form.endsWith('by bracket') && m[1] && NOT_A_MEMBER_BEFORE.has(m[1])) continue;   // an array literal
      if (form.startsWith('a skipping') && /\bfunction\s*$/.test(text.slice(Math.max(0, m.index - 40), m.index))) continue;  // its declaration
      const name = m.slice(1).filter(Boolean).find((g) => INVERTED.includes(g) || PREFIXED.includes(g));
      hits.push({ line: lineAt(m.index + (name ? m[0].lastIndexOf(name) : 0)), form });
    }
  }
  return hits;
}

// ------------------------------------------------------------------------------------------------ layer B: tokens

const PUNCT = ['>>>=', '...', '===', '!==', '**=', '<<=', '>>=', '>>>', '&&=', '||=', '??=', '=>', '==', '!=', '<=', '>=', '&&',
  '||', '??', '?.', '+=', '-=', '*=', '/=', '%=', '&=', '|=', '^=', '++', '--', '<<', '>>', '**'];
/** Keywords after which an expression starts (so `/` opens a regular expression and `{` an object). */
const EXPR_AFTER = new Set(['return', 'typeof', 'case', 'do', 'else', 'in', 'of', 'new', 'delete', 'void', 'throw', 'instanceof', 'yield', 'await', 'default']);
const OBJECT_AFTER = new Set([...EXPR_AFTER].filter((k) => k !== 'do' && k !== 'else'));
const DECLARES = new Set(['const', 'let', 'var']);
const CONDITIONS = new Set(['if', 'while', 'for', 'with']);
/** TypeScript without JSX: `<T>x` is a type assertion there. */
const NO_JSX = /\.[cm]?ts$/;
const LINE_END = /[\n\u2028\u2029]/;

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
  /** Whether the word at k is a keyword after which an expression starts (`of` is one only after a binding). */
  const keywordAt = (k) => {
    if (!EXPR_AFTER.has(out[k].v) || memberAt(k)) return false;
    if (out[k].v !== 'of') return true;
    const b = out[k - 1];
    return !!b && ((b.t === 'id' && !DECLARES.has(b.v) && !EXPR_AFTER.has(b.v)) || (b.t === 'p' && (b.v === ']' || b.v === '}')));
  };
  /** Whether the tokens before a `{` end a return type: `): Promise<void> {`, `): void {`, `): string[] {`. */
  const returnType = () => {
    let angle = 0, seen = 0;
    for (let k = out.length - 1; k >= 0 && k > out.length - 40; k--, seen++) {
      const t = out[k];
      if (t.t === 'id' || t.t === 'str' || t.t === 'num') continue;
      if (t.t !== 'p') return false;
      if (t.v === '>') angle++; else if (t.v === '>>') angle += 2; else if (t.v === '<') angle--;
      else if (t.v === ':') return seen > 0 && !angle && k > 0 && out[k - 1].t === 'p' && out[k - 1].v === ')';
      else if (!['.', '[', ']', '|', '&', '?', ','].includes(t.v) || (t.v === ',' && !angle)) return false;
    }
    return false;
  };

  const skipSpace = () => {
    while (i < n && /\s/.test(src[i])) { if (src[i] === '\n') line++; i++; }
  };
  const exprStart = (start) => {
    if (out.length === start) return true;
    const p = last();
    if (p.t === 'id') return keywordAt(out.length - 1);
    if (p.t !== 'p') return false;
    if (p.v === ')') return !!p.cond;
    if (p.v === '}') return !!p.block;
    return !(p.v === ']' || p.v === '++' || p.v === '--');
  };
  const isBlock = (start, root) => {
    if (out.length === start) return root;
    if (returnType()) return true;
    const p = last();
    if (p.t === 'id') return memberAt(out.length - 1) || !OBJECT_AFTER.has(p.v) || !keywordAt(out.length - 1);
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

  /** Whether the text at j is the parameter list of a generic arrow or call signature: `(x: T) =>` or `(x: T): T`. */
  function genericParams(j) {
    while (j < n && /\s/.test(src[j])) j++;
    if (src[j] !== '(') return false;
    for (let depth = 0; j < n; j++) {
      if (src[j] === '(') depth++;
      else if (src[j] === ')' && !--depth) break;
    }
    j++;
    while (j < n && /\s/.test(src[j])) j++;
    return src.startsWith('=>', j) || src[j] === ':';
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
    if (src[i] === '<') {                                                   // a generic component: `<List<Item> …>`
      let depth = 0, j = i;
      for (; j < n && j < i + 400; j++) { if (src[j] === '<') depth++; else if (src[j] === '>' && !--depth) break; }
      if (src[j] !== '>') return back();
      line += (src.slice(i, j).match(/\n/g) ?? []).length; i = j + 1;
    }
    skipSpace();
    if (src[i] === ',' || src[i] === '=' || /^extends\b/.test(src.slice(i, i + 8))) return back();   // `<T,>(…) =>`
    if (src[i] === '>' && genericParams(i + 1)) return back();             // `<T>(x: T) => T`
    for (;;) {
      skipSpace();
      if (i >= n) { unreadable('a JSX element', at); return true; }
      if (src.startsWith('/>', i)) { i += 2; break; }
      if (src.startsWith('/*', i)) {
        const e = src.indexOf('*/', i + 2);
        if (e < 0) { unreadable('a comment', line); return true; }
        line += (src.slice(i, e).match(/\n/g) ?? []).length; i = e + 2; continue;
      }
      if (src.startsWith('//', i)) { while (i < n && !LINE_END.test(src[i])) i++; continue; }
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
      if (c === '/' && src[i + 1] === '/') { while (i < n && !LINE_END.test(src[i])) i++; continue; }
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
        while (i < n && (/[\w$#]/.test(src[i]) || src[i] === '\\' || (src.charCodeAt(i) > 127 && !LINE_END.test(src[i])))) {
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
 * [{ key, k (the key's token index), value: [tokens] | null for a shorthand, rest: true for `...name` }]. A computed key
 * that is not a literal (`[mode]`) is { key: null, k, computed: true }. */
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
      else if (v === '[') {
        const e = close(toks, j);
        if (e === j + 2 && plainKey(toks[j + 1]) !== null) { key = plainKey(toks[j + 1]); after = e + 1; }
        else if (isP(toks[e + 1], ':')) { keys.push({ key: null, k: j, value: null, computed: true }); j = e; continue; }
      }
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

/** The index of the name an assignment at e binds when a type annotation stands between them: `const x: typeof it = it`. */
function annotatedName(toks, e) {
  for (let j = e - 1; j > 1 && j > e - 60; j--) {
    const v = pv(toks[j]);
    if (CLOSERS.has(v)) { j = opener(toks, j); continue; }
    if (v === ';' || v === '=' || OPEN[v]) return null;
    if (v === ':') return isId(toks[j - 1]) && isId(toks[j - 2]) && DECLARES.has(toks[j - 2].v) ? j - 1 : null;
  }
  return null;
}

/** The module a value loads: `require('m')`, `import('m')`, `await import('m')`; or null. */
function loadedModule(toks, { from, to }) {
  let j = from;
  if (isId(toks[j], 'await')) j++;
  if (!(isId(toks[j], 'require') || isId(toks[j], 'import')) || !isP(toks[j + 1], '(') || !isP(toks[j + 3], ')') || to !== j + 4) return null;
  return plainKey(toks[j + 2]);
}

/** Whether a call opening at j is written as a test: a title (a string or template) first, a function among its arguments. */
function titled(toks, j) {
  return isP(toks[j], '(') && (toks[j + 1]?.t === 'str' || toks[j + 1]?.t === 'tpl');
}
function calledAsTest(toks, j) {
  if (!titled(toks, j)) return false;
  const end = close(toks, j);
  for (let a = j + 1; a < end; a++) {
    if (isP(toks[a], '=>') || isId(toks[a], 'function')) return true;
    if (OPEN[pv(toks[a])]) a = close(toks, a);
  }
  return false;
}

/** The parameter names of the arrows and functions in a file (a loop variable or a parameter named `test` is no receiver
 * when read). */
function boundLocally(toks) {
  const names = new Set();
  const params = (open) => {
    const end = close(toks, open);
    for (let a = open + 1; a < end; a++) {
      if (OPEN[pv(toks[a])]) { a = close(toks, a); continue; }
      if (isId(toks[a]) && (isP(toks[a - 1], '(') || isP(toks[a - 1], ',') || isP(toks[a - 1], '...'))) names.add(toks[a].v);
    }
  };
  for (let k = 0; k < toks.length; k++) {
    if (isP(toks[k], '=>')) { if (isId(toks[k - 1])) names.add(toks[k - 1].v); else if (isP(toks[k - 1], ')')) params(opener(toks, k - 1)); }
    if (isId(toks[k], 'function')) { let j = k + 1; if (isId(toks[j])) j++; if (isP(toks[j], '(')) params(j); }
    if (isId(toks[k]) && DECLARES.has(toks[k].v) && isId(toks[k + 1]) && (isId(toks[k + 2], 'of') || isId(toks[k + 2], 'in'))) names.add(toks[k + 1].v);
  }
  return names;
}

/** A receiver's scope: the names that are test receivers, the namespaces and globals they are members of, Reflect's
 * names, the names a declaration binds to something else, and every name an import binds. */
function scope(toks) {
  const recv = new Set(RECEIVERS), ns = new Set(GLOBALS), reflect = new Set(['Reflect']);
  const local = new Set(), imported = new Set(), shadow = boundLocally(toks);
  // imports: `import { it as x }`, `import * as v from '…'`, `import t from 'node:test'`, a name from the project's own module
  for (let k = 0; k < toks.length; k++) {
    if (!isId(toks[k], 'import') || isP(toks[k + 1], '(') || isDot(toks[k + 1]) || isDot(toks[k - 1])) continue;
    let e = k + 1;
    while (e < toks.length && e < k + 400 && !isId(toks[e], 'from') && !isP(toks[e], ';')) e++;
    const mod = isId(toks[e], 'from') ? plainKey(toks[e + 1]) ?? '' : '';
    const names = [];
    if (isP(toks[k + 1], '*') && isId(toks[k + 2], 'as') && isId(toks[k + 3])) { ns.add(toks[k + 3].v); imported.add(toks[k + 3].v); }
    let j = k + 1;
    if (isId(toks[j]) && !['type', 'from'].includes(toks[j].v)) {
      names.push(toks[j].v);
      if (/^(node:test|ava|tape)$/.test(mod)) recv.add(toks[j].v);
    }
    for (; j < e; j++) {
      if (!isP(toks[j], '{')) continue;
      const end = close(toks, j);
      for (let a = j + 1; a < end; a++) if (isId(toks[a], 'as') && isId(toks[a - 1]) && RECEIVERS.includes(toks[a - 1].v) && isId(toks[a + 1])) recv.add(toks[a + 1].v);
      for (const part of commaParts(toks, j)) if (isId(part.at(-1))) names.push(part.at(-1).v);
      j = end;
    }
    for (const name of names) { imported.add(name); if (LOCAL_MODULE.test(mod)) local.add(name); }
  }
  // a test function from the project's own module, under another name: one called with a title and a function, or
  // chained with a switch and a title
  for (let k = 0; k < toks.length; k++) {
    const tok = toks[k];
    if (!isId(tok) || !local.has(tok.v) || recv.has(tok.v) || isDot(toks[k - 1])) continue;
    let j = k + 1;
    while (isP(toks[j], '!')) j++;
    if (calledAsTest(toks, j) || (isDot(toks[j]) && SWITCHES.includes(toks[j + 1]?.v) && (titled(toks, j + 2) || toks[j + 2]?.t === 'tpl'))) recv.add(tok.v);
  }
  for (let changed = true; changed;) {
    changed = false;
    const add = (set, name) => { if (!set.has(name)) { set.add(name); changed = true; } };
    for (let e = 1; e < toks.length; e++) {
      if (!isP(toks[e], '=')) continue;
      const value = valueAt(toks, e + 1);
      const at = annotatedName(toks, e) ?? e - 1, target = toks[at];
      if (isP(target, '}') || isP(target, ']')) {
        const open = opener(toks, e - 1);
        if (isP(target, '}')) {
          for (const { key, value: v, rest } of objectKeys(toks, open)) {
            const bound = v === null ? key : (v?.length === 1 && isId(v[0]) ? v[0].v : null);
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
      if (!isId(target) || isDot(toks[at - 1])) continue;          // `exports.it = it` names no new receiver
      if (value.to === value.from + 1 && isId(toks[value.from]) && reflect.has(toks[value.from].v)) add(reflect, target.v);
      const mod = loadedModule(toks, value);                                          // `const v = await import('vitest')`
      if (mod && RUNNER_MODULES.test(mod)) { add(ns, target.v); if (CALLABLE_MODULES.test(mod)) add(recv, target.v); continue; }
      // `context` is Playwright's browser context in most suites: a name given to it is not followed
      if (bareReceivers(toks, value, recv, ns).some((j) => toks[j].v !== 'context') || extendsReceiver(toks, value, recv, ns)) add(recv, target.v);
      else if (DECLARES.has(toks[at - 1]?.v)) shadow.add(target.v);   // `const test = makeRunner()`
    }
  }
  return { recv, ns, reflect, shadow, imported };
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

/** The arguments of a call from open (a `(`) to end: [{ from, to }] index ranges, split at its own commas. */
function argRanges(toks, open, end) {
  const out = [];
  let from = open + 1;
  for (let j = open + 1; j <= end; j++) {
    if (j === end || isP(toks[j], ',')) { if (j > from) out.push({ from, to: j }); from = j + 1; continue; }
    if (OPEN[pv(toks[j])]) j = close(toks, j);
  }
  return out;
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
 * receiver (a cast `(it as any)` included) and TypeScript's non-null `!`.
 * { elements: [{ kind: 'member', name, tok, computed } | { kind: 'call', open, end } | { kind: 'tag' }], end }. */
function walkChain(toks, k) {
  let pre = 0;
  for (let b = k - 1; isP(toks[b], '(') && !(isId(toks[b - 1]) || isP(toks[b - 1], ')') || isP(toks[b - 1], ']')); b--) pre++;
  let j = k + 1, open = k - 1;
  while (pre > 0) {
    if (isP(toks[j], '!')) { j++; continue; }
    if (isId(toks[j], 'as') || isId(toks[j], 'satisfies')) j = close(toks, open);
    if (!isP(toks[j], ')')) break;
    j++; pre--; open--;
  }
  const elements = [];
  while (j < toks.length) {
    if (isP(toks[j], '!') && toks[j + 1]?.line === toks[j].line && (isDot(toks[j + 1]) || isP(toks[j + 1], '[') || isP(toks[j + 1], '(') || toks[j + 1].t === 'tpl')) {
      j++;
    } else if (isDot(toks[j]) && toks[j + 1]?.t === 'id') {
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

/** The body `{ … }` of a `function` expression at k (`function`, `async function`): [open, close], or null. */
function functionBody(toks, k) {
  let j = k;
  if (isId(toks[j], 'async')) j++;
  if (!isId(toks[j], 'function')) return null;
  j++;
  if (isP(toks[j], '*')) j++;
  if (isId(toks[j])) j++;
  if (!isP(toks[j], '(')) return null;
  j = close(toks, j) + 1;
  if (isP(toks[j], ':')) while (j < toks.length && !isP(toks[j], '{')) j++;
  return isP(toks[j], '{') ? [j, close(toks, j)] : null;
}

/** The options written in a call's arguments (open to end): an object with a switch key whose value is not `false`, or
 * with a computed key that is not a literal. An argument that is a function, and a function's body, is the test's code
 * and is not read. */
function optionHits(toks, open, end, hit) {
  for (const { from, to } of argRanges(toks, open, end)) {
    if (isId(toks[from], 'function') || isId(toks[from], 'async')) continue;
    let fn = false;
    for (let a = from; a < to && !fn; a++) { if (isP(toks[a], '=>')) fn = true; else if (OPEN[pv(toks[a])]) a = close(toks, a); }
    if (fn) continue;
    for (let a = from; a < to; a++) {
      if (!isP(toks[a], '{')) continue;
      if (isP(toks[a - 1], '=>') || isP(toks[a - 1], ')')) { a = close(toks, a); continue; }    // a function's body
      if (isP(toks[a - 1], ':') && (isP(toks[a - 3], '{') || isP(toks[a - 3], ','))) continue;   // a property's value: data
      for (const { key, k, value, computed } of objectKeys(toks, a)) {
        if (computed) hit(toks[k], 'an option of a test call under a computed key (its name cannot be read)');
        else if (OPTIONS.includes(key) && !(value && value.length === 1 && isId(value[0], 'false'))) hit(toks[k], 'an option of a test call');
      }
    }
  }
}

function scriptSwitches(src, file) {
  const toks = tokens(src, file), hits = [];
  const hit = (tok, form) => hits.push({ line: tok.line, form });
  if (toks.open) hits.push({ line: toks.open.line, form: `the check could not read this file from here: ${toks.open.what} is still open at the end` });
  const { recv, ns, reflect, shadow, imported } = scope(toks);
  const contexts = new Map(Object.entries(CONTEXTS));
  /** A parameter that is a test's context: calls on it are read; `skip` destructured from it is refused. */
  const contextParam = (p, calls) => {
    if (p?.name) contexts.set(p.name, calls);
    if (p?.pattern !== undefined && objectKeys(toks, p.pattern).some(({ key }) => key === 'skip')) hit(toks[p.pattern], "skip taken from the test's context");
  };
  /** Mocha's `this.skip()` in a `function` given to a test or a hook. */
  const thisSkip = (a) => {
    const body = functionBody(toks, a);
    if (!body) return;
    for (let j = body[0]; j < body[1]; j++) {
      if (isId(toks[j], 'this') && isP(toks[j + 1], '.') && isId(toks[j + 2], 'skip') && isP(toks[j + 3], '(')) hit(toks[j + 2], 'a switch called on the test\'s context (this)');
    }
  };
  // hooks: `beforeEach((ctx) => ctx.skip())`, `beforeEach(({ skip }) => skip())`, `beforeEach(function () { this.skip(); })`
  for (let k = 0; k < toks.length; k++) {
    if (!isId(toks[k]) || !HOOKS.includes(toks[k].v) || isDot(toks[k - 1]) || !isP(toks[k + 1], '(')) continue;
    const params = functionParams(toks, k + 2);
    if (params) contextParam(params[0], CTX_CALLS);
    thisSkip(k + 2);
  }
  for (let k = 0; k < toks.length; k++) {
    if (!receiverAt(toks, k, recv, ns)) continue;
    let s = k;
    while (isP(toks[s - 1], '(') && !(isId(toks[s - 2]) || isP(toks[s - 2], ')') || isP(toks[s - 2], ']'))) s--;
    if (isDot(toks[k - 1])) s = isP(toks[k - 2], ')') ? opener(toks, k - 2) - 1 : k - 2;
    const { elements, end } = walkChain(toks, k);
    const rowsAt = elements.findIndex((e) => e.kind === 'member' && (e.name === 'each' || e.name === 'for'));
    const rowsCall = rowsAt < 0 ? -1 : elements.findIndex((e, x) => x > rowsAt && (e.kind === 'call' || e.kind === 'tag'));
    const forRows = rowsAt >= 0 && elements[rowsAt].name === 'for';
    let extend = false;
    elements.forEach((el, x) => {
      if (el.kind === 'member') {
        if (el.name === 'extend') extend = true;
        const used = x < elements.length - 1;
        if (!el.computed && !SWITCHES.includes(el.name)) return;
        if (used) hit(el.tok, el.computed ? 'a computed member of a test receiver (its name cannot be read)' : 'a switch on a test receiver');
        else if (!el.computed && NAMES.includes(el.name) && !isP(toks[end], '=') && !shadow.has(toks[k].v) && !isId(toks[s - 1], 'delete')) {
          hit(el.tok, 'a switch on a test receiver, taken as a value');
        }
        return;
      }
      if (el.kind !== 'call' || x === rowsCall) return;                  // the rows of `.each`/`.for` are data
      if (!extend) optionHits(toks, el.open, el.end, hit);
      if (x === 0) {                                                     // `it('title')`: a test without a body is a to-do
        const t = toks[el.open + 1];
        const after = t?.t === 'str' ? el.open + 2 : t?.t === 'tpl' ? t.end : -1;
        if (after === el.end && !shadow.has(toks[k].v)) hit(t, 'a test with a title and no function (a to-do)');
      }
      if (extend) {                                                      // a fixture's third parameter is the testInfo
        for (let a = el.open + 1; a < el.end; a++) {
          if (!isP(toks[a], '=>') || !isP(toks[a - 1], ')')) continue;
          const o = opener(toks, a - 1), params = functionParams(toks, isId(toks[o - 1], 'async') ? o - 1 : o);
          if (params?.length >= 3 && params[2].name) contexts.set(params[2].name, INFO_CALLS);
        }
        return;
      }
      for (const { from } of argRanges(toks, el.open, el.end)) {
        const params = functionParams(toks, from);
        if (!params) continue;
        if (rowsAt < 0) { contextParam(params[0], CTX_CALLS); if (params[1]?.name) contexts.set(params[1].name, INFO_CALLS); }
        else if (forRows && x > rowsCall) contextParam(params[1], CTX_CALLS);   // `.for` gives the context second
        thisSkip(from);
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
    if (tok.t === 'id' && !isDot(toks[k - 1]) && contexts.has(tok.v) && isDot(toks[k + 1])) {
      if (contexts.get(tok.v).includes(toks[k + 2]?.v) && (isP(toks[k + 3], '(') || toks[k + 3]?.t === 'tpl')) hit(toks[k + 2], "a switch called on the test's context");
      if (contexts.get(tok.v) === CTX_CALLS && isId(toks[k + 2], 'test') && isP(toks[k + 3], '(')) optionHits(toks, k + 3, close(toks, k + 3), hit);   // `t.test('sub', { skip: true }, …)`
    }
    if (isId(tok, 'pending') && !isDot(toks[k - 1]) && isP(toks[k + 1], '(') && !imported.has('pending')
        && !toks.some((t, j) => isId(t, 'pending') && (isId(toks[j - 1], 'function') || DECLARES.has(toks[j - 1]?.v)))) {
      hit(tok, "Jasmine's pending()");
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

/** C# source with comments, preprocessor lines and the contents of strings and characters blanked (lines kept). */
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
  return out.replace(/^[ \t]*#.*$/gm, keep);
}

const OFF_ATTRIBUTE = /^(?:Ignore|Explicit|SkippableFact|SkippableTheory|ConditionalFact\w*|ConditionalTheory\w*)$/;
const OFF_ARGUMENT = /\b(?:Skip|SkipWhen|SkipUnless|Ignore|IgnoreReason|IgnoreMessage)\s*=(?!=)/;
const EXPLICIT_ARGUMENT = /\bExplicit\s*=(?!=)\s*(?!false\b)/;
const OFF_CALL = /\b(?:Assert\s*\.\s*(?:Ignore|Inconclusive|Skip|SkipWhen|SkipUnless)|Skip\s*\.\s*(?:If|IfNot))\s*\(/g;
const ATTRIBUTE = /^\s*((?:global::)?[A-Za-z_@][\w.]*(?:::[\w.]+)?)\s*(<[^()]*>)?\s*(?:\(([\s\S]*)\))?\s*$/;

function csharpSwitches(src) {
  const text = blankCsharp(src), hits = [];
  const lineAt = (k) => text.slice(0, k).split('\n').length;
  for (let i = 0; i < text.length; i++) {
    if (text[i] !== '[') continue;
    // an attribute section starts a declaration: not after a name, a closing bracket or an operator
    const before = /\S?\s*$/.exec(text.slice(Math.max(0, i - 400), i))[0].trim();
    if (/[\w)>(,=?:]/.test(before)) continue;     // an indexer, an array type, an argument, a collection expression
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
    const line = lineAt(i);
    for (const [, full, , args] of attrs) {
      const name = full.split(/::|\./).at(-1).replace(/Attribute$/, '');
      if (OFF_ATTRIBUTE.test(name)) hits.push({ line, form: 'an attribute that switches the test off' });
      else if (args !== undefined && OFF_ARGUMENT.test(args)) hits.push({ line, form: 'an attribute argument that skips or ignores the test' });
      else if (args !== undefined && EXPLICIT_ARGUMENT.test(args)) hits.push({ line, form: 'an attribute argument that makes the test explicit' });
    }
  }
  for (const m of text.matchAll(OFF_CALL)) hits.push({ line: lineAt(m.index), form: 'a call that skips the test as it runs' });
  return hits;
}

/** The places in one file's text where a test is switched off: [{ line, form, text }], one per line. A file that is not
 * a test file (`test: false`) is read by layer A only, without the functions named by a prefix. */
export function switchedOff(source, file, { test = true } = {}) {
  source = source.replace(/^﻿/, '').replace(/\r\n?/g, '\n');
  const lines = source.split('\n');
  const hits = file.endsWith('.cs') ? csharpSwitches(source) : [...rawSwitches(source, test), ...(test ? scriptSwitches(source, file) : [])];
  const seen = new Set();
  return hits.sort((a, b) => a.line - b.line).filter((h) => !seen.has(h.line) && seen.add(h.line))
    .map((h) => ({ ...h, text: (lines[h.line - 1] ?? '').trim() }));
}

/** The files under a root: [absolute path, relative path, whether a C# test project holds it]. */
function* walk(abs, rel, packageRoot, csTest) {
  if (statSync(abs).isFile()) { yield [abs, rel, csTest]; return; }
  const entries = readdirSync(abs, { withFileTypes: true });
  const files = entries.filter((e) => e.isFile());
  const projects = files.filter((e) => e.name.endsWith('.csproj'));
  if (projects.length) csTest = projects.some((e) => CS_TEST_PACKAGE.test(readFileSync(path.join(abs, e.name), 'utf8')));
  const root = packageRoot || projects.length > 0 || files.some((e) => e.name === 'package.json');
  for (const e of entries) {
    const r = rel ? `${rel}/${e.name}` : e.name;
    if (e.isFile()) yield [path.join(abs, e.name), r, csTest];
    else if (e.isDirectory() && !NOT_SOURCE.has(e.name) && !(root && OUTPUT_DIRS.has(e.name))) yield* walk(path.join(abs, e.name), r, false, csTest);
  }
}

/** The allow-list of a root: entries { file, text, line } (a repository path and one source line's text, tab-separated). */
function allowList(root) {
  const f = path.join(root, ALLOW_LIST), entries = [], problems = [];
  if (!existsSync(f)) return { entries, problems };
  readFileSync(f, 'utf8').replace(/\r\n?/g, '\n').split('\n').forEach((raw, x) => {
    if (!raw.trim() || raw.trimStart().startsWith('#')) return;
    const tab = raw.indexOf('\t');
    const file = tab < 0 ? '' : raw.slice(0, tab).trim().replace(/^\.\//, ''), text = tab < 0 ? '' : raw.slice(tab + 1).trim();
    if (!file || !text) problems.push(`${path.join(root, ALLOW_LIST)}:${x + 1}: not "<path><TAB><the line's text>": ${raw.trim()}`);
    else entries.push({ file, text, line: x + 1, used: false });
  });
  return { entries, problems };
}

function main(argv) {
  if (argv.some((a) => a.startsWith('-'))) { console.error('usage: node ci/test-switch-check.mjs [path...]'); return 2; }
  let tests = 0, others = 0;
  const found = [], allowed = [], problems = [];
  for (const root of argv.length ? argv : ['.']) {
    const dir = statSync(root).isDirectory();
    const allow = dir ? allowList(root) : { entries: [], problems: [] };
    problems.push(...allow.problems);
    for (const [abs, rel, csTest] of walk(root, dir ? '' : root, true, false)) {
      let source = null, test;
      if (rel.endsWith('.cs')) {
        if (!csTest && !CS_TEST_USING.test(source = readFileSync(abs, 'utf8'))) continue;
        test = true;
      } else if (isSourceFile(rel)) test = isTestFile(rel);
      else continue;
      if (test) tests++; else others++;
      for (const hit of switchedOff(source ?? readFileSync(abs, 'utf8'), rel, { test })) {
        const place = { file: dir ? path.join(root, rel) : root, ...hit };
        const entry = allow.entries.find((e) => e.file === rel && e.text === hit.text);
        if (entry) { entry.used = true; allowed.push(place); } else found.push(place);
      }
    }
    for (const e of allow.entries) if (!e.used) problems.push(`${path.join(root, ALLOW_LIST)}:${e.line}: an entry that matches nothing (remove it): ${e.file}\t${e.text}`);
  }
  for (const f of allowed) console.log(`  ${f.file}:${f.line}: ${f.form}: ${f.text} (allowed by ${ALLOW_LIST})`);
  if (!tests) problems.push('no test file found: a repository under this pipeline has at least one (see the header for what counts as one)');
  if (found.length || problems.length) {
    if (found.length) {
      console.error('test-switch-check: FAILED: a test is never switched off (skipped, focused, to-do, conditional or inverted)');
      for (const f of found) console.error(`  ${f.file}:${f.line}: ${f.form}: ${f.text}`);
    }
    for (const p of problems) console.error(`test-switch-check: FAILED: ${p}`);
    return 1;
  }
  console.log(`test-switch-check: ${tests} test file(s), ${others} other source file(s), none switched off`
    + (allowed.length ? `; ${allowed.length} allowed by ${ALLOW_LIST}` : ''));
  return 0;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === path.resolve(process.argv[1])) process.exit(main(process.argv.slice(2)));
