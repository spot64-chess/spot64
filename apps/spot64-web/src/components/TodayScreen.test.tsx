import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type * as ClientModule from '../api/client';
import type { HabitSummaryRead, PatternsReport, PuzzleDailyRead, PuzzleRunRead, WeeklyReport } from '../api/types';
import { TodayScreen } from './TodayScreen';
import { onboardingFixture } from './strength.test-fixtures';

vi.mock('../api/client', async importOriginal => {
  const actual = await importOriginal<typeof ClientModule>();
  return { ...actual, getActivePlayerId: () => 'player-1', ensurePlayerAuthorization: async () => 'player-1',
    ApiClient: { ...actual.ApiClient, getPlayerGames: vi.fn(), getWeeklyReport: vi.fn(), getPlayerPatterns: vi.fn(),
      getActivePuzzleRun: vi.fn(), getPlayerOnboarding: vi.fn(), updatePlayerOnboarding: vi.fn(),
      getPlayerHabit: vi.fn(), getPuzzleModes: vi.fn(), startPuzzleRun: vi.fn() } };
});

const daily: PuzzleDailyRead = {
  utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
  overdue_count: 0, total: 0, completed: 0, remaining: 0,
  actual_mix: { due: 0, weak: 0, exploration: 0 }, message: 'No puzzle supply.',
};
const streak = { current: 0, best: 0, reset_reason: null };
const weekly: WeeklyReport = {
  player_id: 'player-1', games_played: 0, active_concepts_observed: 0, active_mastery: [], top_recurring_diagnosis: null,
};
const patterns: PatternsReport = {
  player_id: 'player-1', minimum_occurrences: 3, eligible_game_count: 0, recent_game_count: 0, provisional: [], recent_mistakes: [], status: 'insufficient_data', recurring_diagnoses: [], study_units: {}, skill_moves: {},
};
const habit: HabitSummaryRead = {
  utc_day: daily.utc_day, goal: 3, qualifying_solves: 0, remaining: 3,
  pending_goal: null, pending_effective_day: null, current_streak: 0, best_streak: 0,
  reset_at: '2026-11-14T00:00:00Z', day_status: 'in_progress',
  days: [{ utc_day: daily.utc_day, goal: 3, qualifying_solves: 0, met: false, withdrawn_sources: 0 }],
  supply: { remaining_daily_slots: 0, eligible_lesson_retries: 0, extra_modes_available: false },
  targets: [], evidence_limits: 'Only qualifying results count.',
};
const pattern = {
  diagnosis: 'tactics.pin', name: 'Pin', template: 'A pinned piece cannot move.', occurrence_count: 3,
  game_ids: ['one', 'two', 'three'], evidence_references: [], total_occurrences: 3, scored_occurrences: 3, observed_loss: 0.2,
  practice_themes: [], supporting_moves: [],
};
const game = { id: 'game-1', white: 'Ada', black: 'Bot', result: '1-0', date: '', created_at: '', diagnosis_count: 1, variant: 'chess' };

beforeEach(() => {
  vi.setSystemTime(new Date('2026-11-13T12:00:00Z'));
  vi.clearAllMocks();
  vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [], next_cursor: null });
  vi.mocked(ApiClient.getWeeklyReport).mockResolvedValue(weekly);
  vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue(patterns);
  vi.mocked(ApiClient.getPlayerOnboarding).mockResolvedValue(onboardingFixture);
  vi.mocked(ApiClient.getActivePuzzleRun).mockResolvedValue({ status: 'empty', run: null, daily, streak, message: '' });
  vi.mocked(ApiClient.getPlayerHabit).mockResolvedValue(habit);
  vi.mocked(ApiClient.getPuzzleModes).mockResolvedValue({ themes: [], streak });
});
afterEach(() => vi.useRealTimers());

const panelHeadings = () => screen.getAllByRole('heading', { level: 2 }).map(heading => heading.textContent);

async function showToday() {
  const navigate = vi.fn();
  render(<TodayScreen onNavigate={navigate} />);
  await screen.findByRole('heading', { name: 'Your next step' });
  await act(async () => {});
  return navigate;
}

