/* The UI standard's automatic checks, on every screen at desktop, wide and phone sizes, against a real
   seeded server. Run it from apps/spot64-web (CI runs it on pull requests that touch the web client or the API):
     pnpm exec playwright test -c tests/design/playwright.config.ts --project layout

   - Text case: headings, table headers, terms, legends, summaries, labels and buttons start with a capital.
   - Empty blocks: in a grid of two or more columns, no item ends far above the tallest item in its row.
   - Wide windows: board pages use the wide canvas, text pages keep the reading canvas, and text keeps a
     readable line length.
   - Board fit: on a desktop, a board page's first board and what its column holds under it (the status line,
     the moves) end inside the window, so a board page opens without scrolling. A board that opens below other
     content (a retry under a list) is measured where the page scrolls it to: the focused board anchor's board. It
     starts inside the window too, and does not stay at the 400 px floor while the window has room under it.
   - Bar fit: on a phone, every button of the replay bar, fixed to the foot of the window, ends inside the
     window, down to a 320 px phone.

   A known failure is listed in KNOWN with the issue that fixes it, for the sizes where it happens. A listed
   failure that no longer happens at one of its sizes fails too, so a fix removes the entry or that size.
   Each size with an unexpected failure attaches a picture of the screen at that size. */
import { expect, test as base, type APIRequestContext, type Browser, type Page } from '@playwright/test';
import { PROPER_NAMES } from '../../src/labels';
import { addDesignCourse } from './course';
import { blindTestScreens } from './blindTest';
import { designFoundations, FOUNDATIONS_TEST_MS, foundationsScreens, visitFoundations } from './foundations';
import { settle } from './photo';
import { boardTool } from '../e2e/game-analysis';
import { asDesktopApp, seed, seedEndgameReview, seedOnlineLookupReview, signIn, type Player, type Seed } from './seed';

const test = base.extend<object, { data: Seed }>({
  data: [async ({ playwright }, use, info) => {
    const request = await playwright.request.newContext({ baseURL: info.project.use.baseURL });
    await use(await seed(request));
    await request.dispose();
  }, { scope: 'worker', timeout: 600_000 }],
});

const SIZES = [
  { name: 'small', width: 1000, height: 800 },
  { name: 'desktop', width: 1440, height: 900 },
  { name: 'wide', width: 1920, height: 1080 },
  { name: 'very wide', width: 2560, height: 1300 },
  { name: 'phone', width: 390, height: 844, touch: true },
  { name: 'small phone', width: 320, height: 640, touch: true },
] as const;
type Size = (typeof SIZES)[number]['name'];

/** An item ending more than this above the tallest item in its grid row is an empty block. */
const EMPTY_BLOCK = 160;
/** From this window width, board pages use the wide canvas. */
const WIDE_WINDOW = 1920;
/** The wide canvas: board pages use at least this much of a wide window. */
const WIDE_CANVAS = 1600;
/** The reading canvas (--canvas-max): a text page is never wider. */
const TEXT_CANVAS = 1360;
/** The longest readable line of text, in characters. */
const MEASURE = 80;
/** The narrowest board a board page gives (App.css), and the unused window height that says it should grow. */
const BOARD_FLOOR = 400;
const UNUSED = 48;

type Screen = {
  name: string;
  board?: boolean;
  /** `open` opens a board below other content, in a board anchor that takes the focus (useBoardFit). */
  opensBoard?: boolean;
  as?: (data: Seed) => Player;
  foundations?: typeof foundationsScreens[number];
  /** Opens what the screen hides behind a button, so its labels are checked too. */
  open?: (page: Page) => Promise<void>;
} & (
  { path: (data: Seed) => string; setup?: never }
  | { setup: (request: APIRequestContext) => Promise<{ player: Player; path: string }>; path?: never }
);

