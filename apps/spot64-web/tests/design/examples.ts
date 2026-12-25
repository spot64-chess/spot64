/* One example plays per page (#206). Retry shares the review board; its examples remain reachable after the answer.
   Only the playing example gives the page room for the fixed bar. Real server, real clicks; phone projects only.
     pnpm exec playwright test -c tests/design/playwright.config.ts examples.ts --project light-phone */
import { expect, test as base, type Locator, type Page } from '@playwright/test';
import { seed, signIn, type Seed } from './seed';
import { boardTool } from '../e2e/game-analysis';

const test = base.extend<object, { data: Seed }>({
  data: [async ({ playwright }, use, info) => {
    const request = await playwright.request.newContext({ baseURL: info.project.use.baseURL });
    await use(await seed(request));
    await request.dispose();
  }, { scope: 'worker', timeout: 600_000 }],
});
test.beforeEach(({ page: _page }, info) => { test.skip(!info.project.name.endsWith('phone'), 'The fixed bar is a phone layout.'); });

const room = (page: Page) => page.evaluate(() => ({
  room: document.documentElement.style.getPropertyValue('--line-playback-room'),
  padding: getComputedStyle(document.body).paddingBottom,
}));
const fixedBars = (page: Page) => page.locator('.line-playback__bar').evaluateAll(bars =>
  bars.filter(bar => getComputedStyle(bar).position === 'fixed').map(bar => bar.closest('[role="group"]')!.getAttribute('aria-label')));

/** Finish the retry on the game board after watching the answer's example. */
async function finishRetry(page: Page, data: Seed) {
  await signIn(page, data.player);
  await page.goto(`/games/${data.games[0]}/analysis?ply=25`);
  const selected = page.getByTestId('review-move-25');
  await expect(selected).toHaveAttribute('aria-current', 'step');
  await page.getByRole('region', { name: 'Your mistakes' }).getByRole('button', { name: 'Retry', exact: true }).click();
  const retry = page.getByRole('region', { name: /^Retry \d/ });
  await retry.getByRole('button', { name: 'Show answer' }).click();
  await retry.getByRole('button', { name: 'Lesson lines' }).click();
  await retry.getByRole('button', { name: 'Show on the board' }).first().click();
  const example = retry.getByRole('group', { name: /^Example: / }).first();
  await next(example);
  await expectActive(page, example, /^Example: /);
  await retry.getByRole('button', { name: 'Finish retry' }).click();
  await expect(retry).toHaveCount(0);
  await expect(selected).toHaveAttribute('aria-current', 'step');
  expect(await fixedBars(page)).toEqual([]);
  await expect(page.locator('main cg-board')).toHaveCount(1);
}

/** A real click on an example's Next move. On a phone the board stays at the top of the window, so a player
    scrolls the button up from the foot of the window until it shows below the board, clear of any fixed bar. */
async function next(example: Locator) {
  const button = example.getByRole('button', { name: 'Next move' });
  await button.evaluate(item => item.scrollIntoView({ block: 'end' }));
  await button.click();
}

async function expectActive(page: Page, example: Locator, label: RegExp) {
  await expect(example.getByRole('status')).toContainText(/^Move 1 of \d+/);
  expect(await fixedBars(page)).toEqual([expect.stringMatching(label)]);
  const bar = await example.locator('.line-playback__bar').boundingBox();
  const given = await room(page);
  expect(parseFloat(given.room)).toBeCloseTo(bar!.height, 2);
  expect(parseFloat(given.padding)).toBeCloseTo(bar!.height, 2);
  // The review board shows the example, below the sticky header.
  const header = await page.locator('.app-header').boundingBox();
  const board = await page.getByTestId('review-board').boundingBox();
  expect(board!.y).toBeGreaterThanOrEqual(header!.y + header!.height - 1);
}

async function expectReleased(page: Page) {
  expect(await fixedBars(page)).toEqual([]);
  expect(await room(page)).toEqual({ room: '', padding: '0px' });
  // The notation can scroll within its own pane; test a real action in the surrounding Review page.
  const close = page.getByRole('region', { name: 'Your mistakes' }).getByRole('button', { name: 'Close', exact: true });
  await close.evaluate(item => item.scrollIntoView({ block: 'center' }));
  await close.click();
  await expect(close).toHaveCount(0);
}

test('a retry example and an Explain my move example share the review board', async ({ page, data }) => {
  test.slow();
  await finishRetry(page, data);
  await boardTool(page, 'Review', 'Explain my move');
  const played = page.getByRole('group', { name: 'Example: You played' });
  await expect(played).toBeVisible({ timeout: 60_000 });
  await next(played);
  await expectActive(page, played, /^Example: You played$/);
  await played.getByRole('button', { name: 'Previous move' }).click();
  await expect(played.getByRole('status')).toContainText(/^Start of the example\./);
  await page.getByRole('region', { name: 'Move explanation' }).getByRole('button', { name: 'Return to game' }).click();
  await expectReleased(page);
});

test('a saved lesson example and an Explain lines example take turns after retry', async ({ page, data }) => {
  test.slow();
  await finishRetry(page, data);
  const engine = page.getByTestId('multipv-lines');
  await engine.getByRole('switch', { name: 'Engine' }).click();
  await engine.getByRole('button', { name: 'Explain lines' }).click({ timeout: 60_000 });
  const claim = page.getByRole('list', { name: 'Explanation claims' }).getByRole('button', { name: /^Line \d/ }).first();
  await expect(claim).toBeVisible({ timeout: 60_000 });
  const line = page.getByRole('group', { name: /^Example: Line \d/ }).first();
  await boardTool(page, 'Review', 'Lesson lines');
  const mistakes = page.getByRole('region', { name: 'Your mistakes' });
  const show = mistakes.getByRole('button', { name: 'Show on the board' }).first();
  const lesson = mistakes.getByRole('group', { name: /^Example: / }).first();

  await show.click();
  await next(lesson);
  await expectActive(page, lesson, /^Example: /);
  await claim.press('Enter');
  await next(line);
  await expectActive(page, line, /^Example: Line \d/);
  await expect(lesson).toHaveCount(0);

  await show.click();
  await next(lesson);
  await expectActive(page, lesson, /^Example: /);
  await expect(line).toHaveCount(0);
  await lesson.getByRole('button', { name: 'Return to game' }).click();
  await expectReleased(page);
});