describe('Today', () => {
  it('puts the new player’s assessment first, offers one next step and hides empty progress', async () => {
    const navigate = await showToday();
    expect(panelHeadings()).toEqual(['Your starting point', 'Your next step']);
    expect(screen.getByRole('radio', { name: 'Not sure' })).toBeChecked();
    const next = within(screen.getByRole('region', { name: 'Your next step' }));
    expect(next.getAllByRole('button')).toHaveLength(1);
    fireEvent.click(next.getByRole('button', { name: /^Play/ }));
    expect(navigate).toHaveBeenCalledWith('/play');
    expect(screen.queryByLabelText('Today in figures')).not.toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Continue puzzles' })).not.toBeInTheDocument();
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });

  it.each(['completed', 'skipped'] as const)('puts the next step before games and progress for a %s introduction', async status => {
    vi.mocked(ApiClient.getPlayerOnboarding).mockResolvedValue({ ...onboardingFixture, status });
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [game], next_cursor: null });
    vi.mocked(ApiClient.getWeeklyReport).mockResolvedValue({ ...weekly, games_played: 1, active_concepts_observed: 1,
      active_mastery: [{ concept_code: 'tactics.pin', name: 'Pin', mastery: 0.3 }] });
    vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue({ ...patterns, eligible_game_count: 5, recent_game_count: 5, provisional: [],
      recent_mistakes: [{ concept: 'tactics.pin', name: 'Pin', games: 3 }], status: 'recurring_diagnosis', recurring_diagnoses: [pattern] });
    vi.mocked(ApiClient.getPlayerHabit).mockResolvedValue({ ...habit, qualifying_solves: 1, remaining: 2 });
    vi.mocked(ApiClient.getActivePuzzleRun).mockResolvedValue({ status: 'idle', run: null, daily: { ...daily, rating: 1216, rated_count: 1, total: 10, remaining: 10 }, streak, message: '' });
    const navigate = await showToday();
    expect(panelHeadings()).toEqual(['Your next step', 'Your latest game', 'Your puzzle practice', 'Skills to practise', 'Your daily goal', 'Recurring pattern']);
    expect(screen.getByRole('region', { name: 'Skills to practise' })).toHaveTextContent('Pin in 3 of your last 5 games');
    const figures = screen.getByLabelText('Today in figures');
    expect(screen.getByRole('heading', { name: 'Your latest game' }).compareDocumentPosition(figures) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(figures).toHaveTextContent('Games in the last seven days1');
    expect(figures).toHaveTextContent('Puzzle rating1216 after 1 puzzle');
    expect(screen.getByRole('link', { name: 'Start puzzles' })).toHaveAttribute('href', '/puzzles');
    expect(screen.queryByRole('link', { name: 'Continue puzzles' })).not.toBeInTheDocument();
    fireEvent.click(within(screen.getByRole('region', { name: 'Your next step' })).getByRole('button', { name: /^Train/ }));
    expect(navigate).toHaveBeenCalledWith('/training');
  });

  it.each([
    ['a mistake in the list', { recent_mistakes: [{ concept: 'tactics.pin', name: 'Pin', games: 3 }], status: 'no_recurring_diagnosis' as const }],
    ['only the recurring pattern', { recent_mistakes: [], status: 'recurring_diagnosis' as const, recurring_diagnoses: [pattern] }],
  ])('explains a provisional mark on %s, in the one place for rules', async (_name, found) => {
    vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue({ ...patterns, eligible_game_count: 5, recent_game_count: 5,
      provisional: ['tactics.pin'], ...found });
    vi.mocked(ApiClient.getPlayerHabit).mockResolvedValue({ ...habit, qualifying_solves: 1, remaining: 2 });
    await showToday();
    expect(screen.getAllByText(/Pin \(provisional\)/)).toHaveLength(1);
    const [rules, ...others] = screen.getAllByText('How this works');
    expect(others).toEqual([]);
    expect(rules.closest('details')).toHaveTextContent('A position counts once a day.');
    expect(rules.closest('details')).toHaveTextContent('passed Spot64’s accuracy check');
  });

  it('counts no mistakes before three analysed games', async () => {
    vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue({ ...patterns, eligible_game_count: 2, recent_game_count: 2, provisional: [],
      recent_mistakes: [{ concept: 'tactics.pin', name: 'Pin', games: 1 }] });
    await showToday();
    const skills = screen.getByRole('region', { name: 'Skills to practise' });
    expect(skills).toHaveTextContent('Not enough games yet. Spot64 counts mistakes once 3 games are analysed.');
    expect(skills).not.toHaveTextContent('Pin');
  });

  it.each([
    [0, /^Review/, '/games/game-1/analysis'],
    [1, /^Train/, '/training'],
  ] as const)('suggests the next step for a pending player whose latest game has %s lessons', async (diagnosis_count, label, path) => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [{ ...game, diagnosis_count }], next_cursor: null });
    const navigate = await showToday();
    expect(panelHeadings()).toEqual(['Your starting point', 'Your next step', 'Your latest game']);
    expect(screen.queryByText('Play your first game against Spot64')).not.toBeInTheDocument();
    fireEvent.click(within(screen.getByRole('region', { name: 'Your next step' })).getByRole('button', { name: label }));
    expect(navigate).toHaveBeenCalledWith(path);
  });

  it('keeps Play, Train and Review available when reports fail to load', async () => {
    vi.mocked(ApiClient.getWeeklyReport).mockRejectedValueOnce(new Error('Offline'));
    const navigate = vi.fn();
    render(<TodayScreen onNavigate={navigate} />);
    expect(await screen.findByRole('alert')).toHaveTextContent("Today’s reports could not load: Couldn't load your reports.");
    const actions = within(screen.getByRole('group', { name: 'Choose your next step' }));
    for (const [label, path] of [[/^Play/, '/play'], [/^Train/, '/training'], [/^Review/, '/games']] as const) {
      fireEvent.click(actions.getByRole('button', { name: label }));
      expect(navigate).toHaveBeenLastCalledWith(path);
    }
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('heading', { name: 'Your starting point' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('shows games and progress despite an unavailable introduction and can retry the introduction', async () => {
    vi.mocked(ApiClient.getPlayerOnboarding).mockRejectedValueOnce(new Error('Unavailable'));
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [game], next_cursor: null });
    vi.mocked(ApiClient.getWeeklyReport).mockResolvedValue({ ...weekly, games_played: 1 });
    await showToday();
    expect(panelHeadings()).toEqual(['Your next step', 'Your latest game']);
    expect(screen.getByLabelText('Today in figures')).toHaveTextContent('Games in the last seven days1');
    expect(screen.getByRole('alert')).toHaveTextContent("Introduction could not load: Couldn't load your introduction.");
    fireEvent.click(screen.getByRole('button', { name: 'Retry introduction' }));
    expect(await screen.findByRole('heading', { name: 'Your starting point' })).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('suggests continuing only a real active puzzle and keeps unrelated panels hidden', async () => {
    vi.mocked(ApiClient.getPlayerOnboarding).mockResolvedValue({ ...onboardingFixture, status: 'not_offered' });
    const run: PuzzleRunRead = { run_id: 'run-1', puzzle_id: 'puzzle-1', fen: '', setup: '', played_moves: [],
      cursor: 0, revision: 0, wrong_attempts: 0, maximum_wrong_attempts: 3, state: 'active', hint_step: 0, hints: [],
      selection_reason: null, widening: null, rated: false, daily, mode: 'theme', theme: 'pin', streak };
    vi.mocked(ApiClient.getActivePuzzleRun).mockResolvedValue({ status: 'ready', run, daily, streak, message: '' });
    const navigate = await showToday();
    expect(panelHeadings()).toEqual(['Your next step', 'Your puzzle practice']);
    expect(screen.getByRole('link', { name: 'Continue puzzles' })).toHaveAttribute('href', '/puzzles');
    expect(screen.queryByRole('link', { name: 'Start puzzles' })).not.toBeInTheDocument();
    fireEvent.click(within(screen.getByRole('region', { name: 'Your next step' })).getByRole('button', { name: /^Continue puzzles/ }));
    expect(navigate).toHaveBeenCalledWith('/puzzles');
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });

  it('removes the self-assessment immediately after a server-confirmed skip and focuses the next step', async () => {
    vi.mocked(ApiClient.updatePlayerOnboarding).mockResolvedValue({ ...onboardingFixture, status: 'skipped' });
    await showToday();
    fireEvent.click(screen.getByRole('button', { name: 'Skip introduction' }));
    expect(await screen.findByText('Introduction skipped. Your identity and progress are kept.')).toBeInTheDocument();
    expect(panelHeadings()).toEqual(['Your next step']);
    expect(screen.getByRole('button', { name: /^Play/ })).toHaveFocus();
  });
});
