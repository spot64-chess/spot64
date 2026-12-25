/* Nothing moves after a page opens: what a player already sees stays where it is while the rest arrives.
   Runs with the layout checks (playwright.config.ts). Every answer of the server waits a moment and arrives
   in its own frame, so a page that makes room only once its data is there is caught. */
import { expect, test, type Page } from '@playwright/test';
import { seed, signIn, type Seed } from './seed';
import { makeGameReview } from '../../src/components/review.test-fixtures';

let data: Seed;
test.beforeAll(async ({ playwright, baseURL }) => {
  test.setTimeout(600_000);
  const request = await playwright.request.newContext({ baseURL });
  data = await seed(request);
  await request.dispose();
});

test('two first-launch tabs share the player created by the first tab', async ({ page, context, request }) => {
  const second = await context.newPage();
  const entered = Promise.withResolvers<void>();
  const release = Promise.withResolvers<void>();
  const ids: string[] = [];
  await context.route('**/v1/players', async route => {
    ids.push(route.request().postDataJSON().id as string);
    entered.resolve();
    await release.promise;
    await route.continue();
  });
  await page.goto('/');
  await entered.promise;
  try {
    await second.goto('/analysis');
    await expect.poll(() => second.evaluate(async () => (await navigator.locks.query()).pending
      ?.some(lock => lock.name === 'spot64-first-player'))).toBe(true);
  } finally {
    release.resolve();
  }
  await expect(page.getByRole('button', { name: 'Start game' })).toBeEnabled();
  await expect(second.getByRole('heading', { name: 'Analysis board' })).toBeVisible();
  expect(ids).toHaveLength(1);
  const active = await page.evaluate(() => {
    const id = localStorage.getItem('spot64_player_id')!;
    return { id, token: localStorage.getItem(`spot64_player_token:${id}`) };
  });
  expect(active.id).toBe(ids[0]);
  const profile = await request.get(`/v1/players/${active.id}/profile`, {
    headers: { Authorization: `Bearer ${active.token}` },
  });
  expect(profile.ok()).toBe(true);
  expect(await profile.json()).toMatchObject({ display_name: null });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible();
});

test('opens Play as a new player after the server deletes the stored player', async ({ page, request }) => {
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Start game' })).toBeEnabled();
  const removed = await page.evaluate(() => {
    const id = localStorage.getItem('spot64_player_id')!;
    return { id, token: localStorage.getItem(`spot64_player_token:${id}`) };
  });
  const response = await request.delete(`/v1/players/${removed.id}/data`, {
    headers: { Authorization: `Bearer ${removed.token}` },
    data: { dry_run: false, confirmation: `delete-${removed.id}` },
  });
  expect(response.ok()).toBe(true);
  await page.goto('/');
  await expect(page.getByText('Spot64 can’t find your saved player here.')).toBeVisible();
  expect(await page.evaluate(() => localStorage.getItem('spot64_player_id'))).toBe(removed.id);
  await page.getByRole('button', { name: 'Start as a new player' }).click();
  await expect(page.getByRole('button', { name: 'Start game' })).toBeEnabled();
  const replacement = await page.evaluate(() => localStorage.getItem('spot64_player_id'));
  expect(replacement).toBeTruthy();
  expect(replacement).not.toBe(removed.id);
});

