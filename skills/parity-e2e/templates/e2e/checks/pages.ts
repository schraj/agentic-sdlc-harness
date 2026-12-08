import type { Page } from '@playwright/test';
import type { Driver } from '../drivers/driver';

/**
 * Every page of the build scope, for the accessibility scan (accessibility.spec.ts). Add a page here in the pull
 * request that builds it. A page that shows different content in different states (an empty list, a form with
 * errors, a dialog open) is listed once per state, with `open` bringing it to that state.
 */
export type ScannedPage = {
  name: string;                                          // unique; it is the test's title
  path?: string;                                         // where to go, when a plain visit shows the page
  as?: string;                                           // the role to sign in as first (driver.loginAs)
  open?: (page: Page, driver: Driver) => Promise<void>;  // instead of `path`, when getting there takes steps
};

export const pages: ScannedPage[] = [
  // { name: 'sign-in', path: '/sign-in' },
  // { name: 'order list, signed in', path: '/orders', as: 'customer' },
];
