import { expect, test } from '@playwright/test';
import { mockTodayReports, prepareToday } from './today';
import { onboardingFixture } from '../../src/components/strength.test-fixtures';

const gameId = '00000000-0000-0000-0000-000000000001';
// Hanging piece has the lower mastery in the weekly report below; the order follows the games alone.
const countedPatterns = {
  player_id: 'player-1', minimum_occurrences: 3, eligible_game_count: 25, recent_game_count: 20, provisional: [], status: 'no_recurring_diagnosis',
  recurring_diagnoses: [], study_units: {}, skill_moves: {},
  recent_mistakes: [{ concept: 'tactics.pin', name: 'Pin', games: 6 }, { concept: 'board_awareness.hanging_piece', name: 'Hanging piece', games: 2 }],
};

test('first visit creates a named player once and opens Today', async ({ page }) => {
  await mockTodayReports(page);
  await page.route('**/v1/players/*/onboarding', route => route.fulfill({ json: onboardingFixture }));
  await page.route('**/v1/puzzles/active', route => route.fulfill({ json: {
    status: 'empty', run: null, message: 'Import puzzles to begin.',
    daily: { utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true, overdue_count: 0,
      total: 0, completed: 0, remaining: 0, actual_mix: { due: 0, weak: 0, exploration: 0 }, message: '' },
    streak: { current: 0, best: 0, reset_reason: null },
  } }));
  const registrations: Array<{ id: string; display_name: string }> = [];
  await page.route('**/v1/players', async route => {
    const player = route.request().postDataJSON() as { id: string; display_name: string };
    registrations.push(player);
    await route.fulfill({ json: { ...player, preferences: {}, access_token: 'named-token' } });
  });
  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Welcome to Spot64' })).toBeVisible();
  expect(registrations).toHaveLength(0);
  await page.getByLabel('Display name').fill('Ada');
  await page.getByRole('button', { name: 'Start learning' }).click();
  await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible();
  await expect(page.locator('main').getByRole('heading', { level: 2 })).toHaveText(['Your starting point', 'Your next step']);
  await expect(page.getByRole('region', { name: 'Your next step' }).getByRole('button', { name: /^Play/ })).toBeVisible();
  expect(registrations).toHaveLength(1);
  expect(registrations[0].display_name).toBe('Ada');
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Today', exact: true })).toBeVisible();
  await expect(page.getByLabel('Display name')).toHaveCount(0);
  expect(registrations).toHaveLength(1);
});

test('Today links an analysed game and uses skill names rather than codes', async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/players/*/games*', route => route.fulfill({ json: {
    items: [{ id: gameId, white: 'Ada', black: 'Bot', result: '0-1', date: '', created_at: '', diagnosis_count: 1 }], next_cursor: null,
  } }));
  await page.route('**/v1/reports/weekly?*', route => route.fulfill({ json: {
    player_id: 'player-1', games_played: 1, active_concepts_observed: 2,
    active_mastery: [
      { concept_code: 'tactics.pin', name: 'Pin', mastery: 0.8 },
      { concept_code: 'board_awareness.hanging_piece', name: 'Hanging piece', mastery: 0.2 },
    ], top_recurring_diagnosis: null,
  } }));
  await page.route('**/v1/players/*/patterns', route => route.fulfill({ json: countedPatterns }));
  await page.route(`**/v1/games/${gameId}/positions`, route => route.fulfill({ json: [] }));
  await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
  await page.goto('/');
  await expect(page.getByLabel('Today in figures')).toContainText(/Spot64 puzzle rating\s*1200\s*Provisional, 0 rated puzzles/);
  await expect(page.getByText('3 of 10 completed · 7 remaining · 2 overdue reviews')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Start puzzles' })).toHaveAttribute('href', '/puzzles');
  await expect(page.getByRole('listitem').filter({ hasText: /^(Hanging piece|Pin) in / })).toHaveText(['Pin in 6 of your last 20 games', 'Hanging piece in 2 of your last 20 games']);
  await expect(page.locator('main')).not.toContainText('board_awareness.hanging_piece');
  await expect(page.locator('main')).not.toContainText('tactics.pin');
  await page.getByRole('link', { name: 'Review this game' }).click();
  await expect(page).toHaveURL(`/games/${gameId}/analysis`);
  await expect(page.getByRole('heading', { name: 'Game review' })).toBeVisible();
});

