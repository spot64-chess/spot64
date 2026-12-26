/* Checks a sample of the screens (25 cases) for WCAG AA contrast (from the pixels, so wood and felt count), keyboard access,
   a visible focus, and reduced motion. Run it from apps/spot64-web:
     pnpm exec playwright test -c tests/design/playwright.config.ts */
import { expect, test as base, type Page } from '@playwright/test';
import { movePiece } from '../e2e/board';
import { addDesignCourse, addExamplePack } from './course';
import { blindTestScreens, visitBlindTest } from './blindTest';
import { designFoundations, FOUNDATIONS_TEST_MS, foundationsScreens, visitFoundations } from './foundations';
import { settle } from './photo';
import { asDesktopApp, seed, seedEndgameReview, seedOnlineLookupReview, signIn, type Seed } from './seed';

const test = base.extend<object, { data: Seed }>({
  data: [async ({ playwright }, use, info) => {
    const request = await playwright.request.newContext({ baseURL: info.project.use.baseURL });
    await use(await seed(request));
    await request.dispose();
  }, { scope: 'worker', timeout: 600_000 }],
});
test.use({ contextOptions: { reducedMotion: 'reduce' } });

/** Every visible text against the pixels behind it, with the text itself made invisible. */
async function lowContrast(page: Page): Promise<string[]> {
  const texts = await page.evaluate(() => {
    const found: { text: string; x: number; y: number; width: number; height: number; color: string; minimum: number }[] = [];
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const element = node.parentElement!;
      const text = node.textContent!.trim();
      if (!text || element.closest(':disabled, [aria-disabled="true"], .cg-wrap, .visually-hidden, .figurine, option, svg')) continue;
      if (!element.checkVisibility({ visibilityProperty: true, opacityProperty: true })) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const box = range.getClientRects()[0];
      if (!box || box.width < 2 || box.height < 2) continue;
      const x = box.left + box.width / 2;
      // Text that is clipped, scrolled away or under another layer is not on the screen.
      const seen = (at: number) => {
        const top = at >= 0 && at < innerHeight ? document.elementFromPoint(x, at) : null;
        return top !== null && (element.contains(top) || top.contains(element));
      };
      let clipped = false;
      for (let parent: Element | null = element; parent; parent = parent.parentElement) {
        const { clipPath, overflowY } = getComputedStyle(parent);
        const edge = parent.getBoundingClientRect();
        if (clipPath !== 'none' || (overflowY !== 'visible' && (box.top < edge.top || box.bottom > edge.bottom))) clipped = true;
      }
      if (clipped || !seen(box.top + 1) || !seen(box.bottom - 1)) continue;
      const style = getComputedStyle(element);
      const size = parseFloat(style.fontSize);
      const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
      found.push({ text: text.slice(0, 40), x: Math.max(0, box.left), y: box.top, width: Math.min(box.width, innerWidth - box.left), height: box.height, color: style.color, minimum: large ? 3 : 4.5 });
    }
    return found;
  });
  const hide = await page.addStyleTag({ content: '*, *::before, *::after, *::placeholder { color: transparent !important; text-shadow: none !important; caret-color: transparent !important; transition: none !important; }' });
  const png = (await page.screenshot({ animations: 'disabled' })).toString('base64');
  await hide.evaluate(element => element.remove());
  const reader = await page.context().browser()!.newPage();
  try {
    return await reader.evaluate(async ({ png, texts }) => {
      const image = new Image();
      image.src = `data:image/png;base64,${png}`;
      await image.decode();
      const canvas = new OffscreenCanvas(image.width, image.height);
      const context = canvas.getContext('2d')!;
      context.drawImage(image, 0, 0);
      const luminance = (rgb: number[]) => {
        const [r, g, b] = rgb.map(value => value / 255).map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
        return 0.2126 * r + 0.7152 * g + 0.0722 * b;
      };
      return texts.flatMap(({ text, x, y, width, height, color, minimum }) => {
        const pixels = context.getImageData(Math.round(x), Math.round(y), Math.max(1, Math.floor(width)), Math.max(1, Math.floor(height))).data;
        const mean = [0, 1, 2].map(channel => {
          let sum = 0;
          for (let index = channel; index < pixels.length; index += 4) sum += pixels[index];
          return sum / (pixels.length / 4);
        });
        const parts = color.match(/[\d.]+/g)!.map(Number);
        const scale = color.startsWith('color(') ? 255 : 1;
        const alpha = parts[3] ?? 1;
        const ink = parts.slice(0, 3).map((part, channel) => part * scale * alpha + mean[channel] * (1 - alpha));
        const [bright, dim] = [luminance(ink), luminance(mean)].sort((a, b) => b - a);
        const ratio = (bright + 0.05) / (dim + 0.05);
        return ratio < minimum ? [`${text} (${ratio.toFixed(2)})`] : [];
      });
    }, { png, texts });
  } finally { await reader.close(); }
}

