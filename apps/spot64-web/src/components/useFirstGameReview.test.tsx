import { act, renderHook, waitFor } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type { GameReviewRead, PlaySessionRead } from '../api/types';
import { useFirstGameReview } from './useFirstGameReview';

vi.mock('../api/client', () => ({ ApiClient: { getPlayerGames: vi.fn(), followGameAnalysis: vi.fn() } }));

const game = { id: 'game-1', white: 'player', black: 'Bot', result: '0-1', date: '', created_at: '', diagnosis_count: 1, variant: 'chess' };
const playing = { id: 'session-1', player_id: 'player', status: 'active', game_id: 'game-1', sparring: null } as PlaySessionRead;
const finished = { ...playing, status: 'completed' };
const result = { status: { status: 'completed' } as const, review: { moves: [
  { is_owner_move: true, band: 'inaccuracy', ply: 1 }, { is_owner_move: false, band: 'blunder', ply: 2 },
  { is_owner_move: true, band: 'mistake', ply: 3 }, { is_owner_move: true, band: 'blunder', ply: 5 },
], key_moments: [{ ply: 5 }] } as GameReviewRead };

beforeEach(() => {
  vi.resetAllMocks();
  vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [game], next_cursor: null });
  vi.mocked(ApiClient.followGameAnalysis).mockResolvedValue(result);
});

it('opens the first mistake when the first game ends from Play', async () => {
  const navigate = vi.fn();
  const { rerender } = renderHook(session => useFirstGameReview(session, navigate, vi.fn()), { initialProps: playing });
  rerender(finished);
  await waitFor(() => expect(navigate).toHaveBeenCalledWith('/games/game-1/analysis?ply=3'));
});

it('does not auto-open a review after later games or when restoring a finished game', async () => {
  vi.mocked(ApiClient.getPlayerGames).mockResolvedValue({ items: [game, { ...game, id: 'previous-game' }], next_cursor: null });
  const navigate = vi.fn();
  const { rerender } = renderHook(session => useFirstGameReview(session, navigate, vi.fn()), { initialProps: finished });
  expect(ApiClient.getPlayerGames).not.toHaveBeenCalled();
  rerender(playing);
  await act(async () => { rerender(finished); });
  expect(ApiClient.getPlayerGames).toHaveBeenCalledOnce();
  expect(navigate).not.toHaveBeenCalled();
});

it('keeps the next place the player chose while review was pending', async () => {
  const pending = Promise.withResolvers<typeof result>();
  vi.mocked(ApiClient.followGameAnalysis).mockReturnValue(pending.promise);
  const navigate = vi.fn();
  const { rerender, unmount } = renderHook(session => useFirstGameReview(session, navigate, vi.fn()), { initialProps: playing });
  rerender(finished);
  await waitFor(() => expect(ApiClient.followGameAnalysis).toHaveBeenCalledOnce());
  unmount();
  await act(async () => { pending.resolve(result); });
  expect(navigate).not.toHaveBeenCalled();
});
