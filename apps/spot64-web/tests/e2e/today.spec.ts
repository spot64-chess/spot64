import { expect, test } from '@playwright/test';
import { prepareToday } from './today';
import { makeGameReview } from '../../src/components/review.test-fixtures';

const gameId = '00000000-0000-0000-0000-000000000001';
const game = { id: gameId, white: 'player-1', black: 'Bot', result: '0-1', diagnosis_count: 3, pgn: '1. e4 e5 0-1',
  date: '2026-11-13', created_at: '2026-11-13T12:00:00Z', variant: 'chess' };

test('the first finished game opens on the first mistake', async ({ page }) => {
  await prepareToday(page);
  await page.addInitScript(() => localStorage.setItem('spot64_active_play_session_id', 'first-game'));
  const session = { id: 'first-game', player_id: 'player-1', game_id: gameId, player_color: 'white',
    opponent_config: {}, status: 'active', pgn: game.pgn, clock: null, sparring: null, coach_mode: false, assistance_modes: [] };
  const review = makeGameReview({ game_id: gameId });
  review.moves[2].band = 'mistake';
  await page.route('**/v1/play-sessions/first-game', route => route.fulfill({ json: session }));
  await page.route('**/v1/play-sessions/first-game/resign', route => route.fulfill({ json: { ...session, status: 'completed', result: '0-1' } }));
  await page.route(`**/v1/games/${gameId}`, route => route.fulfill({ json: game }));
  await page.route(`**/v1/games/${gameId}/review`, route => route.fulfill({ json: review }));
  await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
  await page.route('**/v1/players/*/games*', route => route.fulfill({ json: { items: [game], next_cursor: null } }));
  await page.goto('/play');
  await page.getByRole('button', { name: 'Resign', exact: true }).click();
  await page.getByRole('button', { name: 'Resign game', exact: true }).click();
  await expect(page).toHaveURL(`/games/${gameId}/analysis?ply=3`);
  await expect(page.getByTestId('review-move-3')).toHaveAttribute('aria-current', 'step');
});