/** Retry uses the current review workspace without spending a try. */
const openReviewRetry = async (page: Page) => {
  await page.getByRole('region', { name: 'Your mistakes' })
    .getByRole('button', { name: 'Retry', exact: true }).first().click({ timeout: 30_000 });
  await expect(page.getByRole('region', { name: /^Retry \d/ })).toBeVisible();
  await expect(page.locator('main cg-board')).toHaveCount(1);
};
/** Opens the first famous game, whose questions sit beside its board. */
const openFamousGame = async (page: Page) => {
  await page.getByRole('region', { name: 'Famous games' }).getByRole('button').first().click({ timeout: 30_000 });
  await expect(page.getByTestId('famous-game-study').locator('.board-workspace')).toBeVisible({ timeout: 30_000 });
};
/** Opens a mistake retry without spending any of its lifetime attempts. */
const openMistakeRetry = async (page: Page) => {
  await page.getByRole('radio', { name: 'Your mistakes', exact: true }).check({ timeout: 30_000 });
  await page.getByRole('button', { name: /^Retry move / }).first().click({ timeout: 30_000 });
  await expect(page.getByRole('region', { name: /^Retry move / })).toBeVisible();
};

/** Opens a page of the design course. The first window adds the course; later windows of the player reuse it. */
const openCoursePage = (button: RegExp) => async (page: Page) => {
  await addDesignCourse(page, 'design-course-layout');
  await page.getByRole('main').getByRole('button', { name: button }).first().click();
  await expect(page.getByRole('button', { name: 'Back to lesson packs' })).toBeVisible();
};

/** Closing the retry restores the reading canvas on the setup screen. */
const closeMistakeRetry = async (page: Page) => {
  await openMistakeRetry(page);
  await page.getByRole('button', { name: 'Close retry' }).click({ timeout: 30_000 });
  await expect(page.getByRole('region', { name: /^Retry move / })).toHaveCount(0);
};

const SCREENS: Screen[] = [
  { name: 'today', path: () => '/', open: page => expect(page.getByRole('link', { name: 'See more' })).toBeVisible() },
  { name: 'play', path: () => '/play', board: true, open: async page => {
    await expect(page.locator('.play-setup cg-board')).toBeInViewport({ ratio: 1 });
    await expect(page.getByTestId('bot-level-select')).toBeInViewport({ ratio: 1 });
    await expect(page.getByTestId('start-btn')).toBeInViewport({ ratio: 1 });
  } },
  { name: 'play timed', path: () => '/play', board: true, open: async page => {
    await page.getByLabel('Time control').selectOption({ label: '5+0' });
    await page.getByTestId('start-btn').click();
    await expect(page.getByTestId('white-clock')).toBeVisible();
    for (const element of [page.getByTestId('white-clock'), page.getByTestId('black-clock'),
      ...['Hint', 'Take back', 'Resign'].map(name => page.getByRole('button', { name, exact: true }))]) {
      await expect(element).toBeInViewport({ ratio: 1 });
    }
    await expect(page.getByRole('button', { name: 'Take back', exact: true })).toHaveAccessibleDescription('You can’t take back in a timed game.');
  } },
  { name: 'games', path: () => '/games' },
  { name: 'review', path: data => '/games/' + data.games[0] + '/analysis', board: true },
  { name: 'review exact endgame', setup: seedEndgameReview, board: true,
    open: page => expect(page.getByText('Exact: winning → drawn')).toBeVisible() },
  { name: 'review online lookup', setup: seedOnlineLookupReview, board: true,
    open: page => expect(page.getByRole('button', { name: 'Send this move’s positions to look up the result online' })).toBeVisible() },
  { name: 'review retry', path: data => '/games/' + data.games[0] + '/analysis', board: true, open: openReviewRetry },
  { name: 'review mistake answer', path: data => `/games/${data.games[0]}/analysis?ply=25`, board: true, open: async page => {
    await openReviewRetry(page);
    await page.getByRole('button', { name: 'Show answer' }).click();
    await expect(page.getByTestId('mistake').getByRole('button', { name: 'See why' })).toBeVisible();
  } },
  { name: 'review experimental coach', path: data => `/games/${data.games[0]}/analysis?ply=25`, board: true, open: async page => {
    await page.evaluate(() => localStorage.setItem('spot64-experimental-coach', 'true'));
    await page.reload();
    await boardTool(page, 'Review', 'Explain my move');
    // Its own search can wait for the engine first.
    await expect(page.getByRole('region', { name: 'Experimental coach' }).getByRole('button', { name: 'Show on the board' }).first())
      .toBeVisible({ timeout: 60_000 });
  } },
  { name: 'analysis', path: () => '/analysis', board: true },
  { name: 'import', path: () => '/import' },
  { name: 'training', path: () => '/training', board: true },
  { name: 'puzzles', path: () => '/puzzles', board: true },
  { name: 'puzzles retry', path: () => '/puzzles', board: true, opensBoard: true, open: openMistakeRetry },
  { name: 'puzzles mistake answer', path: () => '/puzzles', board: true, opensBoard: true, open: async page => {
    await openMistakeRetry(page);
    await page.getByRole('button', { name: 'Show answer' }).click();
    await expect(page.getByTestId('explanation')).toBeVisible();
  } },
  { name: 'puzzles after retry', path: () => '/puzzles', open: closeMistakeRetry },
  { name: 'your-progress', path: () => '/profile', open: page => expect(page.getByRole('radio', { name: 'Phase' })).toBeVisible() },
  { name: 'library', path: () => '/library' },
  { name: 'library course text page', path: () => '/library', open: openCoursePage(/^Read What checkmate is/) },
  // The text page keeps the reading canvas; a lesson is a board page.
  { name: 'library course lesson', path: () => '/library', board: true, open: openCoursePage(/^Open Drive the king to the corner/) },
  { name: 'explorer', path: () => '/explorer' },
  { name: 'explorer family', path: () => '/explorer', board: true, open: async page => {
    await page.getByRole('list', { name: 'Opening families' }).getByRole('button').first().click();
    await expect(page.getByTestId('family-details')).toBeVisible();
  } },
  // The catalogue is a list; a game's study is the board page.
  { name: 'famous', path: () => '/famous' },
  { name: 'famous game', path: () => '/famous', board: true, open: openFamousGame },
  { name: 'settings', path: () => '/settings' },
  { name: 'settings piece choices', path: () => '/settings#settings-chessboard', open: async page => {
    await expect(page.getByRole('dialog', { name: 'Piece set' })).toBeVisible();
  } },
  { name: 'settings endgame tables confirmation', path: () => '/settings', open: async page => {
    await asDesktopApp(page);
    await page.reload();
    await expect(page.getByRole('group', { name: 'Updates', exact: true }).getByRole('button', { name: 'Update', exact: true })).toBeVisible();
    await page.getByRole('button', { name: 'Remove five-piece tables' }).click();
    await expect(page.getByRole('dialog', { name: 'Remove five-piece tables?' })).toBeVisible();
  } },
  { name: 'repertoires', path: () => '/repertoires' },
  { name: 'coach', path: () => '/coach', as: data => data.coach },
  ...blindTestScreens,
  ...foundationsScreens.map(screen => ({
    name: screen.name, path: () => '/foundations', board: screen.board, opensBoard: screen.name === 'foundations-example', foundations: screen,
  })),
];

