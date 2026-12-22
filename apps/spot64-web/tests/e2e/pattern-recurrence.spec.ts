import { expect, test } from '@playwright/test';
import { prepareToday } from './today';
import type { PlayerRecurrenceReport } from '../../src/api/types';
import { mistakeRates } from '../../src/components/mistakeRates.test-fixtures';
import { conceptResultsFixture } from '../../src/components/conceptResults.test-fixtures';

for (const colorScheme of ['light', 'dark'] as const) {
  test(`idea details open with the keyboard at 390px in ${colorScheme}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme });
    await prepareToday(page);
    await page.route('**/v1/players/*/progress', route => route.fulfill({ json: { player_id: 'player-1', skills: [] } }));
    await page.route('**/v1/players/*/concepts', route => route.fulfill({ json: {
      ...conceptResultsFixture,
      player_id: 'player-1',
      concepts: conceptResultsFixture.concepts.map(concept => ({
        ...concept,
        credits: concept.credits.map(part => ({ ...part, latest: part.latest.map(move => ({ ...move, opponent: 'LongUnbrokenOpponentName'.repeat(5) })) })),
      })),
    } }));
    await page.goto('/profile');
    const panel = page.getByRole('region', { name: 'What you know' });
    const summary = panel.locator('summary').filter({ hasText: 'Fork' });
    const goodMove = panel.getByRole('link', { name: /Move 7 as Black, Nxd2/ });
    await expect(goodMove).toBeHidden();
    await summary.press('Enter');
    await expect(goodMove).toBeVisible();
    await expect(goodMove).toHaveAttribute('href', '/games/review-game/analysis?ply=14');
    await summary.press('Tab');
    await expect(goodMove).toBeFocused();
    expect(await panel.evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true);
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  });
}

const report: PlayerRecurrenceReport = {
  mistake_rates: mistakeRates(),
  player_id: 'player-1', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20,
  coverage: { owned_saved_games: 6, ambiguous_played_time: 2 },
  caveat: 'Descriptive association only, not causal. 95% Wilson intervals assume independent owner moves; moves within games are correlated.',
  patterns: [{ code: 'threat_processing.missed_capture', name: 'Missed capture',
    provisional: false, first_training_at: '2026-10-10T12:00:00Z', status: 'comparison', reason: 'Enough analysed games.',
    before: { candidate_games: 3, games: 3, owner_moves: 60, occurrences: 21, per_100_moves: 35, wilson_95_per_100: [24.16, 47.63], excluded: {} },
    after: { candidate_games: 4, games: 3, owner_moves: 60, occurrences: 3, per_100_moves: 5, wilson_95_per_100: [1.72, 13.7], excluded: { unsupported_candidate_evidence: 1 } },
  }],
};

test('Progress comparison, local retry and insufficient evidence preserve Profile', async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/players/*/progress', route => route.fulfill({ json: { player_id: 'player-1', skills: [] } }));
  await page.route('**/v1/players/*/evidence', route => route.fulfill({ json: { player_id: 'player-1', evidence_items: [] } }));
  let state: 'error' | 'comparison' | 'insufficient' = 'error';
  await page.route('**/v1/players/*/progress/pattern-recurrence', route => {
    if (state === 'error') return route.fulfill({ status: 503, json: { detail: 'Temporarily unavailable' } });
    const row = report.patterns[0];
    return route.fulfill({ json: state === 'comparison' ? report : { ...report, patterns: [{
      ...row, status: 'not_enough_games', reason: 'Not enough games with supported evidence.',
      before: { ...row.before, games: 2, owner_moves: 40, occurrences: 14, per_100_moves: null, wilson_95_per_100: null, excluded: { unsupported_candidate_evidence: 1 } },
      after: { ...row.after, per_100_moves: null, wilson_95_per_100: null },
    }] } });
  });
  await page.goto('/profile');
  const progress = page.getByRole('region', { name: 'Before and after practice', exact: true });
  await expect(progress.getByRole('alert')).toContainText('Pattern comparison unavailable');
  await expect(page.getByRole('heading', { name: 'Profile', level: 1 })).toBeVisible();
  state = 'comparison';
  await progress.getByRole('button', { name: 'Try again' }).click();
  await expect(progress.getByText('35 → 5 times per 100 moves')).toBeVisible();
  await expect(progress.getByRole('meter', { name: 'Before practice' })).toBeVisible();
  await expect(progress.getByRole('meter', { name: 'After practice' })).toBeVisible();
  const interval = progress.getByText('95% Wilson interval: 24.16–47.63 per 100 moves');
  await expect(interval).toBeHidden();
  await progress.getByText('How this is counted').click();
  await expect(interval).toBeVisible();
  await expect(progress.getByText('Ambiguous played time: 2')).toBeVisible();
  state = 'insufficient';
  await progress.getByRole('button', { name: 'Refresh' }).click();
  await expect(progress.getByRole('region', { name: 'Missed capture' })).toHaveText('Missed capture · Before: 2 of 3 games · After: 3 of 3 games');
  await expect(progress.getByRole('meter')).toHaveCount(0);
  await progress.getByText('How this is counted').click();
  await expect(progress.getByText('Unsupported candidate evidence: 1')).toHaveCount(2);
  await expect(page.getByRole('heading', { name: 'Profile', level: 1 })).toBeVisible();
});

test('recurrence retries without requesting the Profile evidence list', async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/players/*/progress', route => route.fulfill({ json: { player_id: 'player-1', skills: [] } }));
  let evidenceRequests = 0;
  await page.route('**/v1/players/*/evidence', route => {
    evidenceRequests++;
    return route.fulfill({ status: 503, json: { detail: 'Evidence unavailable' } });
  });
  let recurrenceFailed = true;
  await page.route('**/v1/players/*/progress/pattern-recurrence', route => route.fulfill(recurrenceFailed
    ? { status: 503, json: { detail: 'Temporarily unavailable' } }
    : { json: report }));
  await page.goto('/profile');
  const progress = page.getByRole('region', { name: 'Before and after practice', exact: true });
  await expect(progress.getByRole('alert')).toContainText('Pattern comparison unavailable');
  recurrenceFailed = false;
  await progress.getByRole('button', { name: 'Try again' }).click();
  await expect(progress.getByText('35 → 5 times per 100 moves')).toBeVisible();
  await expect(progress).toHaveCount(1);
  expect(evidenceRequests).toBe(0);
});
