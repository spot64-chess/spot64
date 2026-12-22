import { afterEach, describe, expect, it, vi } from 'vitest';
import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { ApiClient, getActivePlayerId } from '../api/client';
import type { PatternRecurrenceReport, PatternsReport, PlayerProgressReport } from '../api/types';
import type * as ClientModule from '../api/client';
import { ProfileScreen } from './ProfileScreen';
import { onboardingFixture, strengthFixture } from './strength.test-fixtures';
import { insightsFixture } from './profile.test-fixtures';

vi.mock('../api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof ClientModule>();
  return {
    ...actual,
    ApiClient: {
      ...actual.ApiClient,
      getPlayerProgress: vi.fn(),
      getPlayerOnboarding: vi.fn(),
      getPlayerStrength: vi.fn(),
      updatePlayerOnboarding: vi.fn(),
      getPlayerPatterns: vi.fn(),
      getPlayerInsights: vi.fn(),
      getPatternRecurrence: vi.fn(),
      getPlayerHabit: vi.fn().mockResolvedValue({
        utc_day: '2026-11-13', goal: 3, qualifying_solves: 0, remaining: 3,
        pending_goal: null, pending_effective_day: null, current_streak: 0, best_streak: 0,
        reset_at: '2026-11-14T00:00:00Z', day_status: 'in_progress', days: [], targets: [],
        supply: { remaining_daily_slots: 0, eligible_lesson_retries: 0, extra_modes_available: false },
        evidence_limits: 'Server-unhinted puzzles; app-reported lesson hints.',
      }),
      getPuzzleModes: vi.fn().mockResolvedValue({ themes: [], streak: { current: 0, best: 0, reset_reason: null } }),
    },
    getActivePlayerId: vi.fn(() => 'profile-player'),
  };
});

const sparse: PatternsReport = {
  player_id: 'profile-player', minimum_occurrences: 3, eligible_game_count: 0, recent_game_count: 0, provisional: [], recent_mistakes: [],
  status: 'insufficient_data', recurring_diagnoses: [], study_units: {}, skill_moves: {},
};

const counted: PatternsReport = {
  ...sparse, eligible_game_count: 25, recent_game_count: 20, provisional: [], status: 'no_recurring_diagnosis',
  recent_mistakes: [
    { concept: 'tactics.fork.knight', name: 'Knight fork', games: 6 },
    { concept: 'board_awareness.hanging_piece', name: 'Hanging piece', games: 2 },
  ],
  skill_moves: {
    'tactics.fork.knight': [1, 2, 3, 4].map(index => ({
      game_id: `game-${index}`, ply: 10 + index, move_number: 5 + index, colour: 'black' as const,
      san: `Nf${index}`, opponent: index === 1 ? 'arion_6' : 'Unknown', loss: index === 1 ? 0.284 : null,
    })),
    'board_awareness.hanging_piece': [{ game_id: 'game-9', ply: 3, move_number: 2, colour: 'white', san: 'Nc3', opponent: 'x', loss: null }],
  },
};

const recurring: PatternsReport = {
  ...sparse, eligible_game_count: 3, recent_game_count: 3, provisional: [], status: 'recurring_diagnosis',
  recurring_diagnoses: [{
    diagnosis: 'tactics.fork.knight', name: 'Knight fork', occurrence_count: 3,
    game_ids: ['game-1', 'game-2', 'game-3'], evidence_references: ['evidence-1'],
    template: 'A knight forks two pieces.', total_occurrences: 4, scored_occurrences: 3, observed_loss: 0.6,
    practice_themes: [], supporting_moves: [],
  }],
};

const progress: PlayerProgressReport = {
  player_id: 'profile-player',
  skills: [
    { concept: 'tactics.development', name: 'Development', mastery: 0.8, uncertainty: 0.05 },
    { concept: 'board_awareness.hanging_piece', name: 'Hanging piece', mastery: 0.25, uncertainty: 0.5 },
    { concept: 'tactics.fork.knight', name: 'Knight fork', mastery: 0.5, uncertainty: 0.1 },
  ],
};

