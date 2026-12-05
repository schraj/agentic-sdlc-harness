import { test as base, expect } from '@playwright/test';
import type { Account, Driver } from './drivers/driver';
import { drivers } from './drivers';

// `driver` is the current target's implementation of the shared Driver interface.
export const test = base.extend<{ driver: Driver }>({
  driver: async ({ page }, use, testInfo) => {
    const meta = testInfo.project.metadata as { driver: string; accounts: Record<string, Account> };
    const Impl = drivers[meta.driver];
    if (!Impl) throw new Error(`no driver "${meta.driver}" in e2e/drivers/index.ts`);
    await use(new Impl(page, meta.accounts));
  },
});
export { expect };

let n = 0;
/**
 * A name no other test, worker, shard or run uses, for data a test creates. The random part matters: the time and a
 * counter alone repeat across workers and shards started in the same millisecond.
 */
export const uniq = (prefix: string) =>
  `${prefix}-${Date.now().toString(36)}${(n++).toString(36)}${Math.random().toString(36).slice(2, 7)}`;