test('restores another player’s archive from a fresh nameless player when its key is held', async ({ page, request }) => {
  const id = crypto.randomUUID();
  const created = await request.post('/v1/players', { data: { id, display_name: 'Restored Ada' } });
  expect(created.ok()).toBe(true);
  const { access_token: key } = await created.json() as { access_token: string };
  const headers = { Authorization: `Bearer ${key}` };
  const archive = await request.post('/v1/exports', { data: { player_id: id }, headers });
  expect(archive.ok()).toBe(true);
  expect((await request.delete(`/v1/players/${id}/data`, {
    headers, data: { dry_run: false, confirmation: `delete-${id}` },
  })).ok()).toBe(true);
  await page.addInitScript(({ tokenId, token }) => {
    localStorage.setItem(`spot64_player_token:${tokenId}`, token);
  }, { tokenId: id, token: key });
  await page.goto('/settings');
  await page.getByRole('button', { name: 'Edit name' }).click();
  await expect(page.getByRole('textbox', { name: 'Display name' })).toHaveValue('');
  await page.keyboard.press('Escape');
  await page.getByRole('button', { name: 'Restore a copy…' }).click();
  await page.getByLabel('Restore a player archive…').setInputFiles({
    name: 'archive.json', mimeType: 'application/json', buffer: await archive.body(),
  });
  await page.getByRole('button', { name: 'Restore and switch player' }).click();
  await page.getByRole('button', { name: 'Continue and reload' }).click();
  await page.getByRole('button', { name: 'Edit name' }).click();
  const displayName = page.getByRole('textbox', { name: 'Display name' });
  await expect(displayName).toHaveValue('Restored Ada');
  await displayName.fill('');
  await page.getByRole('region', { name: 'Display name' }).getByRole('button', { name: 'Save', exact: true }).click();
  await expect(page.getByText('Display name saved.')).toBeVisible();
  const profile = await request.get(`/v1/players/${id}/profile`, { headers });
  expect(await profile.json()).toMatchObject({ display_name: null });
  expect(await page.evaluate(() => localStorage.getItem('spot64_player_id'))).toBe(id);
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
const PAGES: { name: string; path: (data: Seed) => string; shown: string; empty?: boolean; local?: true }[] = [
  { name: 'Today with games', path: () => '/', shown: '.today-first-action[href^="/games/"]' },
  { name: 'Today without games', path: () => '/', shown: '.today-first-action[href="/play"]', empty: true },
  { name: 'Your progress with games', path: () => '/profile', shown: '.progress-overview .meter-table' },
  { name: 'Your progress without games', path: () => '/profile', shown: '.progress-play', empty: true },
  { name: 'play', path: () => '/play', shown: '[data-testid="start-btn"]' },
  { name: 'train', path: () => '/training', shown: 'cg-board' },
  { name: 'puzzles', path: () => '/puzzles', shown: '[data-testid="puzzle-board"]' },
  { name: 'analysis board', path: () => '/analysis', shown: '[data-testid="free-analysis-board"]' },
  { name: 'library', path: () => '/library', shown: '[aria-label="Study paths"]', local: true },
  { name: 'opened game', path: seeded => `/games/${seeded.games[0]}/analysis`, shown: '.review-mistakes input:checked' },
  { name: 'missing game', path: () => '/games/00000000-0000-4000-8000-000000000000/analysis', shown: '[role="alert"]' },
  { name: 'opening explorer', path: () => '/explorer', shown: '.family-list button' },
  { name: 'settings', path: () => '/settings', shown: '#puzzle-library [role="status"]' },
];

const stillViewports = [['desktop', { width: 1200, height: 792 }], ['phone', { width: 390, height: 844 }]] as const;
for (const [size, viewport] of [...stillViewports, ['small phone', { width: 320, height: 640 }]] as const) {
  test(`first launch stays still on a ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const registration = Promise.withResolvers<void>();
    await page.route('**/v1/players', async route => {
      await registration.promise;
      await route.continue();
    });
    const board = page.locator('main .play-setup__board');
    const start = page.getByRole('button', { name: 'Start game' });
    try {
      await page.goto('/', { waitUntil: 'domcontentloaded' });
      await expect(board).toBeVisible();
      await expect(start).toBeDisabled();
      const boardAtOpen = await board.boundingBox();
      const startAtOpen = await start.boundingBox();
      if (size !== 'desktop') {
        const nav = (await page.getByRole('navigation', { name: 'Main navigation' }).boundingBox())!;
        for (const target of [boardAtOpen, startAtOpen, await page.getByLabel('Bot level').boundingBox()]) {
          expect(target!.y + target!.height).toBeLessThanOrEqual(nav.y);
        }
      }
      registration.resolve();
      await expect(start).toBeEnabled();
      expect(await board.boundingBox()).toEqual(boardAtOpen);
      expect(await start.boundingBox()).toEqual(startAtOpen);
    } finally {
      registration.resolve();
    }
  });
}

for (const [size, viewport] of stillViewports) {
  test(`the retry answer keeps the board still on a ${size}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    await signIn(page, data.player);
    await page.goto(`/games/${data.games[0]}/analysis?ply=25`);
    const board = page.getByTestId('review-board');
    const comparison = page.getByRole('region', { name: 'Your mistakes' }).getByTestId('mistake');
    await expect(comparison).toBeVisible();
    const before = await board.boundingBox();
    await page.getByRole('button', { name: 'Retry', exact: true }).press('Enter');
    await expect(comparison).toHaveCount(0);
    expect(await board.boundingBox()).toEqual(before);
    await page.getByRole('button', { name: 'Show answer', exact: true }).press('Enter');
    await expect(page.getByTestId('critical-moment-review').getByTestId('mistake')).toBeVisible();
    expect(await board.boundingBox()).toEqual(before);
  });
  test(`review verdicts stay still on a ${size}`, async ({ browser, baseURL }) => {
    const context = await browser.newContext({ baseURL, viewport, hasTouch: size === 'phone', serviceWorkers: 'block', reducedMotion: 'reduce' });
    try {
      const page = await context.newPage();
      await signIn(page, data.player);
      const gameId = data.games[0], jobId = 'design-review-job';
      const review = makeGameReview({ game_id: gameId });
      const verdict = { id: jobId, game_id: gameId, status: 'running', progress: {
        initial_white_probability: 0.53, moves_total: 7, share: 3 / 7,
        moves: [{ ply: 3, band: 'inaccuracy', white_probability: 0.4 }],
      } };
      const stream = Promise.withResolvers<void>();
      const finish = Promise.withResolvers<void>();
      let reads = 0;
      await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'running', job_id: jobId } }));
      await page.route(`**/v1/games/${gameId}/review`, async route => {
        if (++reads > 1) await finish.promise;
        await route.fulfill({ json: review });
      });
      await page.route(`**/v1/analysis-jobs/${jobId}/events?*`, async route => {
        await stream.promise;
        await route.fulfill({ contentType: 'application/x-ndjson', body: `${JSON.stringify(verdict)}\n${JSON.stringify({ ...verdict, status: 'completed' })}\n` });
      });
      await page.goto(`/games/${gameId}/analysis`);
      const board = page.getByTestId('review-board');
      const moves = page.getByRole('region', { name: 'Every game move' });
      const graph = page.locator('.evaluation-graph');
      await expect(board).toBeVisible();
      const before = await Promise.all([board, moves, graph].map(item => item.boundingBox()));
      stream.resolve();
      await expect(page.getByRole('radio', { name: /^2[.] Bc4/ })).toBeAttached();
      const after = await Promise.all([board, moves, graph].map(item => item.boundingBox()));
      expect(after.map(box => box?.y)).toEqual(before.map(box => box?.y));
      finish.resolve();
      await expect(page.getByTestId('review-accuracy')).toContainText('95.7%');
    } finally { await context.close(); }
  });

  for (const target of PAGES) {
    test(`${target.name} stays still on a ${size}`, async ({ browser, baseURL }) => {
      const context = await browser.newContext({ baseURL, viewport, hasTouch: size === 'phone', serviceWorkers: 'block', reducedMotion: 'reduce' });
      try {
        const page: Page = await context.newPage();
        await signIn(page, target.empty ? data.fresh : data.player);
        // Settings asks for nothing that the next page could reuse, and its code is there once it shows.
        // Use the Style guide instead when testing Settings itself.
        const start = target.name === 'settings' ? ['/style-guide', 'Style guide'] : ['/settings', 'Settings'];
        await page.goto(start[0]);
        await expect(page.getByRole('heading', { level: 1, name: start[1] })).toBeVisible();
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
        await expect.poll(() => (target.local || turn > 0) && waiting === 0 && Date.now() - answeredAt > 300).toBe(true);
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

for (const [size, viewport] of [['desktop', { width: 1440, height: 900 }], ['phone', { width: 390, height: 844 }]] as const) {
  test(`play board stays still when Tools opens on a ${size}`, async ({ browser, baseURL }) => {
    const context = await browser.newContext({ baseURL, viewport, reducedMotion: 'reduce' });
    try {
      const page = await context.newPage();
      await signIn(page, data.player);
      await page.goto('/play');
      await page.getByLabel('Time control').selectOption({ label: '5+0' });
      await page.getByTestId('start-btn').click();
      const board = page.getByTestId('chessground-board');
      await expect(board).toHaveAttribute('aria-busy', 'false');
      const geometry = () => board.evaluate(element => {
        const { x, y, width, height } = element.getBoundingClientRect();
        return { x, y: y + window.scrollY, width, height };
      });
      const button = (name: string) => page.getByRole('button', { name, exact: true });
      const before = await geometry();
      const controls = [page.getByTestId('black-clock'), page.getByTestId('white-clock'),
        button('Hint'), button('Take back'), button('Resign')];
      const controlPositions = () => Promise.all(controls.map(control => control.boundingBox()));
      const positions = size === 'desktop' ? await controlPositions() : [];
      if (size === 'desktop') {
        const moves = (await page.getByRole('list', { name: 'Moves' }).boundingBox())!;
        const [bot, player, hint] = positions;
        const tools = (await button('Tools').boundingBox())!;
        expect(tools.x).toBeGreaterThan(bot!.x + bot!.width);
        expect(tools.y + tools.height / 2).toBeCloseTo(bot!.y + bot!.height / 2);
        expect(bot!.y + bot!.height).toBeLessThan(moves.y);
        expect(moves.y + moves.height).toBeLessThan(player!.y);
        expect(player!.y + player!.height).toBeLessThan(hint!.y);
      }
      await button('Tools').click();
      await expect(page.getByRole('checkbox', { name: 'Blunder guard' })).toBeVisible();
      await expect.poll(geometry).toEqual(before);
      if (size === 'desktop') {
        await expect(page.getByRole('list', { name: 'Moves' })).toHaveCount(0);
        for (const control of controls) await expect(control).toBeInViewport({ ratio: 1 });
        await expect.poll(controlPositions).toEqual(positions);
        // Ending the game from the uncovered action bar replaces the controls, not the board.
        await button('Resign').click();
        await button('Resign game').click();
        await expect(page.getByTestId('game-result')).toBeVisible();
        await expect.poll(geometry).toEqual(before);
      }
    } finally {
      await context.close();
    }
  });
}

for (const [size, viewport] of [['desktop', { width: 1440, height: 900 }], ['phone', { width: 390, height: 844 }]] as const) {
  test(`boards keep their place and whole pixels when their panel changes on a ${size}`, async ({ browser, baseURL }) => {
    const context = await browser.newContext({ baseURL, viewport, reducedMotion: 'reduce' });
    try {
      const page = await context.newPage();
      await signIn(page, data.player);
      for (const [path, open] of [
        ['/training', page.locator('main summary', { hasText: 'From your game' })],
        ['/puzzles', page.locator('main summary', { hasText: 'How this works' })],
        [`/games/${data.games[0]}/analysis`, page.getByRole('button', { name: 'Retry', exact: true })],
        [`/games/${data.games[0]}/analysis`, page.locator('main summary', { hasText: 'How this works' })],
      ] as const) {
        await page.goto(path);
        const squares = page.locator('main cg-container').first();
        await expect(squares).toBeVisible();
        await expect(open).toBeVisible();
        await page.waitForLoadState('networkidle');
        // On a phone the board sticks to the top while its panel scrolls under it.
        const place = () => squares.evaluate((element, sticky) => {
          const box = element.getBoundingClientRect();
          return [box.width, box.height, box.x, ...sticky ? [] : [box.y + scrollY]].map(value => Math.round(value * 100) / 100);
        }, size === 'phone');
        const before = await place();
        expect(before[0] % 8, `${path}: whole pixels in every square`).toBe(0);
        await open.click();
        await page.waitForTimeout(400); // Longer than any panel's motion.
        expect(await place(), path).toEqual(before);
        await expect(squares).toBeInViewport({ ratio: 0.95 });
      }
    } finally { await context.close(); }
  });
}
