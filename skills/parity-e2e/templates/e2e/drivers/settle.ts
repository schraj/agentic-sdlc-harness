import type { Page } from '@playwright/test';

/**
 * The one wait every driver of a target uses after an action: wait for the page, not for the clock. It returns when
 * the page has loaded, no request is in flight, the page has drawn a frame (so a request a response leads to has
 * started), and a short quiet window has passed with nothing new. Keep one copy here; a fixed quiet period copied into
 * each driver is the cost that grows with every test.
 */
export const QUIET_MS = 100;
const TICK_MS = 25;

/** Lets the page run one frame and the tasks it queues (bounded: a page that draws no frame answers after 100 ms). */
async function nextFrame(page: Page) {
  await page.evaluate(() => new Promise<void>((done) => {
    requestAnimationFrame(() => setTimeout(done, 0));
    setTimeout(done, 100);
  })).catch(() => { /* a navigation replaced the document: the loop below sees its requests */ });
}

/** Waits until `page` is settled; `inFlight()` is the number of its requests not yet finished or failed. */
export async function settle(page: Page, inFlight: () => number) {
  await page.waitForLoadState('load');
  for (let quiet = 0; quiet < QUIET_MS / TICK_MS;) {
    await page.waitForTimeout(TICK_MS);
    if (inFlight() > 0) { quiet = 0; continue; }
    if (quiet === 0) await nextFrame(page);
    quiet = inFlight() <= 0 ? quiet + 1 : 0;
  }
  await page.waitForLoadState('load');
}

/** As settle, counting only the requests `page` starts from now on (for drivers that do not watch the page all along). */
export async function settleFromNow(page: Page) {
  let pending = 0;
  const up = () => { pending++; }, down = () => { pending--; };
  page.on('request', up); page.on('requestfinished', down); page.on('requestfailed', down);
  try {
    await settle(page, () => pending);
  } finally { page.off('request', up); page.off('requestfinished', down); page.off('requestfailed', down); }
}
