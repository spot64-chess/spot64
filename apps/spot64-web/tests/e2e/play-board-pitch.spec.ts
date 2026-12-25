import { expect, test, type Locator, type Page } from '@playwright/test';
import { movePiece } from './board';
import { prepareToday } from './today';

// #51: a board of whole-pixel squares (a multiple of 8 px) keeps every piece and
// last-move mark centred in its square. WebKit draws each piece at a whole pixel.
const SIZES = [
  { width: 960, height: 600 },
  { width: 1000, height: 640 },
  { width: 1440, height: 900 },
  { width: 1920, height: 1080 },
];

async function mockGame(page: Page): Promise<void> {
  let playerId = 'player-1';
  let moves = 0;
  const session = () => ({
    id: 'session-1', game_id: 'game-1', player_id: playerId, player_color: 'white', opponent_config: {},
    status: 'active', coach_mode: false, assistance_modes: [],
  });
  await page.route('**/v1/players', async route => {
    const { id } = route.request().postDataJSON() as { id: string };
    await route.fulfill({ json: { id, preferences: {}, access_token: 'token-1' } });
  });
  await page.route('**/v1/play-sessions', async route => {
    ({ player_id: playerId } = route.request().postDataJSON() as { player_id: string });
    await route.fulfill({ json: session() });
  });
  await page.route('**/v1/play-sessions/session-1', route => route.fulfill({ json: session() }));
  await page.route('**/v1/games/game-1', route => route.fulfill({
    json: { id: 'game-1', pgn: moves ? '1. e4 e5 *' : '*', white: playerId, black: 'Stockfish', result: '*' },
  }));
  await page.route('**/v1/play-sessions/session-1/moves', async route => {
    moves += 1;
    await route.fulfill({ json: { opponent_move: 'e7e5', status: 'active' } });
  });
  await page.route('**/v1/analysis/position/health', route => route.fulfill({ status: 404, json: { detail: 'Not found' } }));
}

/** The board's width, and the largest distance of a piece or mark from its square on the board's 8 × 8 grid. */
async function pitch(board: Locator): Promise<{ width: number; height: number; pieces: number; marks: number; offset: number }> {
  return board.evaluate(element => {
    const bounds = element.getBoundingClientRect();
    const square = bounds.width / 8;
    const items = [...element.querySelectorAll('piece:not(.ghost), square.last-move')];
    let offset = 0;
    for (const item of items) {
      const box = item.getBoundingClientRect();
      const column = (box.left - bounds.left) / square;
      const row = (box.top - bounds.top) / square;
      offset = Math.max(offset, Math.abs(column - Math.round(column)) * square, Math.abs(row - Math.round(row)) * square,
        Math.abs(box.width - square), Math.abs(box.height - square));
    }
    return {
      width: bounds.width, height: bounds.height, offset,
      pieces: element.querySelectorAll('piece:not(.ghost)').length, marks: element.querySelectorAll('square.last-move').length,
    };
  });
}

function expectWholeSquares(measured: Awaited<ReturnType<typeof pitch>>, label: string): void {
  expect(measured.width % 8, `${label}: board width ${measured.width} px is a multiple of 8 px`).toBe(0);
  expect(measured.height, `${label}: square board`).toBe(measured.width);
  expect(measured.offset, `${label}: largest piece or mark offset`).toBeLessThanOrEqual(0.5);
}

// Measure settled geometry, not the intermediate position of an animating piece.
test.use({ reducedMotion: 'reduce' });
test.beforeEach(async ({ page }) => { await prepareToday(page); });

for (const size of SIZES) {
  test(`the Play board has whole-pixel squares before and during a game, ${size.width} px`, async ({ page }) => {
    await page.setViewportSize(size);
    await mockGame(page);
    await page.goto('/');
    await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Play', exact: true }).click();

    const setup = page.locator('.play-setup__board cg-board');
    await expect(setup.locator('piece')).toHaveCount(32);
    const before = await pitch(setup);
    expect(before.pieces).toBe(32);
    expectWholeSquares(before, 'setup board');

    await page.getByTestId('start-btn').click();
    await expect(page.getByTestId('session-info')).toContainText('Status: active');
    const wrap = page.getByTestId('chessground-board');
    const board = wrap.locator('cg-board');
    await movePiece(page, wrap, 'e2', 'e4');
    await expect(page.getByText('e5', { exact: true }).and(page.locator('.play-moves__san'))).toBeVisible();
    await expect(async () => {
      const during = await pitch(board);
      expect(during.pieces).toBe(32);
      expect(during.marks).toBe(2);
      expectWholeSquares(during, 'game board');
    }).toPass();
  });
}