function mockProfile(patterns: PatternsReport = sparse) {
  vi.mocked(ApiClient.getPatternRecurrence).mockResolvedValue({
    player_id: 'profile-player', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20,
    coverage: {}, caveat: 'Independent recurrence report', patterns: [],
  });
  vi.mocked(ApiClient.getPlayerOnboarding).mockResolvedValue(onboardingFixture);
  vi.mocked(ApiClient.getPlayerStrength).mockResolvedValue(strengthFixture);
  vi.mocked(ApiClient.getPlayerInsights).mockResolvedValue(insightsFixture);
  vi.mocked(ApiClient.getPlayerProgress).mockResolvedValue(progress);
  vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue(patterns);
}

function renderProfile(patterns: PatternsReport = sparse) {
  mockProfile(patterns);
  return render(<ProfileScreen />);
}

afterEach(() => {
  vi.mocked(getActivePlayerId).mockReturnValue('profile-player');
  vi.resetAllMocks();
  vi.mocked(getActivePlayerId).mockReturnValue('profile-player');
  vi.mocked(ApiClient.getPlayerHabit).mockResolvedValue({
    utc_day: '2026-11-13', goal: 3, qualifying_solves: 0, remaining: 3,
    pending_goal: null, pending_effective_day: null, current_streak: 0, best_streak: 0,
    reset_at: '2026-11-14T00:00:00Z', day_status: 'in_progress', days: [], targets: [],
    supply: { remaining_daily_slots: 0, eligible_lesson_retries: 0, extra_modes_available: false },
    evidence_limits: 'Server-unhinted puzzles; app-reported lesson hints.',
  });
  vi.mocked(ApiClient.getPuzzleModes).mockResolvedValue({ themes: [], streak: { current: 0, best: 0, reset_reason: null } });
});

