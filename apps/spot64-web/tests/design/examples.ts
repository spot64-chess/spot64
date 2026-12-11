/* One example plays per page (#206). On a phone, Game Review keeps a key-moment lesson example and the review's own
   examples on one page; each has a bar fixed at the foot of the window while it plays. Starting one stops the other,
   and only the playing example gives the page room for its bar. Real server, real clicks; phone projects only.
     pnpm exec playwright test -c tests/design/playwright.config.ts examples.ts --project light-phone */
import { expect, test as base, type Locator, type Page } from '@playwright/test';
import { seed, signIn, type Seed } from './seed';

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

/** The page's lowest control, at the page end: is it under something else, such as a fixed bar? */
const lastControlCovered = (page: Page) => page.evaluate(() => {
  window.scrollTo(0, document.documentElement.scrollHeight);
  const offPage = (item: HTMLElement) => {
    for (let node: HTMLElement | null = item; node; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.position === 'fixed' || (node.getBoundingClientRect().height <= 1 && style.overflow !== 'visible')) return true;
    }
    return false;
  };
  const controls = [...document.querySelectorAll<HTMLElement>('main button, main a[href], main summary')]
    .filter(item => item.getClientRects().length && !offPage(item));
  const last = controls.reduce((low, item) => item.getBoundingClientRect().bottom > low.getBoundingClientRect().bottom ? item : low);
  const box = last.getBoundingClientRect();
  const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
  return { name: last.textContent?.trim(), covered: !hit || !(last === hit || last.contains(hit)) };
});

/** First seeded game at ply 25: retry the key moment and step the lesson on to its answer, which has an example line. */
async function openLessonExample(page: Page, data: Seed): Promise<Locator> {
  await signIn(page, data.player);
  await page.goto(`/games/${data.games[0]}/analysis?ply=25`);
  await page.getByRole('region', { name: 'Trusted key moments' })
    .getByRole('button', { name: 'Retry this moment', exact: true }).first().click({ timeout: 30_000 });
  const retry = page.getByRole('region', { name: /^Retry key moment at ply / });
  await expect(retry).toBeVisible();
  const lesson = retry.getByRole('group', { name: /^Example: / }).first();
  const next = retry.getByTestId('next-step-btn').or(retry.getByTestId('request-cue-btn')).or(retry.getByTestId('request-assist-btn'));
  for (let step = 0; step < 8 && !await lesson.isVisible(); step++) {
    await next.first().click();
    await expect(lesson.or(next.first())).toBeVisible({ timeout: 30_000 });
  }
  await expect(lesson).toBeVisible();
  return lesson;
}

/** A real click on an example's Next move. On a phone the board stays at the top of the window, so a player
    scrolls the button up from the foot of the window until it shows below the board, clear of any fixed bar. */
async function next(example: Locator) {
  const button = example.getByRole('button', { name: 'Next move' });
  await button.evaluate(item => item.scrollIntoView({ block: 'end' }));
  await button.click();
}

async function pair(page: Page, lesson: Locator, review: Locator, label: RegExp) {
  const status = (example: Locator) => example.getByRole('status');
  // Lesson first, then the review example: the lesson stops, and only the review bar shows.
  await next(lesson);
  await expect(status(lesson)).toContainText(/^Move 1 of \d+/);
  await next(review);
  await expect(status(review)).toContainText(/^Move 1 of \d+/);
  await expect(status(lesson)).toContainText(/^\d+-move example\./);
  expect(await fixedBars(page)).toEqual([expect.stringMatching(label)]);
  // The review bar is on top: its own controls take real clicks.
  await review.getByRole('button', { name: 'Previous move' }).click();
  await expect(status(review)).toContainText(/^Start of the example\./);
  await review.getByRole('button', { name: 'Next move' }).click();
  await expect(status(review)).toContainText(/^Move 1 of \d+/);
  const bar = await review.locator('.line-playback__bar').boundingBox();
  const given = await room(page);
  expect(parseFloat(given.room)).toBeCloseTo(bar!.height, 2);
  expect(parseFloat(given.padding)).toBeCloseTo(bar!.height, 2);
  // The review board shows the example, below the sticky header.
  const header = await page.locator('.app-header').boundingBox();
  const board = await page.getByTestId('review-board').boundingBox();
  expect(board!.y).toBeGreaterThanOrEqual(header!.y + header!.height - 1);

  // Back to the lesson: the review example stops, and the room is the lesson bar's.
  await next(lesson);
  await expect(status(lesson)).toContainText(/^Move 1 of \d+/);
  await expect(status(review)).toContainText(/^\d+-move example\./);
  expect(await fixedBars(page)).toEqual([expect.stringMatching(/^Example: /)]);
  expect((await room(page)).room).not.toBe('');

  // The lesson stops on its own: no bar is left, the room is gone, and the page's last control is clear.
  await page.getByRole('button', { name: 'Return to original position' }).click();
  expect(await fixedBars(page)).toEqual([]);
  expect(await room(page)).toEqual({ room: '', padding: '0px' });
  expect(await lastControlCovered(page)).toEqual({ name: expect.any(String), covered: false });
}

test('a lesson example and an Explain my move example take turns', async ({ page, data }) => {
  test.slow();
  const lesson = await openLessonExample(page, data);
  await page.getByRole('button', { name: 'Explain my move' }).click();
  const played = page.getByRole('group', { name: 'Example: You played' });
  await expect(played).toBeVisible({ timeout: 60_000 });
  await pair(page, lesson, played, /^Example: You played$/);
});

test('a lesson example and an Explain lines example take turns', async ({ page, data }) => {
  test.slow();
  const lesson = await openLessonExample(page, data);
  // On a phone the engine lines open from the replay bar.
  await page.getByRole('button', { name: 'Engine lines' }).click();
  const engine = page.getByTestId('multipv-lines');
  await engine.getByRole('button', { name: 'Explain lines' }).click({ timeout: 60_000 });
  const claim = page.getByRole('list', { name: 'Explanation claims' }).getByRole('button', { name: /^Line \d/ }).first();
  await claim.click({ timeout: 60_000 });
  const line = page.getByRole('group', { name: /^Example: Line \d/ }).first();
  await expect(line).toBeVisible();
  await pair(page, lesson, line, /^Example: Line \d/);
});