/** Walk the page with Tab: every visible control takes the focus, and the focus shows. */
async function keyboard(page: Page): Promise<string[]> {
  await page.evaluate(() => {
    let order = 0;
    for (const control of document.querySelectorAll<HTMLElement>('button, a[href], input, select, textarea, summary')) {
      const input = control as HTMLInputElement;
      if (input.disabled || control.tabIndex < 0 || !control.checkVisibility({ visibilityProperty: true }) || control.closest('[inert]')) continue;
      // One radio of a group is in the tab order.
      if (input.type === 'radio' && !input.checked) continue;
      control.dataset.tabCheck = String(order++);
    }
    (document.activeElement as HTMLElement | null)?.blur();
  });
  const unseen = new Set<string>();
  const total = await page.locator('[data-tab-check]').count();
  for (let step = 0; step < total + 30; step += 1) {
    await page.keyboard.press('Tab');
    const problem = await page.evaluate(() => {
      const active = document.activeElement as HTMLElement | null;
      if (!active || active === document.body) return null;
      const style = getComputedStyle(active);
      delete active.dataset.tabCheck;
      const label = active.closest('label') ?? active;
      const around = getComputedStyle(label.querySelector('span:last-child') ?? label);
      const shown = style.outlineStyle !== 'none' || style.boxShadow !== 'none' || around.outlineStyle !== 'none'
        || ['::before', '::after'].some(part => getComputedStyle(active, part).outlineStyle !== 'none') || (active.closest('tr, li') && getComputedStyle(active.closest('tr, li')!).outlineStyle !== 'none');
      return shown ? null : `no focus mark: ${(active.getAttribute('aria-label') ?? active.textContent ?? active.tagName).slice(0, 40)}`;
    });
    if (problem) unseen.add(problem);
  }
  const missed = await page.locator('[data-tab-check]').evaluateAll(list => list.filter(item => (item as HTMLElement).checkVisibility())
    .map(item => `Tab does not reach: ${(item.getAttribute('aria-label') ?? item.textContent ?? item.tagName).trim().slice(0, 40) || item.tagName}`));
  return [...unseen, ...missed];
}

const motion = (page: Page) => page.evaluate(() => document.getAnimations()
  .filter(item => Number(item.effect?.getComputedTiming().duration ?? 0) > 0)
  .map(item => `moves: ${(item.effect as KeyframeEffect).target?.className ?? ''}`));

const SCREENS: [string, string | ((data: Seed) => string)][] = [
  ['today', '/'], ['play-setup', '/play'], ['games', '/games'], ['review', data => '/games/' + data.games[0] + '/analysis'],
  ['analysis', '/analysis'], ['import', '/import'], ['training', '/training'], ['puzzles', '/puzzles'],
  ['profile', '/profile'], ['library', '/library'], ['explorer', '/explorer'], ['famous', '/famous'],
  ['settings', '/settings'], ['not-found', '/no-such-page'],
];

for (const [name, path] of SCREENS) {
  test(`${name}`, async ({ page, data }) => {
    test.slow();
    await signIn(page, data.player);
    await page.goto(typeof path === 'string' ? path : path(data));
    if (name === 'today') await expect(page.getByRole('link', { name: 'See more' })).toBeVisible();
    if (name === 'profile') await expect(page.getByRole('radio', { name: 'Phase' })).toBeVisible();
    await settle(page);
    const problems = [...await motion(page), ...await lowContrast(page), ...await keyboard(page)];
    expect(problems).toEqual([]);
  });
}

test('review retry', async ({ page, data }) => {
  await signIn(page, data.player);
  await page.goto(`/games/${data.games[0]}/analysis?ply=25`);
  await page.getByRole('button', { name: 'Retry', exact: true }).click();
  await expect(page.locator('main cg-board')).toHaveCount(1);
  const problems = [...await motion(page), ...await lowContrast(page), ...await keyboard(page)];
  expect(problems).toEqual([]);
  await page.getByRole('button', { name: 'Show answer', exact: true }).press('Enter');
  await expect(page.getByTestId('mistake')).toBeVisible();
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});

