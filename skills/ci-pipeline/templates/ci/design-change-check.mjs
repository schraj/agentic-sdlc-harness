#!/usr/bin/env node
// After the operator's approval of the design, every commit that changes docs/system-design.md or a decision record
// must be named in an entry of docs/design-changes.md at the pull request's head (the brief, stage 9.5): the entry's
// heading names the commit by its short id (7 characters), and the entry has a line `- **Sections changed:** …` that
// names at least one section (`§10`, `section 10`, `10.2`, `10 ("title")`) or statement (`A12`) or decision record (`DR-07`). There
// is no exemption: a commit that changes the design is a design change.
// With REQUIRE_CLASSES=on (from the end of the part review), every entry must also have a reviewer's class, given by
// the reviewer and not by the entry's author: its line `- **Reviewer's class:** `same|stronger|weaker` (…, PR #<n>
// review <id>…)` cites a pull-request review in this repository (GITHUB_REPOSITORY), and GitHub must show that:
//   - the review is written by a login in REVIEWER_LOGINS (never AGENT_LOGINS);
//   - the review is on the pull request that made the change: the entry's heading names at least one commit, and every
//     commit it names is a commit of that pull request (so a new change cannot borrow an old review by also naming
//     one of its commits);
//   - the review states the class as a class, not in passing prose. A review that uses the form
//     `Design-change entry <n>: <class>` must state it so for this entry's number <n>; an older review must state it
//     as `class: <class>`, `classed <class>` or `Design change <n> (…): <class>` (CLASS_STATED below).
// A class of `pending`, no citation, or a review that cannot be read or does not hold fails.
// What it cannot tell: an older review that classes several entries of its pull request differently, without
// numbering them, lets the author of such an entry pick any of the classes that review gives. This is limited to
// entries whose commits all belong to such an older pull request; a new change cannot reach an old review. Reviews
// from now on number each class (`Design-change entry <n>: <class> — …`), which the check matches by number.
//   GH_TOKEN=… GITHUB_REPOSITORY=owner/repo REVIEWER_LOGINS=login[,login] REQUIRE_CLASSES=on \
//     node ci/design-change-check.mjs --base <sha> --head <sha>
// GH_API_FIXTURE=<file.json> answers the GitHub API from a file ({ "<api path>": <response>, … }); the tests use it.
// Where the design lives, when not at the brief's paths (env): DESIGN_PATHS (comma-separated files and folders; default
// docs/system-design.md,docs/decisions) and DESIGN_LOG (default docs/design-changes.md).
import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const arg = (n, d) => { const i = process.argv.indexOf(n); return i >= 0 ? process.argv[i + 1] : d; };
const base = arg('--base'), head = arg('--head', 'HEAD');
if (!base) { console.error('usage: design-change-check.mjs --base <sha> --head <sha>'); process.exit(2); }
const git = (...a) => execFileSync('git', a, { encoding: 'utf8' });
const paths = (process.env.DESIGN_PATHS ?? '').split(',').map((s) => s.trim()).filter(Boolean);
const DESIGN = paths.length ? paths : ['docs/system-design.md', 'docs/decisions'];
const DESIGN_LOG = (process.env.DESIGN_LOG ?? '').trim() || 'docs/design-changes.md';

