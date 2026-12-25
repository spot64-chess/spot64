import { chromium, expect } from '@playwright/test';
import { mkdir, writeFile } from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Run against scripts/run.sh on a disposable database seeded with the documented
// legal opening-line puzzle fixture. No API interception or test-only move hooks.
const origin = process.env.SPOT64_EVIDENCE_ORIGIN ?? 'http://127.0.0.1:5173';
const directory = process.env.SPOT64_EVIDENCE_DIR
  ? path.resolve(process.env.SPOT64_EVIDENCE_DIR)
  : fileURLToPath(new URL('../artifacts/live-evidence/', import.meta.url));
await mkdir(directory, { recursive: true });
const browser = await chromium.launch({ headless: true });
const observations = [];
try {
  for (const width of [1440, 1024, 768, 390]) {
    for (const appearance of ['light', 'dark']) {
      const context = await browser.newContext({ viewport: { width, height: 1000 }, colorScheme: appearance, reducedMotion: 'reduce' });
      const page = await context.newPage();
      page.setDefaultTimeout(60000);
      const foreignHosts = new Set();
      page.on('request', request => {
        if (new URL(request.url()).host !== new URL(origin).host) foreignHosts.add(new URL(request.url()).host);
      });
      const state = { width, appearance, screens: [], foreignHosts: [] };
      async function capture(name) {
        await expect(page.getByRole('status').filter({ hasText: /\bLoading\b/i })).toHaveCount(0);
        await expect(page.getByRole('alert')).toHaveCount(0);
        await page.evaluate(() => document.fonts.ready);
        await page.evaluate(() => window.scrollTo(0, 0));
        const layout = await page.evaluate(() => {
          const main = document.querySelector('main');
          return { viewport: innerWidth, document: document.documentElement.scrollWidth, main: main.scrollWidth, available: main.clientWidth };
        });
        expect(layout.document, `${name}: document width`).toBeLessThanOrEqual(layout.viewport);
        expect(layout.main, `${name}: main width`).toBeLessThanOrEqual(layout.available);
        await page.screenshot({ path: path.join(directory, `${name}-${width}-${appearance}.png`), fullPage: true });
        state.screens.push({ name, layout });
      }
      await page.goto(origin);
      state.bundledFontsLoaded = await page.evaluate(async () => Promise.all(['--sans', '--mono'].map(async token => {
        const family = getComputedStyle(document.documentElement).getPropertyValue(token).split(',')[0].trim();
        const faces = await document.fonts.load(`16px ${family}`);
        return faces.length > 0 && faces.every(face => face.status === 'loaded');
      })));
      expect(state.bundledFontsLoaded).toEqual([true, true]);
      await expect(page.getByRole('button', { name: 'Start game' })).toBeEnabled();
      await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Today', exact: true }).click();
      await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible();
      await expect(page.getByRole('heading', { name: 'Your puzzle practice', exact: true })).toBeVisible();
      state.playerCreated = true;
      await capture('today');
      await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Settings', exact: true }).click();
      await page.getByRole('radio', { name: appearance === 'light' ? 'Light' : 'Dark', exact: true }).check();
      await expect(page.locator('html')).toHaveAttribute('data-appearance', appearance);
      await page.reload();
      await expect(page.locator('html')).toHaveAttribute('data-appearance', appearance);
      state.appearancePersisted = true;
      await capture('settings');
      await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Play', exact: true }).click();
      await expect(page.getByTestId('start-btn')).toBeEnabled();
      await page.getByText('More options', { exact: true }).click();
      await page.getByTestId('coach-mode-toggle').uncheck();
      await page.getByTestId('start-btn').click();
      await expect(page.getByTestId('chessground-board')).toBeVisible();
      const move = page.getByRole('textbox', { name: 'Move (UCI or SAN)', exact: true });
      await expect(move).toBeEnabled();
      await move.fill('e2e4');
      await page.getByRole('button', { name: 'Make move', exact: true }).click();
      await expect(page.getByTestId('chessground-board-san-move-list')).toContainText('e4');
      await expect(page.getByTestId('chessground-board-san-move-list').locator('li')).toHaveCount(2);
      await expect(page.getByRole('button', { name: 'Hint', exact: true })).toBeEnabled();
      await page.getByRole('button', { name: 'Hint', exact: true }).click();
      await expect(page.getByRole('button', { name: 'Close hints', exact: true })).toBeVisible();
      await expect(page.getByRole('region', { name: 'Hint details', exact: true })).toBeVisible();
      state.botReplyAndHint = true;
      await capture('play');
      await page.getByRole('button', { name: 'Close hints', exact: true }).click();
      await page.getByRole('button', { name: 'Resign', exact: true }).click();
      await page.getByRole('button', { name: 'Resign game', exact: true }).click();
      await expect(page.getByTestId('game-result')).toBeVisible();
      await page.getByRole('link', { name: 'Review this game', exact: true }).click();
      await expect(page.getByTestId('review-board')).toBeVisible();
      if (await page.getByTestId('start-analysis').isVisible()) await page.getByTestId('start-analysis').click();
      await expect(page.getByTestId('review-accuracy')).toHaveText(/^Accuracy\s*\d+(?:\.\d+)?%$/, { timeout: 120000 });
      await page.getByTestId('review-move-2').click();
      state.reviewedGame = true;
      await capture('review');
      await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Puzzles', exact: true }).click();
      await page.getByRole('button', { name: 'Start daily', exact: true }).click();
      await expect(page.getByTestId('puzzle-board')).toBeVisible();
      await capture('puzzles');
      const puzzleMove = page.getByRole('textbox', { name: 'Move (UCI or SAN)', exact: true });
      for (const continuation of ['e7e5', 'b8c6']) {
        await expect(puzzleMove).toBeEnabled();
        await puzzleMove.fill(continuation);
        await page.getByRole('button', { name: 'Make move', exact: true }).click();
        await expect(puzzleMove).toHaveValue('');
      }
      await expect(page.getByRole('heading', { name: 'Puzzle solved', exact: true })).toBeVisible();
      state.puzzleSolved = true;
      await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Today', exact: true }).click();
      await page.getByRole('link', { name: 'Your progress', exact: true }).click();
      await expect(page.getByTestId('profile-screen')).toBeVisible();
      await capture('profile');
      state.foreignHosts = [...foreignHosts];
      expect(state.foreignHosts).toEqual([]);
      observations.push(state);
      await writeFile(path.join(directory, 'observations.json'), JSON.stringify(observations, null, 2));
      await context.close();
    }
  }
} finally {
  await browser.close();
}
console.log(JSON.stringify({ combinations: observations.length, screenshots: observations.reduce((sum, row) => sum + row.screens.length, 0), directory }));