for (const [width, height] of [[1440, 900], [960, 800], [390, 844], [320, 640]]) {
  test(`Today fits and offers four actions at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height });
    await prepareToday(page);
    await page.route('**/v1/players/*/games*', route => route.fulfill({ json: { items: [game], next_cursor: null } }));
    await page.route(`**/v1/games/${gameId}`, route => route.fulfill({ json: game }));
    await page.route(`**/v1/games/${gameId}/review`, route => route.fulfill({ json: { moves: [{ ply: 1, san: 'e4' }] } }));
    await page.route('**/v1/puzzles/mistakes?*', route => route.fulfill({ json: {
      items: [{ game_id: gameId, lesson_id: 'lesson-1', ply: 1, due: true, attempts_remaining: 1 }], has_more: false,
    } }));
    await page.goto('/');
    const main = page.locator('main');
    await expect(main.getByRole('heading', { level: 2 })).toHaveText(['Your game', 'Today’s lesson', 'Today’s puzzle', 'Your progress']);
    await expect(main.getByRole('link', { name: 'Review' })).toHaveAttribute('href', `/games/${gameId}/analysis`);
    await expect(main.getByRole('link', { name: 'Practise' })).toHaveAttribute('href', `/puzzles?lesson=lesson-1&game=${gameId}`);
    await expect(main.getByRole('button', { name: 'Solve' })).toBeVisible();
    await expect(main.getByRole('link', { name: 'See more' })).toHaveAttribute('href', '/profile');
    await expect(main.getByRole('listitem')).toHaveCount(4);
    for (const name of ['Review', 'Practise', 'See more']) {
      await expect(main.getByRole('link', { name })).toHaveCSS('text-decoration-line', 'none');
    }
    const board = (await main.locator('.today-board').boundingBox())!;
    if (width >= 960) {
      expect(board.width).toBeCloseTo(440);
      const lastLine = (await main.getByRole('listitem').last().boundingBox())!;
      expect(lastLine.y + lastLine.height).toBeCloseTo(board.y + board.height);
    } else {
      expect(board.width).toBeLessThan(100);
    }
    await expect(main.getByRole('listitem').last()).not.toContainText('Puzzle rating');
    const sizes = await page.evaluate(() => ({ actual: document.documentElement.scrollHeight, expected: innerHeight,
      horizontal: document.documentElement.scrollWidth - innerWidth }));
    expect(sizes.horizontal).toBeLessThanOrEqual(0);
    if (width !== 320) expect(sizes.actual).toBe(sizes.expected);
    await main.getByRole('link', { name: 'See more' }).click();
    await expect(page.getByRole('heading', { level: 1, name: 'Your progress' })).toBeVisible();
    await expect(main.getByRole('table')).toHaveCount(1);
    await main.getByRole('radio', { name: 'Colour' }).check();
    await expect(main.getByRole('table', { name: 'Accuracy by colour' })).toBeVisible();
    await expect(main.locator('details').filter({ hasText: 'How this works' })).not.toHaveAttribute('open', '');
  });
}

for (const width of [1280, 390]) {
  for (const colorScheme of ['light', 'dark'] as const) {
    test(`shell navigation at ${width}px in ${colorScheme}`, async ({ page }, testInfo) => {
      await page.setViewportSize({ width, height: 900 });
      await page.emulateMedia({ colorScheme });
      await prepareToday(page);
      await page.route('**/v1/learning/session?*', route => route.fulfill({ json: { session_id: 'study-1', lessons: [], move_choices: {}, contexts: {}, attempts_used: {}, explanation_outcomes: {}, explanation_sentences: {} } }));
      await page.route('**/v1/players/*/progress', route => route.fulfill({ json: { player_id: 'player-1', skills: [] } }));
      await page.route('**/v1/coaches/*/dashboard', route => route.fulfill({ json: { coach_id: 'player-1', students: [] } }));
      await page.route('**/v1/content/famous-games', route => route.fulfill({ json: [] }));
      await page.goto('/');
      await expect(page.getByRole('link', { name: 'Play your first game' })).toBeVisible();
      await expect(page.getByRole('region', { name: 'Recurring pattern' })).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await testInfo.attach(`today-${width}-${colorScheme}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
      await page.route('**/v1/players/*/games*', route => route.fulfill({ json: { items: [game], next_cursor: null } }));
      await page.route(`**/v1/games/${gameId}`, route => route.fulfill({ json: game }));
      const nav = page.getByRole('navigation', { name: 'Main navigation' });
      const openPlace = (label: string) => nav.getByRole('button', { name: label, exact: true }).click();
      const expectActive = (label: string) => expect(nav.getByRole('button', { name: label, exact: true })).toHaveAttribute('aria-current', 'page');
      for (const [label, route, heading] of [
        ['Play', '/play', 'Play a bot'],
        ['Review', '/games', 'Your games'],
        ['Train', '/training', 'Train'],
        ['Puzzles', '/puzzles', 'Puzzles'],
        ['Settings', '/settings', 'Settings'],
        ['Today', '/', 'Today'],
      ]) {
        await openPlace(label);
        await expect(page).toHaveURL(route);
        await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
        await expectActive(label);
      }
      await page.getByRole('link', { name: 'See more' }).click();
      await expect(page).toHaveURL('/profile');
      await expect(page.getByTestId('profile-screen')).toBeVisible();
      await expectActive('Today');
      await openPlace('Settings');
      await page.getByRole('link', { name: 'Open students', exact: true }).click();
      await expect(page).toHaveURL('/coach');
      await expectActive('Settings');
      for (const [label, route, heading] of [
        ['Opening Explorer', '/explorer', 'Opening Explorer'],
        ['Famous games', '/famous', 'Famous games'],
      ]) {
        await openPlace('Train');
        await page.getByRole('link', { name: 'Library', exact: true }).click();
        await page.getByRole('link', { name: label, exact: true }).click();
        await expect(page).toHaveURL(route);
        await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
        await expectActive('Train');
      }
      await openPlace('Review');
      await page.getByRole('link', { name: 'Import games', exact: true }).click();
      await expect(page).toHaveURL('/import');
      await expect(page.getByTestId('pgn-import')).toBeVisible();
      await expectActive('Review');
      await page.getByRole('main').getByRole('link', { name: 'Review', exact: true }).click();
      await page.getByRole('link', { name: 'Analyse a position', exact: true }).click();
      await expect(page).toHaveURL('/analysis');
      await expect(page.getByRole('heading', { name: 'Analysis board' })).toBeVisible();
      await page.goto('/not-built');
      await expect(page.getByTestId('not-found')).toHaveText('Page not found');
    });
  }
}