// A merge commit is not a design change of its own only when every design file it changes is what git's own
// three-way merge makes of the two lines, with nothing written or dropped by hand. With B the merge base of its two
// parents P1 and P2 and M the result, that is: M equals P2 while P1 equals B, or M equals P1 while P2 equals B, or all
// three agree, or M is byte for byte the output of `git merge-file` on P1, B and P2 with no conflict. The last case
// covers a line brought up to date when both lines changed different parts of one file, and a line that already
// holds the other's change under another commit (the base branch squashed a pull request this line was built on).
// Such a merge only brings in changes made, and logged, on their own lines. Any other merge (a conflict resolved by
// hand, a side's change dropped as `-s ours` does, wording added in the merge commit, more than two parents) changes
// the design itself and needs its own entry.
const blob = (rev, file) => { try { return git('rev-parse', `${rev}:${file}`).trim(); } catch { return null; } };
/** Whether blob `m` is exactly git's automatic merge of blobs `x` and `y` over `base`, made without a conflict. */
function isCleanMerge(m, x, y, base) {
  if (!m || !x || !y || !base) return false;               // a file added or removed on one side is not judged here
  const dir = mkdtempSync(join(tmpdir(), 'design-merge-'));
  try {
    const file = (name, oid) => { const f = join(dir, name); writeFileSync(f, execFileSync('git', ['cat-file', 'blob', oid])); return f; };
    const merged = execFileSync('git', ['merge-file', '-p', file('ours', x), file('base', base), file('theirs', y)], { stdio: ['ignore', 'pipe', 'ignore'] });
    return merged.equals(execFileSync('git', ['cat-file', 'blob', m]));
  } catch { return false; }                                 // a conflict (exit above 0), or a file git will not merge
  finally { rmSync(dir, { recursive: true, force: true }); }
}
function onlyBringsIn(sha) {
  const parents = git('log', '-1', '--format=%P', sha).trim().split(' ').filter(Boolean);
  if (parents.length !== 2) return false;
  const [p1, p2] = parents;
  const b = git('merge-base', p1, p2).trim();
  const files = new Set([p1, p2, b].flatMap((r) => git('diff', '--name-only', r, sha, '--', ...DESIGN).split('\n').filter(Boolean)));
  return [...files].every((f) => {
    const [m, x, y, base] = [blob(sha, f), blob(p1, f), blob(p2, f), blob(b, f)];
    return (m === y && x === base) || (m === x && y === base) || (m === x && x === y) || isCleanMerge(m, x, y, base);
  });
}
// git log with a path hides a merge that matches its first parent there (a side's change dropped), so every merge in
// the range is examined as well.
const pathCommits = git('log', '--format=%H', `${base}..${head}`, '--', ...DESIGN).split('\n').filter(Boolean);
const merges = git('log', '--merges', '--format=%H', `${base}..${head}`).split('\n').filter(Boolean);
const commits = [...new Set([...pathCommits, ...merges])].filter((sha) => !onlyBringsIn(sha));
const log = existsSync(DESIGN_LOG) ? readFileSync(DESIGN_LOG, 'utf8') : '';
const entries = log.split(/^## /m).slice(1);
// A section is named as `§10`, `section 10`, `10.2`, or `10 ("its title")`; a statement as `A12`; a record as `DR-07`.
// A bare number is not enough ("a few, maybe 3 lines" names nothing).
const NAMES_A_PART = /(§\s*\d+|\bsections?\s+\d+|\b\d{1,2}(\.\d+)+\b|\b\d{1,2}\s+\(["“]|\bA\d+\b|\bDR-\d+\b)/;
// The GitHub API, or the fixture file that stands in for it in the tests: [response, error].
// A list answer is read page by page (`paginate`) and flattened.
function ghApi(p, { paginate = false } = {}) {
  if (process.env.GH_API_FIXTURE) {
    const all = JSON.parse(readFileSync(process.env.GH_API_FIXTURE, 'utf8'));
    return Object.hasOwn(all, p) ? [all[p], ''] : [null, 'HTTP 404: Not Found (fixture)'];
  }
  const args = paginate ? ['api', '--paginate', '--slurp', p] : ['api', p];
  try {
    const out = JSON.parse(execFileSync('gh', args, { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'], maxBuffer: 64 << 20 }));
    return [paginate ? out.flat() : out, ''];
  } catch (e) { return [null, String(e.stderr ?? e).trim().split('\n')[0]]; }
}
const CLASSES = '(same|stronger|weaker)';
// The numbered form reviews use from now on: `Design-change entry <n>: <class>`.
const CLASS_NUMBERED = new RegExp(`design[- ]change entry (\\d+):\\s*\`?${CLASSES}\\b`, 'gi');
// The forms of the older reviews: `class: same`, `Class: \`stronger\``, `is classed \`same\``,
// `Design change 2 (…): \`same\``. A class word in prose ("the same text") is not a class statement.
const CLASS_STATED = new RegExp(`(?:class(?:ed)?\\W{0,6}|design[- ]change[^\\n]{0,120}?\\):\\s*)\`?${CLASSES}\\b`, 'gi');
/** Whether a review body states class `cls` for entry number `n`. */
function statesClass(body, n, cls) {
  const numbered = [...body.matchAll(CLASS_NUMBERED)];
  if (numbered.length) return numbered.some((m) => m[1] === String(n) && m[2].toLowerCase() === cls);
  return [...body.matchAll(CLASS_STATED)].some((m) => m[1].toLowerCase() === cls);
}
// The reviewer's class line of an entry, with its continuation lines joined (null when it has none).
function classLine(entry) {
  const lines = entry.split('\n');
  const i = lines.findIndex((l) => l.startsWith("- **Reviewer's class:**"));
  if (i < 0) return null;
  let text = lines[i];
  for (let j = i + 1; j < lines.length && /^\s+\S/.test(lines[j]); j++) text += ` ${lines[j].trim()}`;
  return text;
}
// Why each entry's class is not the reviewer's, one line per entry that fails.
function classProblems(all, { repo, reviewers }) {
  if (!/^[\w.-]+\/[\w.-]+$/.test(repo)) return ['GITHUB_REPOSITORY is not set to owner/repository; no review can be looked up'];
  if (!reviewers.length) return ['REVIEWER_LOGINS is empty; no class can be accepted'];
  const reviews = new Map();
  const out = [];
  for (const e of all) {
    const title = e.split('\n')[0];
    const number = title.match(/^(\d+)\./)?.[1];
    const shas = [...title.matchAll(/`([0-9a-f]{7,40})`/g)].map((m) => m[1]);
    const line = classLine(e);
    const cls = line?.match(/^- \*\*Reviewer's class:\*\*\s*`(same|stronger|weaker)`/)?.[1];
    if (!cls) { out.push(`${title}: no class \`same\`, \`stronger\` or \`weaker\` (${line ? line.slice(0, 80) : 'no class line'})`); continue; }
    const cite = line.match(/\bPR #(\d+) review (\d+)\b/);
    if (!cite) { out.push(`${title}: the class cites no review ("PR #<n> review <id>")`); continue; }
    const p = `repos/${repo}/pulls/${cite[1]}/reviews/${cite[2]}`;
    if (!reviews.has(p)) reviews.set(p, ghApi(p));
    const [review, err] = reviews.get(p);
    if (!review) { out.push(`${title}: PR #${cite[1]} review ${cite[2]} could not be read in ${repo} (${err})`); continue; }
    const who = review.user?.login;
    if (!reviewers.includes(who)) { out.push(`${title}: PR #${cite[1]} review ${cite[2]} is by ${who}, not by ${reviewers.join(' or ')}`); continue; }
    if (!shas.length) { out.push(`${title}: the heading names no commit, so the cited review cannot be tied to this change`); continue; }
    const [commits, cerr] = ghApi(`repos/${repo}/pulls/${cite[1]}/commits?per_page=100`, { paginate: true });
    if (!commits) { out.push(`${title}: the commits of PR #${cite[1]} could not be read (${cerr})`); continue; }
    const outside = shas.filter((s) => !commits.some((c) => String(c.sha ?? '').startsWith(s)));
    if (outside.length) {
      out.push(`${title}: PR #${cite[1]} is not the pull request of this change: ${outside.join(', ')} named in the heading is not one of its commits`);
      continue;
    }
    if (!statesClass(review.body ?? '', number, cls)) out.push(`${title}: PR #${cite[1]} review ${cite[2]} does not state the class \`${cls}\` for entry ${number}`);
  }
  return out;
}
const missing = [];
for (const sha of commits) {
  const msg = git('log', '-1', '--format=%B', sha);
  const short = sha.slice(0, 7);
  const entry = entries.find((e) => e.split('\n')[0].includes(short));
  if (!entry) { missing.push(`${short} ${msg.split('\n')[0]}: no entry's heading names it`); continue; }
  const changed = entry.match(/^- \*\*Sections changed:\*\*(.*)$/m);
  if (!changed || !NAMES_A_PART.test(changed[1])) missing.push(`${short} ${msg.split('\n')[0]}: its entry ("${entry.split('\n')[0]}") names no section, statement or decision record changed`);
}
let failed = false;
if (missing.length) {
  failed = true;
  console.error('design-changes: these commits change the design and are not logged as the brief asks:');
  for (const m of missing) console.error(`  ${m}`);
}
if ((process.env.REQUIRE_CLASSES ?? '') === 'on') {
  const bad = classProblems(entries, {
    repo: process.env.GITHUB_REPOSITORY ?? '',
    reviewers: (process.env.REVIEWER_LOGINS ?? '').split(',').map((s) => s.trim()).filter(Boolean),
  });
  if (bad.length) {
    failed = true;
    console.error("design-changes: entries without a reviewer's class shown on GitHub:");
    for (const b of bad) console.error(`  ${b}`);
  }
}
console.error(failed ? 'design-changes: FAILED' : `design-changes: ${commits.length} design commit(s), each logged with the part it changes`);
process.exit(failed ? 1 : 0);
