import { readFileSync } from 'node:fs';
import { expect, test, type Page } from '@playwright/test';
import { prepareToday } from './today';

const script = readFileSync(new URL('../../../spot64-desktop/src-tauri/src/control.js', import.meta.url), 'utf8');

async function action(page: Page, name: string, from: string, to: string) {
  const args = JSON.stringify([name, from, to]);
  return JSON.parse(await page.evaluate<string>(`(${script})(...${args})`));
}

test('desktop move entry submits a legal move and only confirms the resulting position', async ({ page }) => {
  await prepareToday(page);
  await page.addInitScript(() => localStorage.setItem('spot64_active_play_session_id', 'control-move'));
  const session = { id: 'control-move', player_id: 'player-1', game_id: 'control-game',
    player_color: 'white', coach_mode: false, assistance_modes: [], opponent_config: {}, status: 'active' };
  await page.route('**/v1/play-sessions/control-move', route => route.fulfill({ json: session }));
  await page.route('**/v1/games/control-game', route => route.fulfill({ json: { id: 'control-game', pgn: '*', result: '*' } }));
  const moves: string[] = [];
  await page.route('**/v1/play-sessions/control-move/moves', route => {
    moves.push(route.request().postDataJSON().move);
    return route.fulfill({ json: { opponent_move: 'e7e5', status: 'active' } });
  });
  await page.goto('/play');
  await expect(page.getByTestId('chessground-board')).toHaveAttribute('aria-busy', 'false');
  expect(await action(page, 'move-piece', 'e2', 'e4')).toEqual({ value: 'White pawn' });
  expect(await action(page, 'move-piece', 'e3', 'e4')).toEqual({ error: 'There is no piece on the starting square' });
  await action(page, 'enter-move', 'e2', 'e5');
  expect(await action(page, 'move-arrived', 'e2', 'e5')).toEqual({ value: null });
  expect(await action(page, 'enter-move', 'e2', 'e4')).toEqual({ value: 'White pawn' });
  await expect.poll(() => action(page, 'move-arrived', 'e2', 'e4')).toEqual({ value: 'White pawn' });
  expect(moves).toEqual(['e2e4']);
});