type Check = 'text case' | 'text size' | 'empty block' | 'wide window' | 'board fit' | 'bar fit';
interface Known { screen: string; check: Check; sizes: Size[]; detail: RegExp; issue: string }

/** Failures with an open issue each. Remove an entry with the fix; a stale entry fails the check. */
const KNOWN: Known[] = [];

interface Problem { check: Check; detail: string }

/** Runs in the page: every check except the canvas width, which depends on the screen. */
function inspect({ emptyBlock, measure, properNames }: { emptyBlock: number; measure: number; properNames: string[] }) {
  const problems: { check: 'text case' | 'text size' | 'empty block' | 'wide window'; detail: string }[] = [];
  const visible = (element: Element) => {
    const box = element.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && element.checkVisibility({ visibilityProperty: true, opacityProperty: true });
  };
  const words = (element: Element) => (element as HTMLElement).innerText.trim().replace(/\s+/g, ' ');
  const where = (element: Element) => (element.querySelector('h1, h2, h3, h4, legend')?.textContent ?? element.getAttribute('aria-label')
    ?? element.closest('[aria-label]')?.getAttribute('aria-label') ?? '').toString().trim().slice(0, 40);
  // The class names a grid item steadily where its heading is content, such as a lesson's instruction.
  const kind = (element: Element) => `${element.tagName.toLowerCase()}${[...element.classList].map(name => `.${name}`).join('')}`;

  // Text case. A chess move or square (e4, Nf3, exd5, O-O) and listed proper names keep their own case.
  const move = /^(?:O-O(?:-O)?|[KQRBN]?[a-h]?[1-8]?x?[a-h][1-8](?:=[QRBN])?[+#]?)(?:\W|$)/;
  const labels = 'h1, h2, h3, h4, h5, h6, th, dt, legend, summary, caption, label, button, [role="tab"]';
  for (const element of document.querySelectorAll(labels)) {
    if (!visible(element) || element.closest('.cg-wrap, svg')) continue;
    const text = words(element);
    if (!/^\p{Ll}/u.test(text) || move.test(text) || properNames.some(name => text.startsWith(name))) continue;
    problems.push({ check: 'text case', detail: `"${text.slice(0, 50)}" (${element.tagName.toLowerCase()})` });
  }

  // Text size. Every text is a title, a heading, body or a note; moves follow the player's notation size.
  const root = getComputedStyle(document.documentElement);
  const pixels = (token: string) => parseFloat(root.getPropertyValue(token));
  const sizes = ['--type-title', '--type-heading', '--type-body', '--type-note'].map(pixels);
  const wrong = new Set<string>();
  for (const element of document.querySelectorAll<HTMLElement>('body *')) {
    if (element.closest('svg, script, style, select') || ![...element.childNodes].some(node => node.nodeType === Node.TEXT_NODE && node.textContent?.trim())) continue;
    const size = parseFloat(getComputedStyle(element).fontSize);
    if (sizes.includes(size) || !visible(element)) continue;
    if (size === pixels('--notation-size') && element.closest('[class*="notation"], .play-moves')) continue;
    wrong.add(`${size}px in ${kind(element)}`);
  }
  for (const detail of wrong) problems.push({ check: 'text size', detail });

  // Empty blocks. An item's visible extent is its own box when it paints a background or border,
  // otherwise its children's: a bare column of cards ends where its last card ends.
  const paints = (element: Element) => {
    const style = getComputedStyle(element);
    return style.backgroundImage !== 'none' || !/rgba\(0, 0, 0, 0\)|transparent/.test(style.backgroundColor)
      || parseFloat(style.borderTopWidth) > 0 || parseFloat(style.borderBottomWidth) > 0 || style.boxShadow !== 'none';
  };
  const bottom = (element: Element, depth = 0): number => {
    if (paints(element) || depth > 3 || !element.children.length) return element.getBoundingClientRect().bottom;
    const children = [...element.children].filter(visible);
    return children.length ? Math.max(...children.map(child => bottom(child, depth + 1))) : element.getBoundingClientRect().bottom;
  };
  for (const grid of document.querySelectorAll('main *')) {
    const style = getComputedStyle(grid);
    if (!style.display.includes('grid') || !visible(grid) || style.gridTemplateColumns.split(' ').length < 2) continue;
    const items = [...grid.children].filter(item => visible(item) && getComputedStyle(item).position !== 'sticky')
      .map(item => ({ item, top: Math.round(item.getBoundingClientRect().top), bottom: bottom(item) }));
    const rows = Map.groupBy(items, item => Math.round(item.top / 8));
    for (const row of rows.values()) {
      if (row.length < 2) continue;
      const lowest = Math.max(...row.map(item => item.bottom));
      for (const { item, bottom: end } of row) {
        if (lowest - end > emptyBlock) {
          problems.push({ check: 'empty block', detail: `${Math.round(lowest - end)}px under "${where(item)}" (${kind(item)} in ${kind(grid)})` });
        }
      }
    }
  }

  // Readable lines: no paragraph wider than the measure, in its own font's characters.
  for (const paragraph of document.querySelectorAll('main p')) {
    if (!visible(paragraph) || words(paragraph).length < measure) continue;
    const probe = document.createElement('span');
    probe.style.cssText = 'position:absolute;visibility:hidden;width:1ch';
    paragraph.append(probe);
    const characters = paragraph.getBoundingClientRect().width / probe.getBoundingClientRect().width;
    probe.remove();
    if (characters > measure + 0.5) {
      problems.push({ check: 'wide window', detail: `${Math.round(characters)}ch line in "${where(paragraph)}"` });
    }
  }
  return problems;
}

/** A fresh page at one size: phones get a touch screen, as in the access checks. */
async function open(browser: Browser, size: (typeof SIZES)[number], player: Player): Promise<Page> {
  const context = await browser.newContext({
    baseURL: test.info().project.use.baseURL, colorScheme: 'light', serviceWorkers: 'block', reducedMotion: 'reduce',
    viewport: { width: size.width, height: size.height }, hasTouch: 'touch' in size, deviceScaleFactor: 'touch' in size ? 3 : 1,
  });
  const page = await context.newPage();
  await signIn(page, player);
  return page;
}

for (const screen of SCREENS) {
  const check = async (browser: Browser, player: Player, visit: (page: Page) => Promise<unknown>) => {
    const known = KNOWN.filter(entry => entry.screen === screen.name);
    const listed = (problem: Problem, size: Size) => known.find(entry =>
      entry.check === problem.check && entry.sizes.includes(size) && entry.detail.test(problem.detail));
    const failures: string[] = [];
    for (const size of SIZES) {
      const page = await open(browser, size, player);
      try {
        await visit(page);
        await settle(page);
        await screen.open?.(page);
        const problems: Problem[] = await page.evaluate(inspect, { emptyBlock: EMPTY_BLOCK, measure: MEASURE, properNames: [...PROPER_NAMES] });
        if (size.width === 1440 && (screen.name === 'settings' || screen.name === 'settings endgame tables confirmation')) {
          const height = await page.evaluate(() => document.documentElement.scrollHeight);
          if (height > 1800) problems.push({ check: 'board fit', detail: `settings extends to ${height}px (limit 1800px)` });
        }
        if (size.width >= WIDE_WINDOW) {
          const canvas = await page.locator('.app-canvas').first().evaluate(element => element.getBoundingClientRect().width);
          if (screen.board && canvas < WIDE_CANVAS) problems.push({ check: 'wide window', detail: `board page canvas ${Math.round(canvas)}px of ${size.width}px` });
          if (!screen.board && canvas > TEXT_CANVAS) problems.push({ check: 'wide window', detail: `text page canvas ${Math.round(canvas)}px of ${size.width}px` });
        }
        if (screen.board) {
          const squareWidth = await page.evaluate(() => {
            const board = document.querySelector('main cg-container');
            return board ? board.getBoundingClientRect().width * devicePixelRatio / 8 : null;
          });
          if (squareWidth !== null && Math.abs(squareWidth - Math.round(squareWidth)) > 0.01) {
            problems.push({ check: 'board fit', detail: `a square takes ${squareWidth} device pixels` });
          }
        }
        if (screen.board && !('touch' in size)) {
          const { missing, above, overflow, unused } = await page.evaluate(({ floor, opened }) => {
            // A board that opened below other content sits in a board anchor that holds the focus, and the
            // page has scrolled to it (useBoardFit).
            const boards = ':is(.coach-board__frame, .play-setup__board)';
            const region = document.activeElement?.closest<HTMLElement>('main [data-board-anchor]');
            const focused = region?.querySelector<HTMLElement>(boards);
            // A screen that opens a board must show it in a focused anchor; the page's first board is another board.
            if (opened && !focused) return { missing: true, above: 0, overflow: 0, unused: 0 };
            const frame = focused ?? document.querySelector<HTMLElement>(`main ${boards}`);
            const column = frame?.closest<HTMLElement>('.board-workspace__board');
            const end = column?.getClientRects().length ? column : frame;
            if (!end || !frame) return { missing: false, above: 0, overflow: 0, unused: 0 };
            const styles = getComputedStyle(end);
            const below = (parseFloat(styles.getPropertyValue('--shell-clearance')) || 0) + (parseFloat(styles.getPropertyValue('--page-padding')) || 0);
            // Where the page shows the board: the unscrolled position for a page's first board, the scrolled one for an opened board.
            const box = end.getBoundingClientRect();
            const overflow = Math.round(box.bottom + (focused ? 0 : window.scrollY) + below - window.innerHeight);
            // An opened board sized from its unscrolled position stays at the floor however tall the window.
            // The room it leaves is measured with its region at the window's top, where the page can scroll it.
            const atFloor = region && focused && frame.getBoundingClientRect().width <= floor + 1;
            const room = atFloor ? window.innerHeight - below - (parseFloat(getComputedStyle(region).scrollMarginTop) || 0)
              - (box.bottom - region.getBoundingClientRect().top) : 0;
            return { missing: false, above: focused ? Math.round(-box.top) : 0, overflow, unused: Math.round(room) };
          }, { floor: BOARD_FLOOR, opened: screen.opensBoard ?? false });
          if (missing) problems.push({ check: 'board fit', detail: 'no board in a focused board anchor after the board opened' });
          if (above > 0) problems.push({ check: 'board fit', detail: `the board's column starts ${above}px above the window` });
          if (overflow > 0) problems.push({ check: 'board fit', detail: `the board's column ends ${overflow}px too low for the window` });
          if (unused > UNUSED) problems.push({ check: 'board fit', detail: `the board stays at the ${BOARD_FLOOR}px floor with ${unused}px of the window unused under its column` });
        }
        if (size.name === 'phone' && (screen.name === 'puzzles' || screen.name === 'training')) {
          const controls = screen.name === 'puzzles'
            ? ['Black to move|White to move', 'Hint', 'Show solution']
            : [undefined, 'Hint', 'Skip'];
          const targets = [
            controls[0] ? page.getByRole('heading', { name: new RegExp(controls[0]) }) : page.getByTestId('lesson-instruction'),
            page.getByTestId(screen.name === 'puzzles' ? 'puzzle-board' : 'lesson-board').locator('cg-board'),
            ...controls.slice(1).map(name => page.getByRole('button', { name, exact: true })),
          ];
          for (const target of targets) {
            const visible = await target.evaluate(element => {
              const box = element.getBoundingClientRect();
              const bottom = parseFloat(getComputedStyle(document.documentElement).scrollPaddingBlockEnd);
              return box.height > 0 && box.y >= 0 && box.bottom <= innerHeight - bottom;
            }).catch(() => false);
            if (!visible) problems.push({ check: 'first view', detail: `${target} is not fully visible on opening` });
          }
        }
        if ('touch' in size) {
          const outside = await page.evaluate(() => [...document.querySelectorAll<HTMLElement>('.replay-rail > button')]
            .filter(button => button.getClientRects().length > 0)
            .filter(button => { const box = button.getBoundingClientRect(); return box.left < -0.5 || box.right > window.innerWidth + 0.5; })
            .map(button => button.getAttribute('aria-label') ?? button.textContent?.trim() ?? ''));
          if (outside.length) problems.push({ check: 'bar fit', detail: `${outside.join(', ')} past the window's edge` });
        }
        const unexpected = [...new Set(problems.filter(problem => !listed(problem, size.name)).map(problem => `${size.name}, ${problem.check}: ${problem.detail}`))];
        const stale = known.filter(entry => entry.sizes.includes(size.name) && !problems.some(problem => listed(problem, size.name) === entry))
          .map(entry => `${size.name}, ${entry.check} ${entry.detail} is listed for ${entry.issue} but no longer happens; remove this size or the entry from KNOWN`);
        if (unexpected.length) {
          // A file in the test's output folder, so CI's artifact holds it whatever the reporter.
          const picture = test.info().outputPath(`${size.name.replace(' ', '-')}.png`);
          await page.screenshot({ path: picture, fullPage: true });
          await test.info().attach(size.name, { path: picture, contentType: 'image/png' });
        }
        failures.push(...unexpected, ...stale);
      } finally {
        await page.context().close();
      }
    }
    expect(failures).toEqual([]);
  };

  const { setup, path, foundations } = screen;
  if (setup) {
    test(screen.name, async ({ browser, request }) => {
      // Seeding analyses a game before the four sizes are checked.
      test.slow();
      const seeded = await setup(request);
      await check(browser, seeded.player, page => page.goto(seeded.path));
    });
  } else {
    test(screen.name, async ({ browser, data, request }) => {
      if (foundations) {
        test.setTimeout(FOUNDATIONS_TEST_MS);
        const seeded = await designFoundations(request, data.player);
        await check(browser, seeded.player, page => visitFoundations(page, foundations, seeded));
      } else {
        test.slow();
        await check(browser, screen.as?.(data) ?? data.player, page => page.goto(path(data)));
      }
    });
  }
}