for (const width of [1280, 390]) {
  test(`Today orders panels and keeps rows aligned at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await prepareToday(page);
    let isNew = true;
    await page.route('**/v1/players/*/onboarding', route => route.fulfill({ json: { ...onboardingFixture, status: isNew ? 'pending' : 'completed' } }));
    await page.route('**/v1/puzzles/active', route => route.fulfill({ json: {
      status: isNew ? 'empty' : 'idle', run: null, message: '',
      daily: { utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true, overdue_count: 0,
        total: isNew ? 0 : 10, completed: 0, remaining: isNew ? 0 : 10, actual_mix: { due: 0, weak: 0, exploration: 0 }, message: '' },
      streak: { current: 0, best: 0, reset_reason: null },
    } }));
    await page.route('**/v1/players/*/games*', route => route.fulfill({ json: {
      items: isNew ? [] : [{ id: gameId, white: 'Ada', black: 'Bot', result: '1-0', date: '', created_at: '', diagnosis_count: 1 }], next_cursor: null,
    } }));
    await page.route('**/v1/reports/weekly?*', route => route.fulfill({ json: {
      player_id: 'player-1', games_played: isNew ? 0 : 1, active_concepts_observed: isNew ? 0 : 1, top_recurring_diagnosis: null,
      active_mastery: isNew ? [] : [{ concept_code: 'tactics.pin', name: 'Pin', mastery: 0.8 }],
    } }));
    await page.route('**/v1/players/*/patterns', route => isNew ? route.fallback() : route.fulfill({ json: countedPatterns }));
    await page.goto('/');
    await expect(page.locator('main').getByRole('heading', { level: 2 })).toHaveText(['Your starting point', 'Your next step']);
    const assessment = (await page.getByRole('region', { name: 'Your starting point' }).boundingBox())!;
    const next = (await page.getByRole('region', { name: 'Your next step' }).boundingBox())!;
    expect(next.y).toBeGreaterThanOrEqual(assessment.y + assessment.height);
    isNew = false;
    await page.reload();
    await expect(page.locator('main').getByRole('heading', { level: 2 })).toHaveText(['Your next step', 'Your latest game', 'Your puzzle practice', 'Skills to practise']);
    const practice = (await page.getByRole('region', { name: 'Your puzzle practice' }).boundingBox())!;
    const skills = (await page.getByRole('region', { name: 'Skills to practise' }).boundingBox())!;
    if (width > 767) {
      expect(practice.y).toBeCloseTo(skills.y);
      expect(practice.height).toBeCloseTo(skills.height);
    } else {
      expect(skills.y).toBeGreaterThanOrEqual(practice.y + practice.height);
      expect(practice.width).toBeCloseTo(skills.width);
    }
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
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
      await expect(page.getByRole('heading', { name: 'Your next step' })).toBeVisible();
      await expect(page.getByRole('region', { name: 'Recurring pattern' })).toHaveCount(0);
      expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
      await testInfo.attach(`today-${width}-${colorScheme}`, { body: await page.screenshot({ fullPage: true }), contentType: 'image/png' });
      const nav = page.getByRole('navigation', { name: 'Main navigation' });
      // A phone keeps four places in view; the others are behind More.
      const phonePlaces = ['Today', 'Play', 'Review', 'Puzzles'];
      const openPlace = async (label: string) => {
        if (width < 768 && !phonePlaces.includes(label)) await nav.getByRole('button', { name: 'More', exact: true }).click();
        await nav.getByRole('button', { name: label, exact: true }).click();
      };
      // On a phone, the visible sign of a place in the closed sheet is the More control.
      const expectActive = async (label: string) => {
        await expect(nav.getByRole('button', { name: label, exact: true, includeHidden: true })).toHaveAttribute('aria-current', 'page');
        if (width >= 768) return;
        const more = nav.getByRole('button', { name: 'More', exact: true });
        await expect(more).toBeVisible();
        await expect(more).toHaveAttribute('aria-expanded', 'false');
        if (phonePlaces.includes(label)) await expect(more).not.toHaveAttribute('aria-current');
        else await expect(more).toHaveAttribute('aria-current', 'true');
      };
      for (const [label, route, heading] of [
        ['Play', '/play', 'Play against Spot64'],
        ['Review', '/games', 'Your games'],
        ['Train', '/training', 'Train'],
        ['Coach', '/coach', 'Coach'],
        ['Today', '/', 'Today'],
      ]) {
        await openPlace(label);
        await expect(page).toHaveURL(route);
        await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
        await expectActive(label);
      }
      await openPlace('Profile');
      await expect(page).toHaveURL('/profile');
      await expect(page.getByTestId('profile-screen')).toBeVisible();
      await expectActive('Profile');
      for (const [label, route, heading] of [
        ['Opening Explorer', '/explorer', 'Opening Explorer'],
        ['Famous games', '/famous', 'Famous games'],
      ]) {
        await openPlace('Library');
        await page.getByRole('button', { name: label, exact: true }).click();
        await expect(page).toHaveURL(route);
        await expect(page.getByRole('heading', { name: heading, exact: true })).toBeVisible();
        await expectActive('Library');
      }
      await openPlace('Library');
      await page.getByRole('button', { name: 'Import games', exact: true }).click();
      await expect(page).toHaveURL('/import');
      await expect(page.getByTestId('pgn-import')).toBeVisible();
      await expectActive('Review');
      await expect(page.getByRole('navigation', { name: 'Review navigation' }).getByRole('button', { name: 'Import games', exact: true })).toBeVisible();
      await openPlace('Review');
      await page.getByRole('button', { name: 'Analysis Board', exact: true }).click();
      await expect(page).toHaveURL('/analysis');
      await expect(page.getByRole('heading', { name: 'Analysis Board' })).toBeVisible();
      await page.goto('/not-built');
      await expect(page.getByTestId('not-found')).toHaveText('Page not found');
    });
  }
}
