import type { Page } from '@playwright/test';

export type Account = { username: string; password?: string; passwordEnv?: string };

/**
 * Domain actions and readers shared by every target. Add what the specs need and implement it in every
 * driver. Drivers navigate, fill in and read; they never assert, and never translate one target's values
 * into another's.
 */
export interface Driver {
  loginAs(role: string): Promise<void>;
  // e.g. listOpenOrders(): Promise<{ number: string; placed: string }[]>;
  // Setup actions (see the reference) start with `given`, e.g. givenOrder(o: { status: string }): Promise<void>;
}

export type DriverClass = new (page: Page, accounts: Record<string, Account>) => Driver;

export function password(a: Account): string {
  const p = a.password ?? (a.passwordEnv ? process.env[a.passwordEnv] : undefined);
  if (p === undefined) throw new Error(`no password for ${a.username}: set ${a.passwordEnv ?? 'password'}`);
  return p;
}
