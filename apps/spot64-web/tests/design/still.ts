/* Nothing moves after a page opens: what a player already sees stays where it is while the rest arrives.
   Runs with the layout checks (playwright.config.ts). Every answer of the server waits a moment and arrives
   in its own frame, so a page that makes room only once its data is there is caught. */
import { expect, test, type Page } from '@playwright/test';
import { seed, signIn, type Seed } from './seed';

let data: Seed;
test.beforeAll(async ({ playwright, baseURL }) => {
  test.setTimeout(600_000);
  const request = await playwright.request.newContext({ baseURL });
  data = await seed(request);
  await request.dispose();
});

type Move = { value: number; what: string[] };
type Watch = { moves: Move[] };

/** Opens a page of the app and, once its first frame is drawn, collects each layout shift with the elements
    that moved. No answer of the server has arrived by then. Runs in the page. */
const openAndWatch = async (path: string) => {
  history.pushState(null, '', path);
  dispatchEvent(new PopStateEvent('popstate'));
  await new Promise(resolve => { requestAnimationFrame(() => requestAnimationFrame(resolve)); });
  const moves: Move[] = [];
  (window as unknown as { watched: Watch }).watched = { moves };
  type Shift = PerformanceEntry & { value: number; sources: { node: Node | null; previousRect: DOMRectReadOnly; currentRect: DOMRectReadOnly }[] };
  new PerformanceObserver(list => {
    for (const entry of list.getEntries() as Shift[]) moves.push({ value: entry.value, what: entry.sources.map(({ node, previousRect: from, currentRect: to }) => {
      const element = node instanceof Element ? node : node?.parentElement;
      return `${element?.tagName.toLowerCase()}.${element?.getAttribute('class') ?? ''} from ${Math.round(from.x)},${Math.round(from.y)} ${Math.round(from.width)}x${Math.round(from.height)} to ${Math.round(to.x)},${Math.round(to.y)} ${Math.round(to.width)}x${Math.round(to.height)}`;
    }) });
  }).observe({ type: 'layout-shift' });
};

/** `shown`: what is there once the page's data has arrived. */
const PAGES: { name: string; path: (data: Seed) => string; shown: string }[] = [
  { name: 'play', path: () => '/play', shown: '[data-testid="start-btn"]' },
  { name: 'train', path: () => '/training', shown: 'cg-board' },
  { name: 'puzzles', path: () => '/puzzles', shown: '[aria-label="Daily puzzle practice"]' },
  { name: 'opened game', path: seeded => `/games/${seeded.games[0]}/analysis`, shown: 'cg-board' },
  { name: 'missing game', path: () => '/games/00000000-0000-4000-8000-000000000000/analysis', shown: '[role="alert"]' },
  { name: 'opening explorer', path: () => '/explorer', shown: '.family-list button' },
];

for (const [size, viewport] of [['desktop', { width: 1200, height: 792 }], ['phone', { width: 390, height: 844 }]] as const) {
  for (const target of PAGES) {
    test(`${target.name} stays still on a ${size}`, async ({ browser, baseURL }) => {
      const context = await browser.newContext({ baseURL, viewport, hasTouch: size === 'phone', serviceWorkers: 'block', reducedMotion: 'reduce' });
      try {
        const page: Page = await context.newPage();
        await signIn(page, data.player);
        // Settings asks for nothing that the next page could reuse, and its code is there once it shows.
        await page.goto('/settings');
        await expect(page.getByRole('heading', { level: 1, name: 'Settings' })).toBeVisible();
        await page.waitForLoadState('networkidle');
        let turn = 0;
        let waiting = 0;
        let answeredAt = 0;
        await page.route('**/v1/**', async route => {
          turn += 1;
          waiting += 1;
          await new Promise(resolve => setTimeout(resolve, 100 + 40 * (turn % 4)));
          try { await route.fulfill({ response: await route.fetch() }); } finally { waiting -= 1; answeredAt = Date.now(); }
        });
        await page.evaluate(openAndWatch, target.path(data));
        await expect(page.locator(`main ${target.shown}`).first()).toBeVisible();
        // Every answer has arrived, and none of them made the page ask again.
        await expect.poll(() => turn > 0 && waiting === 0 && Date.now() - answeredAt > 300).toBe(true);
        await expect(page.locator('main .ui-loading')).toHaveCount(0);
        // Two frames: the last answer is drawn, and its shift is reported.
        await page.evaluate(() => new Promise(resolve => { requestAnimationFrame(() => requestAnimationFrame(() => setTimeout(resolve, 100))); }));
        const moves = await page.evaluate(() => (window as unknown as { watched: Watch }).watched.moves);
        expect(moves.flatMap(move => move.what)).toEqual([]);
      } finally {
        await context.close();
      }
    });
  }
}