describe('ProfileScreen', () => {
  it('puts the skills first, then patterns and goal, ratings and accuracy, and never loads the evidence list', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch');
    renderProfile(counted);
    expect(await screen.findByRole('row', { name: 'Knight fork 6 of 20 games' })).toBeInTheDocument();
    await screen.findByRole('heading', { name: 'Daily goal' });
    await screen.findByText(/Overall 86\.0%/);
    const titles = screen.getAllByRole('heading', { level: 2 }).map(heading => heading.textContent);
    expect(titles.slice(0, 5)).toEqual(['Your skills', 'Recurring pattern', 'Daily goal', 'Your ratings', 'Accuracy in your games']);
    expect(screen.queryByRole('heading', { name: 'Evidence' })).not.toBeInTheDocument();
    expect(fetchSpy.mock.calls.some(([url]) => String(url).includes('/evidence'))).toBe(false);
  });

  it('counts games in place of a skill score, and names the games each count covers', async () => {
    renderProfile(counted);
    const panel = await screen.findByRole('region', { name: 'Your skills' });
    expect(await within(panel).findByText('Mistakes Spot64 found in your last 20 analysed games:')).toBeInTheDocument();
    const table = within(panel).getByRole('table', { name: 'Mistakes, most frequent first' });
    // Hanging piece has the lowest mastery and still comes second: the order follows the games alone.
    expect(within(table).getAllByRole('row').slice(1).map(row => row.textContent)).toEqual(['Knight fork6 of 20 games', 'Hanging piece2 of 20 games']);
    expect(within(panel).getByText('Also practised or seen earlier: Development.')).toBeInTheDocument();
    expect(table).not.toHaveTextContent('%');
    expect(panel).not.toHaveTextContent(/needs work|improving|solid|weakest|give or take|mastery/i);
  });

  it('gives no counts before three analysed games, and names what was practised', async () => {
    renderProfile({ ...counted, eligible_game_count: 2, recent_game_count: 2, provisional: [], status: 'insufficient_data' });
    const panel = await screen.findByRole('region', { name: 'Your skills' });
    expect(await within(panel).findByText('Not enough games yet. Spot64 counts mistakes once 3 games are analysed.')).toBeInTheDocument();
    expect(within(panel).queryByRole('table')).not.toBeInTheDocument();
    expect(within(panel).getByText('Also practised or seen earlier: Development, Hanging piece, Knight fork.')).toBeInTheDocument();
  });

  it('says when the last games hold none of the mistakes', async () => {
    renderProfile({ ...counted, recent_mistakes: [], skill_moves: {} });
    expect(await screen.findByText('Spot64 found none of the mistakes it looks for in your last 20 analysed games.')).toBeInTheDocument();
  });

  it('links the moves where a frequent mistake showed up, by move number, and opens the game there', async () => {
    const onNavigate = vi.fn();
    mockProfile(counted);
    render(<ProfileScreen onNavigate={onNavigate} />);
    const region = await screen.findByRole('region', { name: 'Where Knight fork showed up' });
    const link = within(region).getByRole('link', { name: 'Move 6 as Black, Nf1, against arion_6' });
    expect(link).toHaveAttribute('href', '/games/game-1/analysis?ply=11');
    expect(region).toHaveTextContent('winning chances −28%');
    expect(within(region).getAllByRole('link')).toHaveLength(3);
    expect(within(region).getByRole('link', { name: 'Move 7 as Black, Nf2' })).toBeInTheDocument();
    fireEvent.click(link);
    expect(onNavigate).toHaveBeenCalledWith('/games/game-1/analysis?ply=11');
    expect(document.body.textContent).not.toMatch(/\bply\b/);
  });

  it('keeps the page title while the skills load', async () => {
    mockProfile();
    vi.mocked(ApiClient.getPlayerProgress).mockReturnValue(new Promise(() => {}));
    render(<ProfileScreen />);
    expect(screen.getByRole('heading', { level: 1, name: 'Profile' })).toBeInTheDocument();
    expect(screen.getByText('Loading your skills…')).toBeInTheDocument();
    expect(await screen.findByText(/Overall 86\.0%/)).toBeInTheDocument();
  });

  it('shows the other sections when the skills fail, and retries them', async () => {
    mockProfile(counted);
    vi.mocked(ApiClient.getPlayerProgress).mockRejectedValueOnce(new Error('Progress request failed')).mockResolvedValue(progress);
    render(<ProfileScreen />);
    expect(screen.getByRole('heading', { level: 1, name: 'Profile' })).toBeInTheDocument();
    expect(await screen.findByTestId('profile-error')).toHaveTextContent("Skills unavailable: Couldn't load your skills.");
    expect(await screen.findByText(/Overall 86\.0%/)).toBeInTheDocument();
    fireEvent.click(within(screen.getByTestId('profile-error')).getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('row', { name: 'Knight fork 6 of 20 games' })).toBeInTheDocument();
  });

  it('labels accuracy in plain words and hides tables with no counted moves', async () => {
    renderProfile();
    expect(await screen.findByText('Overall 86.0% over 5 of 8 of your moves.')).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Opening 86\.0% 5 of 8/ })).toBeInTheDocument();
    expect(screen.queryByRole('row', { name: /Middlegame/ })).not.toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Caro-Kann Defense Not enough moves 0 of 1/ })).toBeInTheDocument();
    expect(screen.getByText('Time pressure: 50.0% of your moves were played with 30 seconds or less left (2 of 4).')).toBeInTheDocument();
    expect(screen.getByText(/4 of 7 of your moves have one/)).toBeInTheDocument();
  });

  it('says once when no moves are analysed or no clock times exist', async () => {
    mockProfile();
    vi.mocked(ApiClient.getPlayerInsights).mockResolvedValue({
      ...insightsFixture, overall: { ...insightsFixture.overall, scored_moves: 0, eligible_moves: 0, accuracy: null },
    });
    render(<ProfileScreen />);
    expect(await screen.findByText('No analysed moves yet. Analyse a game to see your accuracy.')).toBeInTheDocument();
  });

  it('keeps the other sections and retries when accuracy fails', async () => {
    mockProfile();
    vi.mocked(ApiClient.getPlayerInsights).mockRejectedValueOnce(new Error('Insights request failed'));
    vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue({ ...sparse, eligible_game_count: 3, recent_game_count: 3, provisional: [], status: 'no_recurring_diagnosis' });
    render(<ProfileScreen />);
    expect(await screen.findByText(/Couldn't load your accuracy/ )).toBeInTheDocument();
    expect(await screen.findByText(/none of the mistakes it looks for in your last 3 analysed games/)).toBeInTheDocument();
    expect(screen.getByText('No mistake repeats across 3 games yet.')).toBeInTheDocument();
    vi.mocked(ApiClient.getPlayerInsights).mockResolvedValue(insightsFixture);
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText(/Overall 86\.0%/)).toBeInTheDocument();
  });

  it('shows the level in one line and opens the level choices with Change', async () => {
    renderProfile();
    expect(await screen.findByText('Developing')).toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Your starting point' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Skip introduction' })).not.toBeInTheDocument();
    vi.mocked(ApiClient.getPlayerStrength).mockResolvedValue({ ...strengthFixture, declared_level: 'beginner', suggested_bot_level: 2 });
    vi.mocked(ApiClient.updatePlayerOnboarding).mockResolvedValue({
      ...onboardingFixture, status: 'in_progress', declared_level: 'beginner', suggested_bot_level: 2,
      intro_started_at: '2026-11-13T10:00:00Z', mapping_version: 'declared-level-v1',
    });
    fireEvent.click(screen.getByRole('button', { name: 'Change' }));
    fireEvent.click(await screen.findByRole('radio', { name: 'Beginner' }));
    // Only the level form: the introduction's controls stay on Today.
    expect(screen.queryByRole('button', { name: 'Skip introduction' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Your starting point' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Save level' }));
    expect(await screen.findByText('Saved. Suggested bot level: 2.')).toBeInTheDocument();
    expect(ApiClient.updatePlayerOnboarding).toHaveBeenCalledWith('profile-player', { action: 'declare', declared_level: 'beginner' });
    expect(screen.queryByRole('radio', { name: 'Beginner' })).not.toBeInTheDocument();
    expect(await screen.findByText('Beginner', { selector: 'strong' })).toBeInTheDocument();
    expect(ApiClient.getPlayerStrength).toHaveBeenLastCalledWith('profile-player');
  });

  it('offers to set an unset level', async () => {
    mockProfile();
    vi.mocked(ApiClient.getPlayerStrength).mockResolvedValue({ ...strengthFixture, declared_level: null, suggested_bot_level: null });
    render(<ProfileScreen />);
    expect(await screen.findByText('Not set')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Set your level' }));
    expect(await screen.findByRole('radio', { name: 'Not sure' })).toBeChecked();
  });

  it('explains a sparse set of games and no recurrence', async () => {
    const view = renderProfile({ ...sparse, eligible_game_count: 2, recent_game_count: 2 });
    expect(await screen.findByText('Analyse at least 3 of your games to look for patterns.')).toBeInTheDocument();
    view.unmount();
    renderProfile({ ...sparse, eligible_game_count: 3, recent_game_count: 3, provisional: [], status: 'no_recurring_diagnosis' });
    expect(await screen.findByText('No mistake repeats across 3 games yet.')).toBeInTheDocument();
  });

  it('renders a recurring pattern by name, never by code', async () => {
    renderProfile(recurring);
    expect(await screen.findByText(/Found in 3 games/)).toBeInTheDocument();
    expect(screen.queryByText(/board_awareness|tactics\.fork/)).not.toBeInTheDocument();
  });
});

