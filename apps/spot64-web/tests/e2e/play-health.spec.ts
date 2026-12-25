import { expect, test, type Page } from '@playwright/test';
import { Chess } from 'chess.js';
import { movePiece } from './board';
import { prepareToday } from './today';
import type { HealthMeterRead, PositionHealthRead } from '../../src/api/types';

const GROUPS = ['king safety', 'material', 'threats', 'piece placement', 'mobility', 'pawn structure', 'passed pawns', 'space'];
const meter = (health: number, level: HealthMeterRead['level']): HealthMeterRead =>
  ({ health, level, trend: 'steady', terms: [] });

// The learner's king safety reads low once the opponent has replied 1...e5.
function healthFor(fen: string): PositionHealthRead {
  const replied = new Chess(fen).history().length === 0 && fen.includes('4p3');
  return {
    fen, learner: 'white',
    overall: { key: 'Overall', name: 'overall', learner: meter(0.6, 'fair'), opponent: meter(0.6, 'fair') },
    groups: GROUPS.map((name, index) => ({
      key: name, name,
      learner: index === 0 && replied ? meter(0.2, 'low') : meter(0.8, 'good'),
      opponent: meter(0.8, 'good'),
    })),
    outcome: null,
  };
}

type Calls = { health: string[]; previous: (string | null)[]; counted: string[] };

async function startGame(page: Page): Promise<Calls> {
  const calls: Calls = { health: [], previous: [], counted: [] };
  let playerId = 'player-1';
  let moves = 0;
  const session = () => ({
    id: 'session-1', game_id: 'game-1', player_id: playerId, player_color: 'white', opponent_config: {},
    status: 'active', coach_mode: false, assistance_modes: calls.counted.length ? ['hint'] : [],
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
  await page.route('**/v1/analysis/position/health', async route => {
    const { fen, previous_fen } = route.request().postDataJSON() as { fen: string; previous_fen: string | null };
    calls.health.push(fen);
    calls.previous.push(previous_fen);
    await route.fulfill({ json: healthFor(fen) });
  });
  await page.route('**/v1/play-sessions/session-1/health-hint', async route => {
    const { fen } = route.request().postDataJSON() as { fen: string };
    calls.counted.push(fen);
    await route.fulfill({ json: { fen, generation: 1, assistance_modes: ['hint'] } });
  });
  await page.goto('/');
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Play', exact: true }).click();
  await page.getByTestId('start-btn').click();
  await expect(page.getByTestId('session-info')).toContainText('Status: active');
  const tools = page.getByRole('button', { name: 'Tools', exact: true });
  await expect(tools).toHaveAttribute('aria-expanded', 'false');
  expect(calls.health).toEqual([]);
  await tools.click();
  return calls;
}

const AFTER_E4 = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1';
const AFTER_E5 = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2';

test.beforeEach(async ({ page }) => { await prepareToday(page); });

test('the meters show during play, update after both moves, name no move and do not count as a hint', async ({ page }) => {
  const calls = await startGame(page);
  const meters = page.getByRole('region', { name: 'Position meters' });
  await expect(page.getByTestId('play-health-setting')).toBeChecked();
  await expect(page.getByTestId('play-health-counts')).not.toBeChecked();
  await expect(meters.getByRole('img', { name: 'You king safety: good' })).toBeVisible();

  await movePiece(page, page.getByTestId('chessground-board'), 'e2', 'e4');
  await expect(meters.getByRole('img', { name: 'You king safety: low' })).toBeVisible();
  // A reading after the learner's move and after the reply, each against the position before it.
  const last = calls.health.indexOf(AFTER_E5);
  expect(calls.previous[last]).toBe(AFTER_E4);
  expect(calls.previous[calls.health.indexOf(AFTER_E4)]).toBe(new Chess().fen());
  // No move, square or engine line appears in the meters.
  await expect(meters).not.toContainText(/\b[KQRBN]?[a-h][1-8]\b/);
  expect(calls.counted).toEqual([]);
});

test('a bar runs under the bot’s name while it thinks', async ({ page }) => {
  await page.emulateMedia({ reducedMotion: 'no-preference' });
  await startGame(page);
  const reply = Promise.withResolvers<void>();
  await page.route('**/v1/play-sessions/session-1/moves', async route => {
    await reply.promise;
    await route.fulfill({ json: { opponent_move: 'e7e5', status: 'active' } });
  });
  await movePiece(page, page.getByTestId('chessground-board'), 'e2', 'e4');
  const strip = page.locator('.play-strip[data-thinking]');
  await expect.poll(() => strip.evaluate(element => getComputedStyle(element, '::after').opacity)).toBe('1');
  expect(await strip.evaluate(element => getComputedStyle(element, '::after').animationName)).toContain('ui-wait-run');
  reply.resolve();
  await expect(strip).toHaveCount(0);
});

test('turned off, the meters are gone and stay gone after a reload', async ({ page }) => {
  const calls = await startGame(page);
  await page.getByTestId('play-health-setting').uncheck();
  await expect(page.getByTestId('position-health')).toHaveCount(0);
  const before = calls.health.length;
  await movePiece(page, page.getByTestId('chessground-board'), 'e2', 'e4');
  await expect.poll(() => page.getByTestId('chessground-board').locator('piece').evaluateAll(pieces =>
    pieces.map(piece => (piece as HTMLElement & { cgKey?: string }).cgKey).includes('e5'))).toBe(true);
  expect(calls.health.length).toBe(before);
  await page.reload();
  await expect(page.getByTestId('session-info')).toContainText('Status: active');
  await expect(page.getByRole('button', { name: 'Tools', exact: true })).toHaveAttribute('aria-expanded', 'true');
  await expect(page.getByTestId('play-health-setting')).toBeVisible();
  await expect(page.getByTestId('play-health-setting')).not.toBeChecked();
  await expect(page.getByTestId('position-health')).toHaveCount(0);
});

test('counted as a hint, each position on the learner\'s move is recorded once', async ({ page }) => {
  const calls = await startGame(page);
  await page.getByTestId('play-health-counts').check();
  await expect.poll(() => calls.counted).toEqual([new Chess().fen()]);
  await movePiece(page, page.getByTestId('chessground-board'), 'e2', 'e4');
  await expect.poll(() => calls.counted).toEqual([new Chess().fen(), AFTER_E5]);
});

test('counted as a hint, a position that cannot be recorded shows no meters and the learner can still move', async ({ page }) => {
  await startGame(page);
  await page.route('**/v1/play-sessions/session-1/health-hint', route =>
    route.fulfill({ status: 409, json: { detail: 'PlaySession position changed' } }));
  await page.getByTestId('play-health-counts').check();
  await expect(page.getByTestId('position-health-error')).toContainText('The meters stay hidden');
  const meters = page.getByRole('region', { name: 'Position meters' });
  await expect(meters.getByRole('img')).toHaveCount(0);
  await movePiece(page, page.getByTestId('chessground-board'), 'e2', 'e4');
  await expect(page.getByTestId('session-info')).toContainText('Status: active');
  await expect.poll(() => page.getByTestId('chessground-board').locator('piece').evaluateAll(pieces =>
    pieces.map(piece => (piece as HTMLElement & { cgKey?: string }).cgKey).includes('e5'))).toBe(true);
});
