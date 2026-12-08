import { defineConfig } from '@playwright/test';
import { readFileSync } from 'fs';

// Checks of the new application alone (e2e/checks/): they are not part of the comparison with the baseline, so they
// have their own configuration and write no report the comparison reads. Run: npx playwright test -c playwright.checks.config.ts
const cfg = JSON.parse(readFileSync('e2e/targets.json', 'utf8'));
const name = process.env.E2E_CHECKS_TARGET || 'new';
const t = cfg.targets[name];
if (!t) throw new Error(`no target "${name}" in e2e/targets.json (set E2E_CHECKS_TARGET)`);

export default defineConfig({
  testDir: 'e2e/checks',
  workers: 1,
  retries: 0,
  timeout: 60_000,
  use: { trace: 'retain-on-failure', screenshot: 'only-on-failure' },
  projects: [{
    name,
    use: { baseURL: (t.baseURLEnv && process.env[t.baseURLEnv]) || t.baseURL, ignoreHTTPSErrors: !!t.ignoreHTTPSErrors },
    metadata: { driver: t.driver ?? name, accounts: t.accounts ?? {} },
  }],
});
