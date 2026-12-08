import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test, type BrowserContext, type Page } from '@playwright/test';
import { seed, signIn } from '../design/seed';
import { settle } from '../design/photo';
import { movePiece } from '../e2e/board';

const referenceGame = resolve(import.meta.dirname, '../../../../tests/fixtures/reference_amateur_game.pgn');

// No remote browser requests, even if a contributor clicks an external link.
// Local application requests are never mocked or rewritten.
async function localOnly(context: BrowserContext, baseURL: string, external: string[]): Promise<void> {
  await context.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin === baseURL) return route.continue();
    external.push(url.origin);
    return route.abort();
  });
}

test('offline demo', async ({ page, browser, request, baseURL }, info) => {
  const data = await seed(request);
  const external: string[] = [];
  await localOnly(page.context(), baseURL!, external);
  const emptyContext = await browser.newContext({ baseURL, serviceWorkers: 'block', viewport: { width: 390, height: 844 } });
  try {
    const empty = await emptyContext.newPage();
    await localOnly(emptyContext, baseURL!, external);
    await signIn(page, data.player);
    await signIn(empty, data.fresh);
    await page.goto('/games');
    await expect(page.getByRole('main').getByText(/Reference Player/).first()).toBeVisible();
    await empty.goto('/games');
    await expect(empty.getByRole('main').getByText('No games yet')).toBeVisible();

    if (process.env.DEMO_EXPLORE === '1') {
      // Both windows belong to disposable, independent browser contexts.
      // Resume in Playwright Inspector to close them and stop the server.
      await page.bringToFront();
      console.log('Demo ready: explore Anna and New player in the two browser windows. Resume in Inspector when done.');
      test.setTimeout(0);
      await page.pause();
      return;
    }

    const photograph = async (target: Page, name: string) => {
      await target.evaluate(() => window.scrollTo(0, 0));
      await settle(target);
      expect(await target.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBe(0);
      await target.screenshot({ path: info.outputPath(`${name}.png`), fullPage: true, animations: 'disabled' });
    };
    await photograph(empty, 'empty-games-phone');

    await page.goto(`/games/${data.games[0]}/analysis?ply=20`);
    await expect(page.getByRole('heading', { name: 'Key moments', exact: true })).toBeVisible({ timeout: 60_000 });
    await page.locator('main [aria-expanded="false"]').filter({ hasText: /retry/i }).first().click();
    await expect(page.getByRole('region', { name: /Retry key moment/ })).toBeVisible();
    await photograph(page, 'review-retry');

    await page.goto('/analysis');
    const explain = page.getByRole('main').getByRole('button', { name: /Explain/ });
    await expect(explain).toBeEnabled({ timeout: 60_000 });
    const moveEntry = page.getByRole('main').getByRole('textbox', { name: /Move/ }).first();
    await moveEntry.fill('e4');
    await moveEntry.press('Enter');
    await expect(page.getByText(/^After 1\. e4\./).first()).toBeAttached();
    await expect(explain).toBeEnabled({ timeout: 60_000 });
    await photograph(page, 'analysis');

    await page.goto('/training');
    await expect(page.getByRole('main').getByText(/Lesson 1 of/).first()).toBeVisible({ timeout: 60_000 });
    await page.getByTestId('request-hint-button').click();
    await expect(page.getByTestId('lesson-hint')).toBeVisible();
    await photograph(page, 'training-hint');

    await page.goto('/play');
    await page.getByTestId('bot-level-select').selectOption('1');
    await page.getByTestId('player-color-select').selectOption('white');
    await expect(page.getByTestId('start-btn')).toBeEnabled();
    await page.getByTestId('start-btn').click();
    const board = page.getByTestId('chessground-board');
    await expect(board).toBeVisible();
    await movePiece(page, board, 'e2', 'e4');
    await expect(page.getByText(/Black played .* White to move/).first()).toBeAttached({ timeout: 30_000 });
    await photograph(page, 'play');

    await page.goto('/import');
    await page.getByTestId('pgn-textarea').fill(readFileSync(referenceGame, 'utf8'));
    await page.getByLabel('Your side').selectOption('white');
    const rejected = page.waitForResponse(response => response.url().endsWith('/v1/games') && response.request().method() === 'POST');
    await page.getByTestId('import-btn').click();
    expect((await rejected).status()).toBe(409);
    await expect(page.getByTestId('import-error')).toBeVisible();
    await photograph(page, 'duplicate-import-error');
    expect(external).toEqual([]);
  } finally {
    await emptyContext.close();
  }
});
