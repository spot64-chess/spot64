import { expect, test } from '@playwright/test';
import { movePiece } from './board';
import { prepareToday } from './today';
import type { PuzzleRunRead } from '../../src/api/types';

const SETUP = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1';
const REPLY = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2';
const FINISH = 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3';

// Only already-played moves cross the boundary. The test backend keeps its source line private.
test('navigates to puzzles, rejects a wrong move, resumes hints on reload, plays automatic replies and solves', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await prepareToday(page);
  let run: PuzzleRunRead = { run_id: 'run-1', puzzle_id: 'puzzle-1', fen: SETUP, setup: 'e2e4',
    played_moves: [], cursor: 0, revision: 0, wrong_attempts: 0, maximum_wrong_attempts: 3,
    state: 'active', hint_step: 0, hints: [],
    mode: 'daily', theme: null, streak: { current: 0, best: 0, reset_reason: null },
    selection_reason: 'exploration', widening: '200', rated: true,
    daily: { utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
      overdue_count: 0, total: 1, completed: 0, remaining: 1,
      actual_mix: { due: 0, weak: 0, exploration: 1 }, message: 'Daily set reserved.' } };
  await page.route('**/v1/puzzles/modes', route => route.fulfill({
    json: { themes: ['fork'], streak: run.streak },
  }));
  const mutations: { path: string; body: Record<string, unknown> }[] = [];
  let openings = 0;
  let started = false;
  await page.route('**/v1/puzzles/{runs,active,opening}**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path === '/v1/puzzles/active') {
      await route.fulfill({ json: { status: 'idle', run: null, daily: run.daily, streak: run.streak, message: '' } });
      return;
    }
    if (path === '/v1/puzzles/opening') {
      openings++;
      expect(request.method()).toBe('GET');
      expect(request.postData()).toBeNull();
      const preview = started ? null : { puzzle_id: run.puzzle_id, fen: SETUP, setup: run.setup };
      await route.fulfill({ json: { status: 'ready', preview, run: started ? run : null, daily: run.daily, streak: run.streak, message: '' } });
      return;
    }
    if (path === '/v1/puzzles/runs' && request.method() === 'POST') {
      expect(request.postDataJSON()).toEqual({ mode: 'daily', expected_puzzle_id: run.puzzle_id });
      expect(started).toBe(false);
      started = true;
      await route.fulfill({ json: { status: 'ready', run, daily: run.daily, streak: run.streak, message: '' } });
      return;
    }
    if (request.method() === 'GET') {
      await route.fulfill({ json: run });
      return;
    }
    const body = request.postDataJSON() as Record<string, unknown>;
    mutations.push({ path, body });
    expect(body.expected_cursor).toBe(run.cursor);
    expect(body.expected_revision).toBe(run.revision);
    expect(body).not.toHaveProperty('player_id');
    if (path.endsWith('/hints')) {
      expect(body.step).toBe(1);
      run = { ...run, revision: run.revision + 1, hint_step: 1,
        hints: [{ step: 1, text: 'Inspect the central pawns.', visualizations: [] }] };
    } else if (path.endsWith('/moves') && body.move === 'a7a6') {
      run = { ...run, revision: run.revision + 1, wrong_attempts: run.wrong_attempts + 1 };
    } else if (path.endsWith('/moves') && body.move === 'e7e5' && run.cursor === 0) {
      run = { ...run, fen: REPLY, cursor: 2, revision: run.revision + 1,
        played_moves: ['e7e5', 'g1f3'], hints: [], hint_step: 0 };
    } else if (path.endsWith('/moves') && body.move === 'b8c6' && run.cursor === 2) {
      run = { ...run, fen: FINISH, cursor: 3, revision: run.revision + 1,
        played_moves: ['e7e5', 'g1f3', 'b8c6'], state: 'solved' };
    } else {
      throw new Error(`Unexpected puzzle mutation ${path}: ${JSON.stringify(body)}`);
    }
    await route.fulfill({ json: run });
  });

  await page.goto('/');
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Puzzles', exact: true }).click();
  await expect(page).toHaveURL(/\/puzzles$/);
  await expect(page.getByRole('heading', { name: 'Puzzles', exact: true })).toBeVisible();
  const board = page.getByTestId('puzzle-board');
  await expect(board).toHaveClass(/orientation-black/);
  await expect(page.getByRole('heading', { name: 'Black to move', exact: true })).toBeVisible();
  const lastTry = page.getByText('Last try.', { exact: true });
  await expect(lastTry).toHaveCount(0);
  await expect(board.locator('square.last-move')).toHaveCount(2);
  // The development entrypoint double-mounts effects under React StrictMode.
  await expect.poll(() => openings).toBeGreaterThan(0);
  expect(started).toBe(false);
  expect(mutations).toEqual([]);

  await movePiece(page, board, 'a7', 'a6');
  await expect(page.getByRole('region', { name: 'Move feedback' })).toBeVisible();
  await expect(lastTry).toHaveCount(0);
  expect(run.cursor).toBe(0);
  expect(run.fen).toBe(SETUP);
  await expect.poll(() => board.locator('piece.black.pawn').evaluateAll(pieces =>
    pieces.some(piece => (piece as HTMLElement & { cgKey?: string }).cgKey === 'a6'),
  )).toBe(true);
  const tryAgain = page.getByRole('button', { name: 'Try again', exact: true });
  await tryAgain.click();
  await expect.poll(() => board.locator('piece.black.pawn').evaluateAll(pieces =>
    pieces.some(piece => (piece as HTMLElement & { cgKey?: string }).cgKey === 'a7'),
  )).toBe(true);
  await movePiece(page, board, 'a7', 'a6');
  await expect(lastTry).toBeVisible();
  await tryAgain.click();
  await page.getByRole('button', { name: 'Hint', exact: true }).click();
  await expect(page.getByText('Inspect the central pawns.', { exact: true })).toBeVisible();

  await page.reload();
  await expect(page.getByText('Inspect the central pawns.', { exact: true })).toBeVisible();
  await expect(lastTry).toBeVisible();
  await expect(board).toHaveClass(/orientation-black/);
  expect(started).toBe(true);
  expect(mutations).toHaveLength(3);

  // e7 is still occupied after the rejected move; after acceptance the board must
  // include White's automatic Nf3 reply before Black can play the next source move.
  await movePiece(page, board, 'e7', 'e5');
  await expect.poll(() => run.cursor).toBe(2);
  await expect(page.getByText('Inspect the central pawns.', { exact: true })).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Hint', exact: true })).toBeEnabled();
  await expect.poll(() => board.locator('piece.white.knight').evaluateAll(pieces =>
    pieces.some(piece => (piece as HTMLElement & { cgKey?: string }).cgKey === 'f3'),
  )).toBe(true);
  await expect(board).toHaveClass(/orientation-black/);
  await page.reload();
  await expect(lastTry).toBeVisible();
  await expect.poll(() => board.locator('piece.white.knight').evaluateAll(pieces =>
    pieces.some(piece => (piece as HTMLElement & { cgKey?: string }).cgKey === 'f3'),
  )).toBe(true);
  expect(started).toBe(true);
  expect(mutations).toHaveLength(4);
  await movePiece(page, board, 'b8', 'c6');
  await expect(page.getByRole('heading', { name: 'Puzzle solved', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Next puzzle', exact: true })).toBeEnabled();
  const panel = page.getByRole('region', { name: 'Current puzzle', exact: true });
  await expect(panel.getByText('How this works', { exact: true })).toBeInViewport({ ratio: 1 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollHeight - innerHeight)).toBeLessThanOrEqual(1);
  expect(mutations.filter(item => item.path.endsWith('/moves')).map(item => item.body)).toEqual([
    { expected_cursor: 0, expected_revision: 0, move: 'a7a6' },
    { expected_cursor: 0, expected_revision: 1, move: 'a7a6' },
    { expected_cursor: 0, expected_revision: 3, move: 'e7e5' },
    { expected_cursor: 2, expected_revision: 4, move: 'b8c6' },
  ]);
});
