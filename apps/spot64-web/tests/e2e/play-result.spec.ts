import { expect, test } from '@playwright/test';
import { prepareToday } from './today';

for (const width of [1440, 390]) {
  test(`Play uses the stored name and announces a finished review at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await prepareToday(page);
    const gameId = '00000000-0000-4000-8000-000000000053';
    const session = { id: 'review-progress', player_id: 'player-1', game_id: gameId, player_color: 'white',
      opponent_config: {}, status: 'active', coach_mode: false, assistance_modes: [] };
    let registrations = 0;
    let status = 'pending';
    await page.route('**/v1/players', route => {
      registrations++;
      return route.fulfill({ status: 409 });
    });
    await page.route('**/v1/play-sessions', route => route.fulfill({ json: session }));
    await page.route('**/v1/play-sessions/review-progress/moves', route => route.fulfill({
      json: { opponent_move: 'e7e5', status: 'active' },
    }));
    await page.route('**/v1/play-sessions/review-progress/resign', route => route.fulfill({
      json: { ...session, status: 'completed' },
    }));
    await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status } }));

    await page.goto('/play');
    await expect(page.getByTestId('start-btn')).toBeEnabled();
    await expect(page.getByRole('textbox', { name: /display name/i })).toHaveCount(0);
    await page.getByTestId('start-btn').click();
    await expect(page.getByTestId('session-info')).toContainText('Status: active');
    expect(registrations).toBe(0);
    const move = page.getByRole('textbox', { name: 'Move (UCI or SAN)' });
    await move.fill('e4');
    await move.press('Enter');
    await expect(page.getByTestId('chessground-board-san-move-list')).toContainText('e5');
    await page.getByRole('button', { name: 'Resign', exact: true }).click();
    await page.getByRole('button', { name: 'Resign game', exact: true }).click();

    const result = page.getByTestId('game-result');
    await expect(result.getByRole('link', { name: 'Review game' })).toBeVisible();
    status = 'running';
    await expect(result.getByText('Your review is ready.')).toHaveCount(0);
    status = 'completed';
    await expect(result.getByText('Your review is ready.')).toBeVisible();
    await expect(result.getByRole('link', { name: 'Review game' })).toHaveAttribute('href', `/games/${gameId}/analysis`);
    await expect(result.getByRole('button', { name: 'New game' })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBe(true);
  });
}
