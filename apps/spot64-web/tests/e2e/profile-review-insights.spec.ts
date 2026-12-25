import { expect, test } from '@playwright/test';
import { makeGameReview } from '../../src/components/review.test-fixtures';
import { insightsFixture } from '../../src/components/profile.test-fixtures';
import { strengthFixture } from '../../src/components/strength.test-fixtures';
import { prepareToday } from './today';
import { reviewBoardStatus } from './game-analysis';

test.beforeEach(async ({ page }) => { await prepareToday(page); });

test('progress without figures offers just one action', async ({ page }) => {
  await page.route('**/v1/players/*/insights', route => route.fulfill({ json: { ...insightsFixture,
    overall: { label: 'Overall', accuracy: null, scored_moves: 0, eligible_moves: 0 }, phases: [], colours: [], openings: [],
    time_pressure: { share: null, pressure_moves: 0, valid_clock_moves: 0, eligible_moves: 0 },
  } }));
  await page.route('**/v1/players/*/strength', route => route.fulfill({ json: {
    ...strengthFixture, puzzle_rated_count: 0, puzzle_events: [], bot_cohorts: [],
  } }));
  await page.goto('/profile');
  const main = page.getByRole('main');
  await expect(main.getByRole('heading', { name: 'Not enough games yet' })).toBeVisible();
  await expect(main.getByRole('link')).toHaveCount(1);
  await main.getByRole('link', { name: 'Play a game' }).click();
  await expect(page).toHaveURL('/play');
});

test('Profile shows accuracy in plain words and never loads the evidence list', async ({ page }) => {
  let evidenceRequests = 0;
  await page.route('**/v1/players/*/progress', route => route.fulfill({ json: { player_id: 'player-1', skills: [] } }));
  await page.route('**/v1/players/*/evidence', route => { evidenceRequests += 1; return route.fulfill({ json: { player_id: 'player-1', evidence_items: [] } }); });
  await page.goto('/profile');
  await expect(page.getByRole('row', { name: /Opening 86\.0% 5 of 8/ })).toBeVisible();
  await page.getByRole('radio', { name: 'Opening' }).check();
  await expect(page.getByRole('row', { name: /Caro-Kann Defense Not enough games yet/ })).toBeVisible();
  await page.getByText('More progress', { exact: true }).click();
  await expect(page.getByText('Time pressure: 50.0% of your moves (2 of 4).')).toBeVisible();
  expect(evidenceRequests).toBe(0);
});

test('Good moment selects the actual board while mistake retries remain available', async ({ page }) => {
  const gameId = '11111111-1111-4111-8111-111111111111';
  const review = makeGameReview({ game_id: gameId, good_moments: [{
    ply: 7, san: 'Qxf7#', skill_id: 'threat_processing.missed_check',
    explanation: 'The stored source analysis proves mate.', line: ['h5f7'],
  }] });
  await page.route(`**/v1/games/${gameId}/review`, route => route.fulfill({ json: review }));
  await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
  await page.goto(`/games/${gameId}/analysis`);
  await page.getByTestId('review-move-7').click();
  await expect(page.getByTestId('review-move-7')).toHaveAttribute('aria-current', 'step');
  await expect(reviewBoardStatus(page)).toContainText('4. Qxf7#');
  const board = page.getByTestId('review-board');
  await expect.poll(() => board.locator('piece.white.queen').evaluateAll(pieces =>
    pieces.some(piece => (piece as HTMLElement & { cgKey?: string }).cgKey === 'f7'),
  )).toBe(true);
  await expect(page.getByRole('region', { name: 'Your mistakes' })).toContainText('The stored source analysis proves mate.');
  await page.getByRole('radio', { name: /^2[.] Bc4/ }).check();
  await expect(page.getByRole('button', { name: 'Retry', exact: true })).toBeVisible();
  await expect(page.getByTestId('review-move-3')).toHaveAttribute('aria-current', 'step');
});
