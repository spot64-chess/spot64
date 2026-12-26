import type { Page } from '@playwright/test';
import { onboardingFixture, strengthFixture } from '../../src/components/strength.test-fixtures';
import { insightsFixture } from '../../src/components/profile.test-fixtures';
import { mistakeRates, recurrenceReport } from '../../src/components/mistakeRates.test-fixtures';

export async function mockTodayReports(page: Page): Promise<void> {
  await page.route('**/v1/players/*/concepts', route => route.fulfill({ json: {
    player_id: 'player-1', minimum_results: 5, decay_days: 90, concepts: [],
  } }));
  await page.route('**/v1/players/*/progress/pattern-recurrence', route => route.fulfill({ json: recurrenceReport({
    player_id: 'player-1', mistake_rates: mistakeRates({ games: 0, moves: 0, rates: [] }),
  }) }));
  await page.route('**/v1/blind-test', route => route.fulfill({ json: { offer: null, rest: null, test: null } }));
  await page.route('**/v1/blind-test/result', route => route.fulfill({ json: null }));
  await page.route('**/v1/players/*/insights', route => route.fulfill({ json: insightsFixture }));
  await page.route('**/v1/players/*/onboarding', route => route.fulfill({ json: { ...onboardingFixture, status: 'not_offered' } }));
  await page.route('**/v1/players/*/strength', route => route.fulfill({ json: strengthFixture }));
  await page.route('**/v1/players/*/bot-choice', route => {
    const body: unknown = route.request().postDataJSON();
    if (!body || typeof body !== 'object' || !('bot_level' in body) || typeof body.bot_level !== 'number') {
      return route.fulfill({ status: 422, json: { detail: 'Invalid bot level' } });
    }
    return route.fulfill({ json: { ...onboardingFixture, manual_bot_level: body.bot_level, preferred_bot_level: body.bot_level } });
  });
  const daily = {
    utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
    overdue_count: 2, total: 10, completed: 3, remaining: 7,
    actual_mix: { due: 4, weak: 5, exploration: 1 },
    message: "Today's stable set resets at 00:00 UTC.",
  };
  await page.route('**/v1/puzzles/daily', route => route.fulfill({ json: daily }));
  await page.route('**/v1/puzzles/active', route => route.fulfill({ json: {
    status: 'idle', run: null, daily, streak: { current: 0, best: 0, reset_reason: null }, message: 'Choose a practice mode, then Start.',
  } }));
  await page.route('**/v1/players/*/habit', route => route.fulfill({ json: {
    utc_day: '2026-11-13', goal: 3, qualifying_solves: 0, remaining: 3,
    pending_goal: null, pending_effective_day: null, current_streak: 0, best_streak: 0,
    reset_at: '2026-11-14T00:00:00Z', day_status: 'in_progress', days: [], targets: [],
    supply: { remaining_daily_slots: 7, eligible_lesson_retries: 0, extra_modes_available: false }, evidence_limits: '',
  } }));
  await page.route('**/v1/puzzles/modes', route => route.fulfill({ json: {
    themes: [], streak: { current: 0, best: 0, reset_reason: null },
  } }));
  await page.route('**/v1/bots', route => route.fulfill({ json: [
    { level: 1, name: 'Beginner fixture', description: 'A friendly opponent' },
  ] }));
  await page.route('**/v1/players/*/games*', route => route.fulfill({ json: { items: [], next_cursor: null } }));
  await page.route('**/v1/reports/weekly?*', route => route.fulfill({ json: {
    player_id: 'player-1', games_played: 0, active_concepts_observed: 0,
    active_mastery: [], top_recurring_diagnosis: null,
  } }));
  await page.route('**/v1/players/*/patterns', route => route.fulfill({ json: {
    player_id: 'player-1', minimum_occurrences: 3, eligible_game_count: 0, recent_game_count: 0, provisional: [], recent_mistakes: [], status: 'insufficient_data', recurring_diagnoses: [],
  } }));
}

export async function prepareToday(page: Page): Promise<void> {
  await page.addInitScript(() => {
    if (!localStorage.getItem('spot64_player_id')) {
      localStorage.setItem('spot64_player_id', 'player-1');
      localStorage.setItem('spot64_player_token:player-1', 'test-token');
    }
  });
  await mockTodayReports(page);
}
