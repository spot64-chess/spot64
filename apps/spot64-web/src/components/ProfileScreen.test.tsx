import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { BlindTestApi } from '../api/blindTest';
import { ApiClient } from '../api/client';
import type * as ClientModule from '../api/client';
import type { PatternsReport } from '../api/types';
import { ProfileScreen } from './ProfileScreen';
import { insightsFixture } from './profile.test-fixtures';
import { strengthFixture } from './strength.test-fixtures';

vi.mock('../api/client', async importOriginal => {
  const actual = await importOriginal<typeof ClientModule>();
  return { ...actual, getActivePlayerId: () => 'player-1', ApiClient: {
    ...actual.ApiClient, getPlayerStrength: vi.fn(), getPlayerPatterns: vi.fn(), getPlayerInsights: vi.fn(), getPuzzleMistakes: vi.fn(),
  } };
});

const noAccuracy = {
  ...insightsFixture, overall: { label: 'Overall', accuracy: null, scored_moves: 0, eligible_moves: 0 }, phases: [], colours: [], openings: [],
  time_pressure: { share: null, pressure_moves: 0, valid_clock_moves: 0, eligible_moves: 0 },
};

const sparse: PatternsReport = {
  player_id: 'player-1', minimum_occurrences: 3, eligible_game_count: 0, recent_game_count: 0, provisional: [], recent_mistakes: [],
  status: 'insufficient_data', recurring_diagnoses: [], study_units: {}, skill_moves: {},
};

beforeEach(() => {
  vi.resetAllMocks();
  vi.spyOn(BlindTestApi, 'result').mockResolvedValue(null);
  vi.mocked(ApiClient.getPlayerInsights).mockResolvedValue(insightsFixture);
  vi.mocked(ApiClient.getPlayerStrength).mockResolvedValue(strengthFixture);
  vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue(sparse);
});

describe('Your progress', () => {
  it('shows one accuracy table, switching its contents rather than adding tables', async () => {
    render(<ProfileScreen />);
    expect(await screen.findByRole('heading', { name: 'Your progress' })).toBeVisible();
    expect(await screen.findByRole('row', { name: /Opening 86\.0% 5 of 8/ })).toBeVisible();
    expect(screen.getByText('5 won, 2 drawn, 3 lost', { exact: false })).toBeVisible();
    expect(screen.getByText('1216 after 2 puzzles')).toBeVisible();
    expect(screen.queryByRole('row', { name: /Middlegame/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', { name: 'Colour' }));
    expect(within(screen.getByRole('table', { name: 'Accuracy by colour' })).getByRole('row', { name: /White 95\.0%/ })).toBeVisible();
    fireEvent.click(screen.getByRole('radio', { name: 'Opening' }));
    expect(within(screen.getByRole('table', { name: 'Accuracy by opening' })).getByRole('row', { name: /Caro-Kann Defense Not enough games yet/ })).toBeVisible();
    expect(screen.getAllByRole('table')).toHaveLength(1);
    expect(screen.getByText('How this works').closest('details')).not.toHaveAttribute('open');
    expect(screen.queryByRole('heading', { name: 'Your skills' })).not.toBeInTheDocument();
  });

  it('offers only a game when no progress figure exists', async () => {
    vi.mocked(ApiClient.getPlayerInsights).mockResolvedValue(noAccuracy);
    vi.mocked(ApiClient.getPlayerStrength).mockResolvedValue({ ...strengthFixture, puzzle_rated_count: 0, puzzle_rating: 1200, puzzle_events: [], bot_cohorts: [] });
    render(<ProfileScreen />);
    expect(await screen.findByRole('heading', { name: 'Not enough games yet' })).toBeVisible();
    const play = screen.getByRole('link', { name: 'Play a game' });
    expect(play).toHaveAttribute('href', '/play');
    expect(screen.getAllByRole('link')).toEqual([play]);
    expect(screen.queryByRole('region', { name: 'Progress summary' })).not.toBeInTheDocument();
  });

  it('shows the report as soon as a puzzle rating exists, without inventing an accuracy', async () => {
    vi.mocked(ApiClient.getPlayerInsights).mockResolvedValue(noAccuracy);
    vi.mocked(ApiClient.getPlayerStrength).mockResolvedValue({ ...strengthFixture, puzzle_rated_count: 1, bot_cohorts: [] });
    render(<ProfileScreen />);
    const overview = await screen.findByRole('region', { name: 'Progress summary' });
    expect(within(overview).getByText('1216 after 1 puzzle')).toBeVisible();
    expect(within(overview).getByText('Accuracy').nextElementSibling).toHaveTextContent('Not enough games yet');
    expect(screen.queryByRole('link', { name: 'Play a game' })).not.toBeInTheDocument();
  });

  it('opens practice for the most frequent mistake', async () => {
    const pattern = { diagnosis: 'tactics.pin', name: 'Pin', template: '', occurrence_count: 4, game_ids: [], evidence_references: [],
      total_occurrences: 4, scored_occurrences: 4, observed_loss: 0.3, practice_themes: [], supporting_moves: [] };
    vi.mocked(ApiClient.getPlayerPatterns).mockResolvedValue({ ...sparse, status: 'recurring_diagnosis', provisional: ['tactics.pin'], recurring_diagnoses: [
      { ...pattern, diagnosis: 'tactics.fork', name: 'Fork', occurrence_count: 3, observed_loss: 0.9 }, pattern,
    ] });
    vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValue({ offset: 0, limit: 20, has_more: false, skill_names: {},
      excluded: { no_review_schedule: 0, retired: 0, untrusted: 0, resting: 0, exhausted: 0 },
      items: [{ diagnosis: 'tactics.pin', game_id: 'game', lesson_id: 'lesson', ply: 1, due: true, attempts_remaining: 1, provisional: false }],
    });
    const onNavigate = vi.fn();
    render(<ProfileScreen onNavigate={onNavigate} />);
    const region = await screen.findByRole('region', { name: 'Your most frequent mistake' });
    expect(within(region).getByText('Pin (provisional)')).toBeVisible();
    const notes = screen.getAllByText(/hasn’t passed Spot64’s accuracy check/);
    expect(notes).toHaveLength(1);
    const rules = notes[0].closest('details');
    expect(rules).toHaveTextContent('How this works');
    expect(rules).not.toHaveAttribute('open');
    fireEvent.click(within(region).getByRole('button', { name: 'Practise' }));
    await vi.waitFor(() => expect(onNavigate).toHaveBeenCalledWith('/puzzles?lesson=lesson&game=game'));
  });

  it('keeps the available reports when accuracy fails and offers a retry', async () => {
    vi.mocked(ApiClient.getPlayerInsights).mockRejectedValueOnce(new Error('Connection lost'));
    render(<ProfileScreen />);
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent(/load your accuracy/i);
    expect(screen.getByRole('heading', { name: 'Games against the bot' })).toBeVisible();
    fireEvent.click(within(alert).getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('table', { name: 'Accuracy by phase' })).toBeVisible();
  });
});
