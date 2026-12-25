import { defineConfig } from '@playwright/test';

// Design captures and checks; not part of `pnpm test:e2e`. From apps/spot64-web, with
// Stockfish on PATH:
//   SCREENS_SET=<name> pnpm exec playwright test -c tests/design/playwright.config.ts
// writes whole-page pictures and measurements.json to docs/design/screens/<name>/;
//   pnpm exec playwright test -c tests/design/playwright.config.ts [--project layout]
// runs the access checks (access.ts) and the UI standard's layout checks (layout.ts). CI runs all three
// (scripts/check.sh ui and ui-access). still.ts runs with the layout checks.
// Each run uses a real server with a fresh database in the system temporary folder.
const port = Number(process.env.SCREENS_PORT ?? 8064);
const desktop = { width: 1440, height: 900 };
const phone = { width: 390, height: 844 };
const photos = Boolean(process.env.SCREENS_SET);
// GitHub cancels a CI job at 30 minutes and keeps no log of it, so a stalled run must end first;
// stalled.ts then names the test. The UI access job (UI_PROJECTS) makes two runs, which take up to
// 13 minutes together, and the other jobs make one. A local run may cover every project: no limit.
const limitMinutes = process.env.GITHUB_ACTIONS ? (process.env.UI_PROJECTS ? 12 : 24) : 0;

export default defineConfig({
  testDir: '.',
  workers: 1,
  timeout: 120_000,
  globalTimeout: limitMinutes * 60_000,
  reporter: [['list'], ['./stalled.ts']],
  outputDir: '../../test-results/design',
  use: {
    baseURL: `http://127.0.0.1:${port}`,
    serviceWorkers: 'block',
    actionTimeout: 20_000,
  },
  projects: [
    ...(['light', 'dark'] as const).flatMap(colorScheme => [
      { name: `${colorScheme}-desktop`, testMatch: photos ? 'screens.ts' : 'access.ts', use: { colorScheme, viewport: desktop } },
      { name: `${colorScheme}-phone`, testMatch: photos ? 'screens.ts' : ['access.ts', 'examples.ts'], use: { colorScheme, viewport: phone, hasTouch: true } },
    ]),
    // Each check opens its own window per size (layout.ts), so one project covers desktop, wide and phone sizes.
    ...(photos ? [] : [{ name: 'layout', testMatch: ['layout.ts', 'still.ts'], use: { colorScheme: 'light' as const, viewport: desktop } }]),
  ],
  webServer: {
    command: `bash serve.sh ${port}`,
    cwd: import.meta.dirname,
    url: `http://127.0.0.1:${port}/health`,
    timeout: 240_000,
    gracefulShutdown: { signal: 'SIGTERM', timeout: 10_000 },
    reuseExistingServer: false,
  },
});
