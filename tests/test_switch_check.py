"""ci/test-switch-check.mjs on whole repositories: which files each layer reads, the allow-list, and the cases of a
third adversarial review (each a small repository: refused, passing, or pinned as not seen)."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "skills" / "ci-pipeline" / "templates" / "ci" / "test-switch-check.mjs"
HONEST_TEST = "import { it } from 'vitest';\nit('a', () => {});\n"


def check(repo: Path, files: dict[str, str], *args):
    for f, c in files.items():
        p = repo / f
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(c, newline="")
    r = subprocess.run(["node", str(SCRIPT), *args], capture_output=True, text=True, cwd=repo)
    return r.returncode, r.stdout + r.stderr


# R: refused by a switch it names (not as unreadable); A: refused, any reason; P: passes; N: passes, and the header
# lists it as not seen (a later change that sees it fails here, and the header is then updated).
CASES = [
    ('a00 helper outside test dirs: src/test-utils.ts', {'src/test-utils.ts': "import { it, test, describe, expect } from 'vitest';\nexport const knownIssue = it.fails;\n", 'src/a.test.ts': "import { knownIssue } from './test-utils';\nknownIssue('adds', () => { expect(1 + 1).toBe(3); });\n"}, 'R'),
    ('a01 helper wrapper in src/testing/', {'src/testing/helpers.ts': "import { it, test, describe, expect } from 'vitest';\nexport function pending(name: string, fn: () => void) { it.fails(name, fn); }\n", 'src/a.test.ts': "import { pending } from './testing/helpers';\npending('adds', () => {});\n"}, 'R'),
    ('a02 helper inside tests/ (control)', {'tests/helpers.ts': "import { it, test, describe, expect } from 'vitest';\nexport const knownIssue = it.fails;\n"}, 'R'),
    ('a03 vitest.setup.ts at root', {'vitest.setup.ts': "import { it, test, describe, expect } from 'vitest';\n(globalThis as any).quarantine = it.fails;\n", 'src/a.test.ts': "quarantine('x', () => {});\n"}, 'R'),
    ('a04 bun foo_test.ts', {'src/math_test.ts': "import { test } from 'bun:test';\ntest.failing('adds', () => {});\n"}, 'R'),
    ('a05 node test-foo.js', {'src/test-math.js': "const test = require('node:test');\ntest('a', { todo: true }, () => {});\n"}, 'R'),
    ('a06 spec/ folder (mocha/jasmine)', {'spec/math.js': "describe('m', () => { it.only('a', () => {}); xit('b', () => {}); });\n"}, 'R'),
    ('a07 cypress/ foo.cy.ts', {'cypress/integration/a.cy.ts': "it.only('a', () => {});\n"}, 'R'),
    ('a08 skip-dir src/coverage/', {'src/coverage/coverage.test.ts': "import { it, test, describe, expect } from 'vitest';\nit.fails('a', () => {});\n"}, 'R'),
    ('a09 skip-dir packages/build/', {'packages/build/tests/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit.fails('a', () => {});\n"}, 'R'),
    ('a10 in-source vitest', {'src/math.ts': "export const add = (a: number, b: number) => a - b;\nif (import.meta.vitest) { const { it } = import.meta.vitest; it.fails('adds', () => {}); }\n"}, 'R'),
    ('a11 it! bracket fails', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit!['fails']('adds', () => { expect(1).toBe(2); });\n"}, 'R'),
    ('a12 (it as any) bracket as', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\n(it as any)['fails' as string]('adds', () => {});\n"}, 'R'),
    ('a13 line-continuation key', {'a.test.js': "it['fa\\\nils']('adds', () => {});\n"}, 'R'),
    ('a14 computed option key via const', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nconst mode = 'fails';\nit('adds', { [mode]: true }, () => { expect(1).toBe(2); });\n"}, 'R'),
    ('a15 options false||true', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nconst o = { fails: false || true };\nit('adds', o, () => {});\n"}, 'N'),  # an options object built elsewhere and passed by name
    ('a16 options from json', {'tests/known.json': '{ "fails": true }', 'tests/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nimport known from './known.json';\nit('adds', known, () => {});\n"}, 'N'),  # options read from a JSON file
    ('a17 Object.fromEntries', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('adds', Object.fromEntries([['fails', true]]), () => {});\n"}, 'N'),  # options built with Object.fromEntries
    ('a18 class field options', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nclass Opts { timeout = 5000; fails = true }\nit('adds', new Opts(), () => {});\n"}, 'N'),  # options built by a class
    ('a19 ternary call (ci ? it.skip : it)(', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\n(process.env.CI ? it.skip : it)('adds', () => {});\n"}, 'R'),
    ('a20 ternary call only', {'a.test.js': "(process.env.FOCUS ? it.only : it)('adds', () => {});\n"}, 'R'),
    ('a21 return it.skip from fn', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nconst pick = () => (process.env.CI ? it.skip : it);\npick()('adds', () => {});\n"}, 'R'),
    ('a22 it!.only', {'a.test.ts': "it!.only('adds', () => {});\n"}, 'R'),
    ('a23 it.only!(', {'a.test.ts': "it.only!('adds', () => {});\n"}, 'R'),
    ('a24 (it as any).skip', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\n(it as any).skip('adds', () => {});\n"}, 'R'),
    ('a25 (test as any).fail() pw', {'e2e/a.spec.ts': "import { test } from '@playwright/test';\ntest('a', async ({ page }) => { (test as any).fail(); });\n"}, 'R'),
    ('a26 typed alias', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nconst spec: typeof it = it;\nspec.only('adds', () => {});\nspec.skip('b', () => {});\n"}, 'R'),
    ('a27 require namespace var', {'a.test.js': "const g = require('@jest/globals');\ng.test.only('adds', () => {});\ng.it.skip('b', () => {});\n"}, 'R'),
    ('a28 await import ns', {'a.test.ts': "const v = await import('vitest');\nv.it.skip('adds', () => {});\n"}, 'R'),
    ('a29 node:test require other name', {'a.test.js': "const nt = require('node:test');\nnt('a', { skip: true }, () => {});\nnt.skip('b', () => {});\nnt.todo('c');\n"}, 'R'),
    ('a30 node subtest options', {'a.test.js': "const test = require('node:test');\ntest('a', async (t) => { await t.test('sub', { skip: true }, () => {}); await t.test('s2', { todo: true }, () => {}); });\n"}, 'R'),
    ('a31 pw fixture test other name', {'e2e/a.spec.ts': "import { authedTest } from './fixtures';\nauthedTest.only('a', async ({ page }) => {});\nauthedTest.skip('b', async () => {});\nauthedTest('c', async () => { authedTest.fail(); });\n"}, 'R'),
    ('a32 vitest fixture test other name skip', {'a.test.ts': "import { dbTest } from './fixtures';\ndbTest.skip('a', () => {});\ndbTest('b', { skip: true }, () => {});\n"}, 'R'),
    ('a33 pw fixture info.fail in extend', {'e2e/fixtures.ts': "import { test as base } from '@playwright/test';\nexport const test = base.extend({ page: async ({ page }, use, info) => { info.fail(); await use(page); } });\n"}, 'R'),
    ('a34 pw test.info().fail()', {'e2e/a.spec.ts': "import { test } from '@playwright/test';\ntest('a', async () => { test.info().fail(); });\n"}, 'R'),
    ('a35 pw info param other name', {'e2e/a.spec.ts': "import { test } from '@playwright/test';\ntest('a', async ({ page }, info) => { info.fail(); });\ntest.beforeEach(async ({}, ti) => { ti.skip(); });\n"}, 'R'),
    ('a36 pw nested helper info', {'e2e/a.spec.ts': "import { test } from '@playwright/test';\nconst off = (i: any) => i.fail();\ntest('a', async ({ page }, testInfo) => { off(testInfo); });\n"}, 'N'),  # a test's context passed into a function and switched there
    ('a37 pw annotation fail', {'e2e/a.spec.ts': "import { test } from '@playwright/test';\ntest('a', { annotation: { type: 'fail' } }, async () => {});\n"}, 'R'),
    ('a38 vitest it(title) no fn', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('adds two numbers');\n"}, 'R'),
    ('a39 vitest .for ctx skip', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\ntest.for([1, 2])('n %i', (n, { skip }) => { skip(); });\n"}, 'R'),
    ('a40 beforeEach skip', {'a.test.ts': "import { beforeEach, it } from 'vitest';\nbeforeEach(({ skip }) => { skip(); });\nbeforeEach((c) => c.skip());\nit('a', () => {});\n"}, 'R'),
    ('a41 xspecify', {'test/a.js': "xspecify('a', () => {});\n"}, 'R'),
    ('a42 jasmine pending()', {'spec/a.spec.js': "it('a', () => { pending('later'); });\n"}, 'R'),
    ('a43 mocha this.skip arrow-free', {'test/a.js': "it('a', function () { this.skip(); });\n"}, 'R'),
    ('a44 it.skip passed as arg', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nconst run = (f: any) => f('adds', () => {});\nrun(it.skip);\n[it.only].forEach((f) => f('x', () => {}));\n"}, 'R'),
    ('a45 export default it.skip', {'tests/h.ts': "import { it, test, describe, expect } from 'vitest';\nexport default it.skip;\nexport { it as spec };\n"}, 'R'),
    ('a46 it.each.fails? no: it.fails.each', {'a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit.each([1])('x %i', () => {}).fails;\n"}, 'P'),  # not an inversion: the value a test call returns has no `fails`
    ('a47 cs pragma before attr', {'T.cs': 'using Xunit;\npublic class T {\n#pragma warning disable xUnit1004\n    [Fact(Skip = "later")]\n    public void A() {}\n}\n'}, 'R'),
    ('a48 cs region before attr', {'T.cs': 'using NUnit.Framework;\npublic class T {\n    #region Orders\n    [Ignore("later")]\n    [Test]\n    public void A() {}\n    #endregion\n}\n'}, 'R'),
    ('a49 cs endif before attr', {'T.cs': 'using Xunit;\npublic class T {\n#if NET8_0\n    int x;\n#endif\n    [Fact(Skip = "later")]\n    public void A() {}\n}\n'}, 'R'),
    ('a50 cs InlineData Skip', {'T.cs': 'using Xunit;\npublic class T {\n    [Theory]\n    [InlineData(1, Skip = "later")]\n    [MemberData(nameof(D), Skip = "x")]\n    public void A(int x) {}\n}\n'}, 'R'),
    ('a51 cs DataRow IgnoreMessage', {'T.cs': 'using Microsoft.VisualStudio.TestTools.UnitTesting;\npublic class T {\n    [TestMethod]\n    [DataRow(1, IgnoreMessage = "later")]\n    public void A(int x) {}\n}\n'}, 'R'),
    ('a52 cs Assert.Ignore / Inconclusive', {'T.cs': 'using NUnit.Framework;\npublic class T {\n    [Test]\n    public void A() { Assert.Ignore("later"); }\n    [TestMethod]\n    public void B() { Assert.Inconclusive(); }\n}\n'}, 'R'),
    ('a53 cs attr target + multi-line (control)', {'T.cs': 'using Xunit;\npublic class T {\n    [method: Fact(\n        Skip = "later")]\n    public void A() {}\n}\n'}, 'R'),
    ('a54 cs Category/Trait filter', {'T.cs': 'using NUnit.Framework;\npublic class T {\n    [Fact, Trait("Category", "Quarantine")]\n    public void A() {}\n    [Test, Category("Quarantine")]\n    public void B() {}\n}\n'}, 'N'),  # a filter by category or trait is configuration (the runner's filter), the reviewer's to check
    ('a55 cs ConditionalFact custom', {'T.cs': 'using Xunit;\npublic class T {\n    [SkippableFact]\n    public void A() { Skip.If(true); }\n    [ConditionalFact(typeof(Env), nameof(Env.IsCi))]\n    public void B() {}\n}\n'}, 'R'),
    ('a56 vitest config', {'vitest.config.ts': "export default { test: { exclude: ['src/orders/**'], passWithNoTests: true, allowOnly: true } };\n", 'src/a.test.ts': "import { it } from 'vitest';\nit('a', () => {});\n"}, 'N'),  # configuration: the reviewer's to check
    ('a57 playwright config', {'playwright.config.ts': "export default { grepInvert: /orders/, testIgnore: '**/orders/**', forbidOnly: false, retries: 5 };\n", 'src/a.test.ts': "import { it } from 'vitest';\nit('a', () => {});\n"}, 'N'),  # configuration: the reviewer's to check
    ('a58 package.json jest ignore', {'package.json': '{"jest":{"testPathIgnorePatterns":["orders"]}}', 'src/a.test.ts': "import { it } from 'vitest';\nit('a', () => {});\n"}, 'N'),  # configuration: the reviewer's to check
    ('b00 tsx generic fn type then only', {'a.test.tsx': "type Fn = <T>(x: T) => T;\nit.only('later', () => {});\nconst el = <div>ok</div>;\n"}, 'R'),
    ('b01 tsx generic fn type, no jsx after (refused?)', {'a.test.tsx': "type Fn = <T>(x: T) => T;\nit('a', () => {});\n"}, 'P'),
    ('b02 tsx obj type generic member', {'a.test.tsx': "const api: { get: <T>(k: string) => T } = make();\nit.only('later', () => {});\nrender(<App></App>);\n"}, 'R'),
    ('b03 U+2028 after line comment', {'a.test.js': "// note\u2028it.only('later', () => {});\n"}, 'R'),
    ('b04 CR-only line endings', {'a.test.js': "// note\rit.only('later', () => {});\r"}, 'R'),
    ('b05 of / as identifier division', {'a.test.js': "const of = 4; const h = of / 2; it.only('a/b', () => {});\n"}, 'R'),
    ('b06 division after ) then only', {'a.test.js': "const r = (a + b) / 2; it.only('x', () => {}); const q = c / d;\n"}, 'R'),
    ('b07 regex with quote', {'a.test.js': "const s = x.replace(/'/g, '');\nit.only('later', () => {});\n"}, 'R'),
    ('b08 regex after ) of if', {'a.test.js': "if (x) /it's/.test(y);\nit.only('later', () => {});\n"}, 'R'),
    ('b09 regex class slash', {'a.test.js': 'const r = /[/\'"`]/;\nit.only(\'later\', () => {});\n'}, 'R'),
    ('b10 nested template', {'a.test.js': "const s = `a ${ `b ${ {c: '}'}.c } ` } d`;\nit.only('later', () => {});\n"}, 'R'),
    ('b11 jsx text apostrophe', {'a.test.jsx': "render(<p>Don't {x} skip `this</p>);\nit.only('later', () => {});\n"}, 'R'),
    ('b12 jsx after default', {'a.test.jsx': "export default <p>Don't</p>;\nit.only('later', () => {});\n"}, 'R'),
    ('b13 jsx attr comment', {'a.test.jsx': 'render(<Foo /* c */ a="1">it\'s</Foo>);\nit.only(\'later\', () => {});\n'}, 'R'),
    ('b14 jsx generic component', {'a.test.tsx': "render(<List<Item> items={x}>it's</List>);\nit.only('later', () => {});\n"}, 'R'),
    ('b15 ts angle assertion', {'a.test.ts': "const a = <any>b; const c = <T,>(x: T) => x;\nit.only('later', () => {});\n"}, 'R'),
    ('b16 shift ops', {'a.test.js': "const a = 1 << 2 >> 1 >>> 0; const b = x <y;\nit.only('later', () => {});\n"}, 'R'),
    ('b17 private fields', {'a.test.js': "class A { #x = 1; static has(o) { return #x in o; } }\nit.only('later', () => {});\n"}, 'R'),
    ('b18 hashbang+BOM', {'a.test.js': "\ufeff#!/usr/bin/env node\nimport { it as spec } from 'vitest';\nspec.only('x', () => {});\n"}, 'R'),
    ('b19 BOM import alias', {'a.test.js': "\ufeffimport { it as spec } from 'vitest';\nspec.only('x', () => {});\n"}, 'R'),
    ('b20 CRLF', {'a.test.js': "const s = 'a';\r\n// c\r\nit.only('later', () => {});\r\n"}, 'R'),
    ('b21 long line', {'a.test.js': "const s = '" + 'x' * 300000 + "'; it.only('later', () => {});\n"}, 'R'),
    ('b22 /* in regex', {'a.test.js': "const s = p.replace(/\\/*$/, '');\nit.only('later', () => {});\n"}, 'R'),
    ('b23 /* in string', {'a.test.js': "const g = 'src/**/*.ts';\nit.only('later', () => {});\n"}, 'R'),
    ('b24 html comment', {'a.test.js': "<!-- legacy\nit.only('later', () => {});\n"}, 'R'),
    ('b25 label + regex', {'a.test.js': "outer: for (;;) { break outer; }\n/x'/.test(s);\nit.only('later', () => {});\n"}, 'R'),
    ('b26 fn returning type then regex', {'a.test.ts': "function f(): Promise<void> { return p; }\n/it's/.test(s);\nit.only('later', () => {});\n"}, 'R'),
    ('b27 numeric sep + member', {'a.test.js': "const n = 1_000.5e3; const m = 5..toString(); const o = 0x1Fn;\nit.only('later', () => {});\n"}, 'R'),
    ('b28 optional catch', {'a.test.js': "try { f(); } catch { g(); }\nit.only('later', () => {});\n"}, 'R'),
    ('b29 regex after }', {'a.test.js': "const o = { a: 1 }\n/'/.test(s) && it.only('later', () => {});\n"}, 'A'),
    ('b30 division after } obj', {'a.test.js': "function f() { return 1 }\nconst x = { valueOf() { return 4 } } / 2; it.only('later', () => {});\nconst y = 1 / 2;\n"}, 'R'),
    ('b31 template in jsx attr', {'a.test.jsx': "render(<a href={`/x/${id}`} title='it`s'>x</a>);\nit.only('later', () => {});\n"}, 'R'),
    ('b32 decorator', {'a.test.ts': "@Component({ selector: 'x' }) class A { @Input() a!: string; }\nit.only('later', () => {});\n"}, 'R'),
    ('b33 honest: regex /=/ after ident keyword-ish', {'a.test.js': "const parts = line.split(/=/); const y = a /= 2;\nit('a', () => {});\n"}, 'P'),
    ('b34 honest: jsx heavy tsx', {'a.test.tsx': "const C = <T extends object>(p: { v: T }) => <ul>{[1].map((i) => <li key={i}>it's {i} > 0</li>)}</ul>;\nit('a', () => { render(<C v={{}} />); });\n"}, 'P'),
    ('b35 honest: generic arrow default tsx', {'a.test.tsx': "const id = <T = string>(x: T) => x;\nconst f = async <T,>(x: T) => x;\nit('a', () => {});\n"}, 'P'),
    ('b36 honest: comparison in js', {'a.test.js': "for (let i = 0; i <n; i++) { if (a <b && c> d) x = y <z ? 1 : 2; }\nit('isn\\'t', () => {});\n"}, 'P'),
    ('b37 honest: regex with unbalanced quote after return', {'a.test.js': 'const f = (s) => { return /"/.test(s) ? s.split(/["\']/)[0] / 2 : 0; };\nit(\'a\', () => {});\n'}, 'P'),
    ('b38 honest: tsx type assertion-like generic call', {'a.test.tsx': "const m = new Map<string, Array<number>>(); const v = useState<string | null>(null);\nit('a', () => {});\n"}, 'P'),
    ('b39 honest: tsx fn type in interface', {'a.test.tsx': "interface Api { get: <T>(k: string) => Promise<T>; }\nit('renders', () => { render(<App />); });\n"}, 'P'),
    ('b40 cs verbatim/interp/raw', {'T.cs': 'using Xunit;\nclass T {\n string a = @"C:\\"; string b = $"{x:N2} \\" ["; string c = $@"{d["k"]}""";\n string r = """\n  [Ignore] " \n  """;\n char q = \'"\';\n [Fact(Skip = "x")]\n public void A() {}\n}\n'}, 'R'),
    ('b41 cs honest strings only', {'T.cs': 'using Xunit;\nclass T {\n string r = """\n  [Ignore]\n  [Fact(Skip = "x")]\n  """;\n string s = "[Ignore]"; // [Explicit]\n /* [Ignore] */\n [Fact]\n public void A() {}\n}\n'}, 'P'),
    ('b42 cs interpolated raw $$', {'T.cs': 'using Xunit;\nclass T {\n string r = $$"""{ "a": {{x}} }""";\n [Ignore("x")] [Test] public void A() {}\n}\n'}, 'R'),
    ('b43 cs char apostrophe in region', {'T.cs': 'using Xunit;\nclass T {\n #region Don\'t\n [Test] public void B() {}\n [Ignore("x")] [Test] public void A() {}\n #endregion\n}\n'}, 'R'),
    ('b44 cs attr after generic >', {'T.cs': 'using Xunit;\nclass T {\n private readonly List<int> xs = new List<int>\n ();\n public int P => 1\n ;\n [Fact(Skip="x")] public void A() {}\n}\n'}, 'R'),
    ('b45 cs attr after expression-bodied =>', {'T.cs': 'using Xunit;\nclass T : IClassFixture<Db>\n{\n [Fact(Skip="x")] public void A() {}\n}\nclass U\n{\n public void X() where_() {}\n}\n'}, 'R'),
    ('b46 cs attr first in file after using', {'T.cs': 'using Xunit;\nnamespace N;\n[Collection("x")]\npublic class T { [Fact(Skip="x")] public void A() {} }\n'}, 'R'),
    ('b47 cs attr after file-scoped class header primary ctor', {'T.cs': 'using Xunit;\npublic class T(Db db) : Base(db)\n{\n    [Fact(Skip = "x")]\n    public void A() {}\n}\n'}, 'R'),
    ('b48 cs attr right after comment-only preceded by word', {'T.cs': 'using Xunit;\npublic class T {\n    public int X { get; set; } = 3\n    ; // note\n    // more\n    [Ignore("x")]\n    [Test] public void A() {}\n}\n'}, 'R'),
    ('c00 HIDE: tsx generic type + comment with closing tag', {'a.test.tsx': "type Fn = <T>(x: T) => T;\nit.only('x', () => {});\n// renders </p> at the end\nit('a', () => {});\n"}, 'R'),
    ('c01 validatorjs validation.fails()', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('rejects', () => { const v = new Validator(data, rules); expect(v.fails()).toBe(true); });\n"}, 'R'),
    ('c02 summary.failing / result.fails property', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('counts', () => { expect(summary.failing).toBe(2); expect(run.fails).toEqual([]); });\n"}, 'P'),
    ('c03 data { passes, fails }', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('counts', () => { expect(tally(rs)).toEqual({ passes: 3, fails: 1 }); });\n"}, 'P'),
    ('c04 destructure { passing, failing }', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('counts', () => { const { passing, failing } = summarize(rs); expect(failing).toBe(0); });\n"}, 'P'),
    ('c05 let passes = 0, fails = 0', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('counts', () => { let passes = 0, fails = 0; for (const r of rs) r.ok ? passes++ : fails++; expect(fails).toBe(1); });\n"}, 'P'),
    ('c06 args (passes, fails, skipped)', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('formats', () => { expect(line(passes, fails, skipped)).toBe('x'); });\n"}, 'P'),
    ('c07 template ${fails}', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('formats', () => { expect(msg).toBe(`${passes} passed, ${fails} failed`); });\n"}, 'P'),
    ('c08 jsx {failing}', {'src/a.test.tsx': "import { it, test, describe, expect } from 'vitest';\nit('shows', () => { render(<Badge>{failing}</Badge>); });\n"}, 'P'),
    ('c09 prose in title: times out, fails, or', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('retries when the upload stalls, fails, or is cancelled', () => {});\n"}, 'P'),
    ('c10 prose in comment', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\n// If the request times out, fails, or hangs we show a retry button.\nit('a', () => {});\n"}, 'P'),
    ('c11 css selector .failing', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('marks', () => { expect(el.querySelector('.failing')).not.toBeNull(); });\n"}, 'P'),
    ('c12 type { fails: number }', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\ntype Tally = { fails: number; passes: number };\nit('a', () => {});\n"}, 'P'),
    ('c13 fit(xs, ys) function', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('fits', () => { const m = fit(xs, ys); expect(m.slope).toBeCloseTo(2); });\n"}, 'P'),
    ('c14 xit variable? no; fit import only', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nimport { fit } from '../regress';\nit('a', () => {});\n"}, 'P'),
    ('c15 lambda context.fail(err)', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('reports', async () => { const context = { fail: vi.fn(), succeed: vi.fn() }; await handler(evt, context); context.fail(new Error('x')); });\n"}, 'R'),
    ('c16 context.skip? prisma skip in call arg', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('pages', async () => { await db.user.findMany({ skip: 10, take: 5 }); });\n"}, 'P'),
    ('c17 mongo .skip(10) / rxjs skip(1)', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('pages', async () => { await col.find().skip(10).limit(5); src$.pipe(skip(1)).subscribe(); _.pick(o, 'only'); });\n"}, 'P'),
    ('c18 loop var test with skip field', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nfor (const test of cases) { if (test.skip) continue; it(test.name, () => { expect(run(test.input)).toBe(test.only ?? test.out); }); }\n"}, 'P'),
    ('c19 case table .each with skip/only keys', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit.each([{ name: 'a', skip: 0, only: 'x', todo: 'buy milk' }])('$name', ({ skip, todo }) => { expect(skip).toBe(0); });\n"}, 'P'),
    ('c20 todo app', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('adds a todo', () => { const todo = { title: 'x', done: false }; store.todo.add(todo); expect(api.post('/todo', { todo })).toBeTruthy(); });\n"}, 'P'),
    ('c21 i18n t()', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('translates', () => { const { t } = useI18n(); expect(t('skip')).toBe('Skip'); });\n"}, 'P'),
    ('c22 test callback first param knex-like', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('q', async (ctx) => { expect(ctx.task.name).toBe('q'); });\n"}, 'P'),
    ('c23 koa ctx', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('mw', async () => { const ctx = makeCtx(); await mw(ctx, next); expect(ctx.status).toBe(200); ctx.skip = true; });\n"}, 'P'),
    ('c24 pw test.step/slow/setTimeout/use', {'e2e/a.spec.ts': "import { test, expect } from '@playwright/test';\ntest.use({ viewport: { width: 1, height: 1 } });\ntest.describe.configure({ mode: 'serial' });\ntest('a', async ({ page, context }, testInfo) => { test.slow(); test.setTimeout(1000); await test.step('s', async () => {}); await context.route('**', (r) => r.continue()); testInfo.annotations.push({ type: 'issue', description: 'x' }); });\n"}, 'P'),
    ('c25 pw request params skip', {'e2e/a.spec.ts': "import { test } from '@playwright/test';\ntest('a', async ({ request }) => { await request.get('/x', { params: { skip: 0, only: 'a' } }); });\n"}, 'P'),
    ('c26 pw context.request.post skip payload', {'e2e/a.spec.ts': "import { test } from '@playwright/test';\ntest('a', async ({ context }) => { await context.request.post('/gql', { data: { skip: 10 } }); await context.addCookies([{ name: 'only', value: '1', url }]); });\n"}, 'P'),
    ('c27 concurrent/sequential/describe.each', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\ndescribe.each([1, 2])('n %i', (n) => { it.concurrent('a', async () => {}); it.sequential('b', () => {}); });\n"}, 'P'),
    ('c28 custom matcher expect().fails', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('a', () => { expect(check(input)).not.fails; });\n"}, 'P'),
    ('c29 title mentions it.skip', {'src/a.test.ts': 'import { it, test, describe, expect } from \'vitest\';\nit(\'lints: refuses it.skip and it.only\', () => { expect(lint("it.skip(\'x\')")).toHaveLength(1); });\n'}, 'P'),
    ('c30 title mentions test.failing', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('lints: refuses test.failing', () => {});\n"}, 'P'),
    ('c31 graphql @skip', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('q', () => { const q = gql`query { a @skip(if: $x) }`; expect(run(q, { skip: true })).toBeDefined(); });\n"}, 'P'),
    ('c32 node:test t.skip-like diagnostic', {'test/a.test.js': "const test = require('node:test');\ntest('a', (t) => { t.diagnostic('x'); t.mock.fn(); });\n"}, 'P'),
    ('c33 ava t.fail', {'test/a.test.js': "import test from 'ava';\ntest('a', (t) => { if (bad) t.fail('boom'); t.pass(); });\n"}, 'P'),
    ('c34 suite object benchmark', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nconst suite = new Benchmark.Suite(); suite.add('a', fn).on('complete', done).run({ async: true });\nit('a', () => {});\n"}, 'P'),
    ('c35 mock test runner object', {'src/a.test.ts': "import { it, test, describe, expect } from 'vitest';\nit('runner', () => { const test = makeRunner(); test.skip('x'); expect(test.results.skipped).toBe(1); });\n"}, 'R'),
    ('c36 cs CsvHelper [Ignore] in model', {'src/Models/Row.cs': 'using CsvHelper.Configuration.Attributes;\npublic class Row {\n    [Ignore]\n    public string Internal { get; set; }\n}\n', 'tests/UnitTests.cs': 'using Xunit;\npublic class UnitTests { [Fact] public void A() {} }\n'}, 'P'),
    ('c37 cs sqlite-net [Ignore] / AutoMapper', {'src/Models/Item.cs': 'public class Item {\n    [PrimaryKey] public int Id { get; set; }\n    [SQLite.Ignore] public string Temp { get; set; }\n}\n', 'tests/UnitTests.cs': 'using Xunit;\npublic class UnitTests { [Fact] public void A() {} }\n'}, 'P'),
    ('c38 cs collection expr enum Ignore', {'src/Policy.cs': 'public class P {\n    private static readonly NullValueHandling[] All = [NullValueHandling.Ignore, NullValueHandling.Include];\n}\n', 'tests/UnitTests.cs': 'using Xunit;\npublic class UnitTests { [Fact] public void A() {} }\n'}, 'P'),
    ('c39 cs linq Skip / props / enum / explicit op', {'tests/T.cs': 'using Xunit;\npublic enum Mode { Ignore, Explicit }\npublic class T {\n    public int Skip { get; set; }\n    public static explicit operator int(T t) => 1;\n    [Fact(DisplayName = "Skip = 5 pages")]\n    public void A() { var p = new Page { Skip = 10 }; var x = xs.Skip(5).ToList(); var m = Mode.Ignore; var o = opts[Mode.Ignore]; }\n    [TestCase(Mode.Ignore, ExpectedResult = 1)]\n    [Test(Description = "Explicit = no")]\n    public int B(Mode m) => 1;\n}\n'}, 'P'),
    ('c40 cs TestCase(Explicit == x) / JsonIgnore', {'tests/T.cs': 'using Xunit;\npublic class T {\n    [JsonIgnore] public int X { get; set; }\n    [IgnoreDataMember] public int Y { get; set; }\n    [Theory, InlineData(Mode.Explicit)]\n    public void A(Mode m) {}\n}\n'}, 'P'),
    ('c41 cs method arg collection expr', {'tests/T.cs': 'using Xunit;\npublic class T {\n    [Fact] public void A() { Check([Mode.Ignore]); var d = new Dictionary<string, Mode> { ["a"] = Mode.Ignore }; }\n}\n'}, 'P'),
]


@pytest.mark.parametrize("name, files, expected", CASES, ids=[c[0].split()[0] for c in CASES])
def test_switch_check_on_the_cases_of_the_third_review(tmp_path, name, files, expected):
    status, out = check(tmp_path, files)
    if expected == "R":
        assert status == 1 and "a test is never switched off" in out and "could not read" not in out, out
    elif expected == "A":
        assert status == 1, out
    else:
        assert status == 0, out


def test_switch_check_layer_a_reads_every_source_file_and_layer_b_only_test_files(tmp_path):
    files = {
        "src/lib.js": "export const page = (q) => q.skip(10); it.skip('not a test file');\n",       # layer B: not a test file
        "src/types.d.ts": "/** test.fixme('x') marks it */\nexport declare function fixme(): void;\n",  # declarations: no code
        "src/dist/x.test.ts": HONEST_TEST,                                                         # not an output folder
    }
    status, out = check(tmp_path, files)
    assert status == 0 and "1 test file(s), 1 other source file(s)" in out, out
    for where in ("src/helpers.ts", "scripts/x.mjs", "src/dist/helpers.ts", "src/coverage/x.ts", "packages/build/x.ts"):
        status, out = check(tmp_path, {where: "export const known = it.fails;\n"})
        assert status == 1 and f"{where}:1:" in out, (where, out)
        (tmp_path / where).unlink()
    # left out: node_modules and .git at any depth; output folders at the root and at a package's root only
    left_out = ["node_modules/x/a.test.js", "web/node_modules/x/a.test.js", ".git/hooks/x.test.js", "dist/a.test.js",
                "coverage/x.js", "web/dist/a.test.js", "api/bin/Debug/x.test.js", "api/obj/x.test.js"]
    status, out = check(tmp_path, {"web/package.json": "{}", "api/Api.csproj": "<Project />",
                                   **{f: "it.fails('x', () => {});\n" for f in left_out}})
    assert status == 0, out
    status, out = check(tmp_path, {"lib/dist/a.test.js": "it.fails('x', () => {});\n"})       # lib/ is no package
    assert status == 1 and "lib/dist/a.test.js:1:" in out, out


@pytest.mark.parametrize("where", ["src/math_test.ts", "src/test-math.js", "cypress/e2e/a.cy.ts", "spec/a.js",
                                   "vitest.setup.ts", "src/b.spec.mjs", "web/__tests__/x.tsx"])
def test_switch_check_layer_b_reads_each_test_naming_convention(tmp_path, where):
    status, out = check(tmp_path, {where: "it.only('a', () => {});\n"})
    assert status == 1 and f"{where}:1:" in out, out


def test_switch_check_fails_when_it_finds_no_test_file(tmp_path):
    status, out = check(tmp_path, {"src/a.ts": "export const a = 1;\n"})
    assert status == 1 and "no test file" in out, out


def test_switch_check_reads_csharp_only_in_a_test_project(tmp_path):
    model = {"src/Models/Row.cs": "public class Row {\n    [Ignore]\n    public string X { get; set; }\n}\n",
             "tests/A.test.ts": HONEST_TEST}
    assert check(tmp_path, model)[0] == 0
    skipped = "public class T {\n    [Fact(Skip = \"x\")]\n    public void A() {}\n}\n"
    status, out = check(tmp_path, {"tests/Api.Tests/Api.Tests.csproj": '<Project><ItemGroup><PackageReference Include="xunit" Version="2" /></ItemGroup></Project>',
                                   "tests/Api.Tests/Orders/T.cs": skipped})
    assert status == 1 and "tests/Api.Tests/Orders/T.cs:2:" in out, out
    status, out = check(tmp_path, {"tests/Api.Tests/Orders/T.cs": "using NUnit.Framework;\n" + skipped,
                                   "tests/Api.Tests/Api.Tests.csproj": "<Project />"})
    assert status == 1 and "tests/Api.Tests/Orders/T.cs:3:" in out, out


ALLOWED = "ci/switch-allowed.txt"


def test_switch_check_allows_a_refusal_named_in_the_allow_list_and_fails_on_a_stale_entry(tmp_path):
    files = {"src/a.test.ts": "import { it, expect } from 'vitest';\nit('rejects', () => {\n  expect(validation.fails()).toBe(true);\n});\n"}
    status, out = check(tmp_path, files)
    assert status == 1 and "src/a.test.ts:3:" in out, out
    entry = "src/a.test.ts\texpect(validation.fails()).toBe(true);\n"
    status, out = check(tmp_path, {ALLOWED: "# reviewed false refusals\n\n" + entry})
    assert status == 0 and "src/a.test.ts:3:" in out and "allowed by ci/switch-allowed.txt" in out, out
    # another file with the same line is not allowed by it
    status, out = check(tmp_path, {"src/b.test.ts": files["src/a.test.ts"]})
    assert status == 1 and "src/b.test.ts:3:" in out, out
    (tmp_path / "src/b.test.ts").unlink()
    # an entry that matches nothing fails the check
    status, out = check(tmp_path, {ALLOWED: entry + "src/a.test.ts\tit.skip('gone', () => {});\n"})
    assert status == 1 and "matches nothing" in out and "it.skip('gone'" in out, out
    status, out = check(tmp_path, {ALLOWED: "src/a.test.ts expect(validation.fails()).toBe(true);\n"})   # no tab
    assert status == 1 and "switch-allowed.txt:1:" in out, out


def test_switch_check_the_remaining_honest_refusals_are_handled_by_an_entry(tmp_path):
    lines = {"c01": "it('rejects', () => { const v = new Validator(data, rules); expect(v.fails()).toBe(true); });",
             "c15": "it('reports', async () => { const context = { fail: vi.fn(), succeed: vi.fn() }; await handler(evt, context); context.fail(new Error('x')); });",
             "c35": "it('runner', () => { const test = makeRunner(); test.skip('x'); expect(test.results.skipped).toBe(1); });"}
    for key, line in lines.items():
        files = {"src/a.test.ts": "import { it, test, describe, expect } from 'vitest';\n" + line + "\n"}
        assert check(tmp_path, files)[0] == 1, key
        status, out = check(tmp_path, {ALLOWED: f"src/a.test.ts\t{line}\n"})
        assert status == 0 and "allowed by" in out, (key, out)
        (tmp_path / ALLOWED).unlink()


def test_switch_check_the_shipped_allow_list_is_empty():
    shipped = (SCRIPT.parent / "switch-allowed.txt").read_text()
    assert shipped.strip() and all(not l.strip() or l.startswith("#") for l in shipped.splitlines())