test('settings board choices return keyboard focus', async ({ page, data }) => {
  await signIn(page, data.player);
  await page.goto('/settings#settings-chessboard');
  const dialog = page.getByRole('dialog', { name: 'Piece set' });
  await expect(dialog.getByRole('button', { name: 'Close dialog' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(dialog.getByRole('radio', { name: 'Classic Staunton' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(page.getByRole('button', { name: /change piece set/i })).toBeFocused();
});

test('settings endgame tables', async ({ page, data }) => {
  test.slow();
  await signIn(page, data.player);
  await asDesktopApp(page);
  await page.goto('/settings');
  const remove = page.getByRole('button', { name: 'Remove five-piece tables' });
  await expect(remove).toBeVisible();
  await expect(page.getByRole('button', { name: 'Settings, update available' })).toBeAttached();
  await expect(page.getByRole('group', { name: 'Updates', exact: true }).getByRole('button', { name: 'Update', exact: true })).toBeEnabled();
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);

  await remove.focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog', { name: 'Remove five-piece tables?' });
  await expect(dialog.getByRole('button', { name: 'Close dialog' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(dialog.getByRole('button', { name: 'Keep tables' })).toBeFocused();
  await page.keyboard.press('Tab');
  await expect(dialog.getByRole('button', { name: 'Remove tables' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(dialog).toBeHidden();
  await expect(remove).toBeFocused();
});

test('review exact endgame', async ({ page }) => {
  const { player, path } = await seedEndgameReview(page.request);
  await signIn(page, player);
  await page.goto(path);
  await expect(page.getByText('Exact: winning → drawn')).toBeVisible();
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});

test('review online lookup', async ({ page }) => {
  const { player, path } = await seedOnlineLookupReview(page.request);
  await signIn(page, player);
  await page.goto(path);
  await expect(page.getByRole('button', { name: 'Send this move’s positions to look up the result online' })).toBeVisible();
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});

for (const screen of blindTestScreens) {
  test(screen.name, async ({ page }) => {
    test.slow();
    await visitBlindTest(page, screen);
    await settle(page);
    expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
  });
}

for (const screen of foundationsScreens) {
  test(screen.name, async ({ page, data }) => {
    test.setTimeout(FOUNDATIONS_TEST_MS);
    const fixture = await designFoundations(page.request, data.player);
    await signIn(page, fixture.player);
    await visitFoundations(page, screen, fixture);
    await settle(page);
    expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
  });
}

test('play-game', async ({ page, data }) => {
  test.slow();
  await signIn(page, data.player);
  await page.goto('/play');
  await expect(page.getByTestId('start-btn')).toBeEnabled();
  await page.getByTestId('player-color-select').selectOption('white');
  await page.getByTestId('start-btn').click();
  await movePiece(page, page.getByTestId('chessground-board'), 'e2', 'e4');
  await expect(page.getByText(/Black played .* White to move/).first()).toBeAttached({ timeout: 30_000 });
  await page.keyboard.press('Home');
  await expect(page.getByText('Earlier position, the start.', { exact: false })).toBeAttached();
  await page.keyboard.press('End');
  await expect(page.getByTestId('chessground-board').locator('square.last-move')).toHaveCount(2);
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});

test('play tools', async ({ page, data }) => {
  test.slow();
  await signIn(page, data.player);
  await page.goto('/play');
  await page.getByTestId('start-btn').click();
  const tools = page.getByRole('button', { name: 'Tools', exact: true });
  await tools.focus();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('checkbox', { name: 'Blunder guard' })).toBeVisible();
  const sheet = page.getByRole('dialog', { name: 'Tools' });
  if (!await sheet.isVisible()) await page.getByRole('checkbox', { name: 'Blunder guard' }).focus();
  await page.keyboard.press('Escape');
  await expect(tools).toBeFocused();
  await expect(page.getByRole('checkbox', { name: 'Blunder guard' })).toBeHidden();
});

// Lesson pack views open from Library. Each project adds its own copy of a pack: a pack id already installed is refused.
const openFromLibrary = (page: Page, name: RegExp) => page.getByRole('main').getByRole('button', { name }).first().click();

test('library-lesson', async ({ page, data }, info) => {
  test.slow();
  await signIn(page, data.player);
  await page.goto('/library');
  await addExamplePack(page, `access-${info.project.name}`);
  await openFromLibrary(page, /^Open Finish with the queen/);
  await expect(page.getByRole('button', { name: 'Back to lesson packs' })).toBeVisible();
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});

test('library-course-page', async ({ page, data }, info) => {
  test.slow();
  await signIn(page, data.player);
  await page.goto('/library');
  await addDesignCourse(page, `access-course-${info.project.name}`);
  await openFromLibrary(page, /^Read What checkmate is/);
  await expect(page.getByRole('heading', { name: 'What checkmate is' })).toBeVisible();
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});

// A finished line shows the most: the answer's comment, the explanation and the other accepted answers.
test('library-course-lesson', async ({ page, data }, info) => {
  test.slow();
  await signIn(page, data.player);
  await page.goto('/library');
  await addDesignCourse(page, `access-course-${info.project.name}`);
  await openFromLibrary(page, /^Open Drive the king to the corner/);
  const board = page.locator('.cg-wrap');
  await movePiece(page, board, 'c6', 'c7');
  await expect(page.getByText('Correct. Keep going.')).toBeVisible();
  await movePiece(page, board, 'h1', 'a1');
  await expect(page.getByRole('region', { name: 'Also accepted' })).toBeVisible();
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});

test('first launch', async ({ page }) => {
  await page.goto('/');
  await expect(page.getByRole('button', { name: 'Start game' })).toBeEnabled();
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});

test('coach', async ({ page, data }) => {
  test.slow();
  await signIn(page, data.coach);
  await page.goto('/coach');
  await settle(page);
  expect([...await motion(page), ...await lowContrast(page), ...await keyboard(page)]).toEqual([]);
});