describe('ProfileScreen before and after practice', () => {
  it('loads and retries the comparison on its own', async () => {
    mockProfile(recurring);
    vi.mocked(ApiClient.getPatternRecurrence).mockRejectedValueOnce(new Error('Recurrence request failed'));
    render(<ProfileScreen />);
    const retry = await screen.findByRole('button', { name: 'Try again' });
    fireEvent.click(retry);
    const practice = await screen.findByRole('link', { name: 'Practise a recurring pattern' });
    expect(practice).toHaveAttribute('href', '#recurring-pattern');
    expect(screen.getByRole('region', { name: 'Recurring pattern' })).toHaveAttribute('id', 'recurring-pattern');
    expect(screen.getAllByRole('region', { name: 'Before and after practice' })).toHaveLength(1);
  });

  it('waits for the patterns report before saying whether a mistake repeats', async () => {
    mockProfile();
    const patterns = Promise.withResolvers<PatternsReport>();
    vi.mocked(ApiClient.getPlayerPatterns).mockReturnValueOnce(patterns.promise);
    render(<ProfileScreen />);
    const panel = await screen.findByRole('region', { name: 'Before and after practice' });
    await waitFor(() => expect(ApiClient.getPatternRecurrence).toHaveBeenCalled());
    // The comparison has arrived; only the patterns report is still out.
    await act(async () => { await vi.mocked(ApiClient.getPatternRecurrence).mock.results[0]!.value; });
    expect(within(panel).getByRole('status')).toHaveTextContent('Loading pattern comparison…');
    expect(within(panel).queryByText(/Once a mistake repeats/)).not.toBeInTheDocument();
    patterns.resolve(recurring);
    expect(await within(panel).findByRole('link', { name: 'Practise a recurring pattern' })).toBeVisible();
    expect(within(panel).queryByText(/Once a mistake repeats/)).not.toBeInTheDocument();
  });

  it('makes no claim about repeated mistakes while the patterns report has failed', async () => {
    mockProfile();
    vi.mocked(ApiClient.getPlayerPatterns).mockRejectedValueOnce(new Error('Patterns request failed'));
    render(<ProfileScreen />);
    const panel = await screen.findByRole('region', { name: 'Before and after practice' });
    expect(await within(panel).findByText('Practise a recurring pattern to see whether it shows up less in your games.')).toBeVisible();
    expect(within(panel).queryByRole('link')).not.toBeInTheDocument();
    expect(within(panel).queryByText(/Once a mistake repeats/)).not.toBeInTheDocument();
    vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValueOnce(recurring);
    fireEvent.click(within(screen.getByRole('region', { name: 'Recurring pattern' })).getByRole('button', { name: 'Try again' }));
    expect(await within(panel).findByRole('link', { name: 'Practise a recurring pattern' })).toBeVisible();
  });

  it('does not carry the previous player’s recurring pattern to the next player', async () => {
    mockProfile(recurring);
    const view = render(<ProfileScreen />);
    expect(await screen.findByRole('link', { name: 'Practise a recurring pattern' })).toBeVisible();
    vi.mocked(getActivePlayerId).mockReturnValue('next-owner');
    vi.mocked(ApiClient.getPlayerPatterns).mockRejectedValueOnce(new Error('Patterns request failed'));
    view.rerender(<ProfileScreen />);
    const panel = await screen.findByRole('region', { name: 'Before and after practice' });
    expect(await within(panel).findByText('Practise a recurring pattern to see whether it shows up less in your games.')).toBeVisible();
    expect(within(panel).queryByRole('link')).not.toBeInTheDocument();
    expect(within(panel).queryByText(/Once a mistake repeats/)).not.toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Recurring pattern' })).getByRole('alert')).toHaveTextContent('Patterns unavailable');
  });

  it('clears the comparison on owner change and ignores the previous owner response', async () => {
    let resolvePrevious: (value: PatternRecurrenceReport) => void = () => { throw new Error('Not requested'); };
    mockProfile();
    const trained: PatternRecurrenceReport = {
      player_id: 'profile-player', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20,
      coverage: {}, caveat: 'Descriptive association only.',
      patterns: [{
        code: 'fork', name: 'Knight fork', provisional: false, first_training_at: '2026-12-01T12:00:00Z',
        status: 'not_enough_games', reason: 'Not enough games.',
        before: { candidate_games: 3, games: 3, owner_moves: 60, occurrences: 2, per_100_moves: null, wilson_95_per_100: null, excluded: {} },
        after: { candidate_games: 1, games: 1, owner_moves: 20, occurrences: 1, per_100_moves: null, wilson_95_per_100: null, excluded: {} },
      }],
    };
    vi.mocked(ApiClient.getPatternRecurrence).mockResolvedValue(trained);
    const view = render(<ProfileScreen />);
    expect(await screen.findByRole('region', { name: 'Knight fork' })).toHaveTextContent('Before: 3 of 3 games · After: 1 of 3 games');
    vi.mocked(ApiClient.getPatternRecurrence).mockReturnValueOnce(new Promise(resolve => { resolvePrevious = resolve; }));
    fireEvent.click(screen.getByText('How this is counted'));
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }));
    expect(await screen.findByText('Loading pattern comparison…')).toBeInTheDocument();
    vi.mocked(getActivePlayerId).mockReturnValue('next-owner');
    vi.mocked(ApiClient.getPatternRecurrence).mockResolvedValue({
      player_id: 'next-owner', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20,
      coverage: {}, caveat: 'Next owner recurrence', patterns: [],
    });
    view.rerender(<ProfileScreen />);
    expect(await screen.findByText('Once a mistake repeats in your games, practise it to see whether it shows up less.')).toBeVisible();
    expect(screen.queryByRole('link', { name: 'Practise a recurring pattern' })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Knight fork' })).not.toBeInTheDocument();
    resolvePrevious(trained);
    await waitFor(() => expect(ApiClient.getPatternRecurrence).toHaveBeenLastCalledWith('next-owner'));
    expect(screen.queryByRole('region', { name: 'Knight fork' })).not.toBeInTheDocument();
  });
});
