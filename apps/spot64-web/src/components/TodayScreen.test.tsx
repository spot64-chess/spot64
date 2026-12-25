import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, getActivePlayerId } from '../api/client';
import { ACTIVE_PLAY_SESSION_STORAGE_KEY } from '../api/playSessionStorage';
import type { GameReviewRead, PlaySessionRead, PuzzleStartRead } from '../api/types';
import type * as ClientModule from '../api/client';
import { insightsFixture } from './profile.test-fixtures';
import { TodayScreen } from './TodayScreen';

vi.mock('../api/client', async importOriginal => {
  const actual = await importOriginal<typeof ClientModule>();
  return { ...actual, getActivePlayerId: () => 'player-1', ensurePlayerAuthorization: async (id: string) => id, ApiClient: {
    getPlayerGames: vi.fn(), getPlaySession: vi.fn(), getGame: vi.fn(), getGameReview: vi.fn(), getPuzzleMistakes: vi.fn(),
    getActivePuzzleRun: vi.fn(), startPuzzleRun: vi.fn(), getPlayerInsights: vi.fn(),
  } };
});

const game = { id: 'game-1', white: 'player-1', black: 'Bot', result: '0-1', date: '', created_at: '', diagnosis_count: 3, variant: 'chess' };
const pgn = '[Result "0-1"]\n\n1. e4 e5 0-1';
const catalog: PuzzleStartRead = { status: 'idle', run: null, message: '',
  streak: { current: 0, best: 0, reset_reason: null },
  daily: { utc_day: '2026-11-13', rating: 1512, provisional: false, rated_count: 25, completed: 2, total: 10, remaining: 8,
    overdue_count: 0, actual_mix: {}, message: '' },
};
const mistakes = { items: [], excluded: { no_review_schedule: 0, retired: 0, untrusted: 0, resting: 0, exhausted: 0 }, skill_names: {}, has_more: false, limit: 20, offset: 0 };

beforeEach(() => {
  vi.resetAllMocks();
  localStorage.clear();
  vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [game], next_cursor: null });
  vi.mocked(ApiClient.getGame).mockResolvedValue({ ...game, pgn });
  vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValue(mistakes);
  vi.mocked(ApiClient.getActivePuzzleRun).mockResolvedValue(catalog);
  vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue(catalog);
  vi.mocked(ApiClient.getPlayerInsights).mockResolvedValue(insightsFixture);
});

describe('Today', () => {
  it('offers one action for a player without games or a game to resume', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [], next_cursor: null });
    render(<TodayScreen onNavigate={vi.fn()} />);
    const action = await screen.findByRole('link', { name: 'Play your first game' });
    expect(action).toHaveAttribute('href', '/play');
    expect(screen.getAllByRole('listitem')).toHaveLength(1);
    expect(screen.getAllByRole('link')).toEqual([action]);
    expect(ApiClient.getActivePuzzleRun).not.toHaveBeenCalled();
  });

  it('opens an imported variant game without drawing its position', async () => {
    vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [{ ...game, variant: 'crazyhouse' }], next_cursor: null });
    vi.mocked(ApiClient.getGame).mockResolvedValue({ ...game, variant: 'crazyhouse', pgn: '[Variant "Crazyhouse"]\n\n1. e4 d5 2. exd5 Qxd5 3. P@e4 0-1' });
    render(<TodayScreen onNavigate={vi.fn()} />);
    const review = await screen.findByRole('link', { name: 'Review' });
    expect(review).toHaveAttribute('href', '/games/game-1/analysis');
    expect(review.querySelector('.board-picture')).toBeNull();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('opens the matching game, due lesson, puzzle and progress in order', async () => {
    const solved = { lesson_id: 'solved', game_id: 'game-1', ply: 1, diagnosis: 'tactics.pin', due: false, attempts_remaining: 2, provisional: false };
    vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValueOnce({ ...mistakes, items: [solved], has_more: true })
      .mockResolvedValueOnce({ ...mistakes, offset: 20, items: [{ lesson_id: 'lesson', game_id: 'earlier-game', ply: 1,
        diagnosis: 'tactics.pin', due: true, attempts_remaining: 2, provisional: true }] });
    vi.mocked(ApiClient.getGameReview).mockResolvedValue({ moves: [{ ply: 1, san: 'e4' }] } as GameReviewRead);
    const navigate = vi.fn();
    render(<TodayScreen onNavigate={navigate} />);
    await screen.findByText('Find a better move than 1. e4 (provisional).');
    expect(screen.getByText('How this works').closest('details')).not.toHaveAttribute('open');
    const [gameRow, lesson, puzzle, progress] = screen.getAllByRole('listitem');
    expect(within(gameRow).getByRole('link', { name: 'Review' })).toHaveAttribute('href', '/games/game-1/analysis');
    expect(gameRow.querySelector('a .board-picture')).not.toBeNull();
    expect(gameRow).toHaveTextContent('You – Bot, 0–1. 3 mistakes to look at.');
    expect(within(lesson).getByRole('link', { name: 'Practise' })).toHaveAttribute('href', '/puzzles?lesson=lesson&game=earlier-game');
    expect(progress).toHaveTextContent('Accuracy: 86%. Puzzle rating: 1512 after 25 puzzles.');
    expect(within(progress).getByRole('link', { name: 'See more' })).toHaveAttribute('href', '/profile');
    expect(puzzle).toHaveTextContent('2 of 10 puzzles done.');
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
    fireEvent.click(within(puzzle).getByRole('button', { name: 'Solve' }));
    await waitFor(() => expect(navigate).toHaveBeenCalledWith('/puzzles'));
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledWith({ mode: 'daily' });
  });

  it.each([
    [0, 'Accuracy: 86%.'],
    [6, 'Accuracy: 86%. Puzzle rating: 1216 after 6 puzzles.'],
  ])('only shows a puzzle rating with rated results (%d)', async (ratedCount, expected) => {
    vi.mocked(ApiClient.getActivePuzzleRun).mockResolvedValue({ ...catalog,
      daily: { ...catalog.daily, rated_count: ratedCount, rating: 1216 },
    });
    render(<TodayScreen onNavigate={vi.fn()} />);
    const progress = (await screen.findByRole('heading', { name: 'Your progress' })).closest('li')!;
    expect(progress.querySelector('p')?.textContent?.trim()).toBe(expected);
  });

  it('puts an unfinished game ahead of the latest saved game', async () => {
    localStorage.setItem(ACTIVE_PLAY_SESSION_STORAGE_KEY, 'active-1');
    vi.mocked(ApiClient.getPlaySession).mockResolvedValue({ id: 'active-1', player_id: getActivePlayerId(), status: 'active', pgn } as PlaySessionRead);
    render(<TodayScreen onNavigate={vi.fn()} />);
    const resume = await screen.findByRole('link', { name: 'Continue' });
    expect(resume).toHaveAttribute('href', '/play');
    expect(resume.querySelector('.board-picture')).not.toBeNull();
    expect(screen.queryByRole('link', { name: 'Review' })).not.toBeInTheDocument();
  });

  it('keeps the game usable when the other figures fail', async () => {
    vi.mocked(ApiClient.getPlayerInsights).mockRejectedValue(new Error('Connection lost'));
    render(<TodayScreen onNavigate={vi.fn()} />);
    expect(await screen.findByRole('link', { name: 'Review' })).toHaveAttribute('href', '/games/game-1/analysis');
    expect(screen.getByRole('alert')).toHaveTextContent(/load your accuracy/i);
    expect(screen.queryByText(/accuracy: 0/i)).not.toBeInTheDocument();
  });
});
