import AxeBuilder from '@axe-core/playwright';
import { test, expect } from '../fixtures';
import { pages } from './pages';

// The accessibility floor: no page of the build scope has a WCAG 2.1 A or AA violation that an automated scan can
// find. A scan finds only part of what the standard asks (it cannot judge whether a label makes sense or whether the
// keyboard order is usable); those are held by their own quality requirements.
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];

test('the scan has pages to scan', () => {
  expect(pages.length, 'e2e/checks/pages.ts lists no page: add every page of the build scope').toBeGreaterThan(0);
  expect(new Set(pages.map((p) => p.name)).size, 'two pages in e2e/checks/pages.ts share a name').toBe(pages.length);
});

for (const p of pages) {
  test(`accessibility: ${p.name}`, async ({ page, driver }) => {
    if (p.as) await driver.loginAs(p.as);
    if (p.open) await p.open(page, driver);
    else if (p.path) await page.goto(p.path);
    else throw new Error(`${p.name}: give a path or an open function`);
    const result = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    const found = result.violations.map(
      (v) => `${v.id}: ${v.help} (${v.nodes.length} element(s); first: ${v.nodes[0]?.target.join(' ')})`,
    );
    expect(found, `WCAG 2.1 AA violations on ${p.name}`).toEqual([]);
  });
}
