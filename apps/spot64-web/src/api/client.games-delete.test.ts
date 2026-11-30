import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { update } from 'idb-keyval';
import { ApiClient } from './client';
import type { QueuedMove } from './offlineQueue';
import { ACTIVE_PLAY_SESSION_STORAGE_KEY, QUEUED_MOVES_KEY } from './playSessionStorage';

vi.mock('idb-keyval', () => ({ update: vi.fn() }));

beforeEach(() => {
  localStorage.setItem('spot64_player_id', 'selected');
  localStorage.setItem('spot64_player_token:selected', 'selected-token');
  localStorage.setItem('spot64_player_token:other', 'other-token');
});
afterEach(() => { vi.resetAllMocks(); vi.unstubAllGlobals(); localStorage.clear(); });

const gameResult = { deleted_game_ids: ['game/1'], deleted_session_ids: ['deleted-session'] };
const queued = [
  { sessionId: 'deleted-session', move: 'e2e4', timestamp: 1 },
  { sessionId: 'kept-session', move: 'd2d4', timestamp: 2 },
];

describe('owned game deletion', () => {
  it('encodes a single game id, authenticates, and discards only confirmed deleted session data', async () => {
    localStorage.setItem(ACTIVE_PLAY_SESSION_STORAGE_KEY, 'deleted-session');
    vi.mocked(update).mockResolvedValue(undefined);
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => gameResult });
    vi.stubGlobal('fetch', fetch);

    await expect(ApiClient.deleteGame('game/1')).resolves.toEqual(gameResult);
    expect(fetch).toHaveBeenCalledExactlyOnceWith('/v1/games/game%2F1', {
      method: 'DELETE', headers: { Authorization: 'Bearer selected-token' },
    });
    expect(localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY)).toBeNull();
    expect(localStorage.getItem('spot64_player_id')).toBe('selected');
    expect(localStorage.getItem('spot64_player_token:other')).toBe('other-token');
    expect(update).toHaveBeenCalledExactlyOnceWith(QUEUED_MOVES_KEY, expect.any(Function));
    const filter = vi.mocked(update).mock.calls[0][1] as (queue: QueuedMove[]) => QueuedMove[];
    expect(filter(queued)).toEqual([queued[1]]);
  });

  it('sends one bulk request and preserves an unrelated active play session', async () => {
    localStorage.setItem(ACTIVE_PLAY_SESSION_STORAGE_KEY, 'kept-session');
    vi.mocked(update).mockResolvedValue(undefined);
    const result = { ...gameResult, deleted_game_ids: ['game/1', 'game-2'] };
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => result });
    vi.stubGlobal('fetch', fetch);

    await expect(ApiClient.deleteGames(['game/1', 'game-2'])).resolves.toEqual(result);
    expect(fetch).toHaveBeenCalledExactlyOnceWith('/v1/games/delete', {
      method: 'POST', headers: { Authorization: 'Bearer selected-token', 'Content-Type': 'application/json' },
      body: JSON.stringify({ game_ids: ['game/1', 'game-2'] }),
    });
    expect(localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY)).toBe('kept-session');
  });

  it('does not clear state on failure or register another identity for missing authorization', async () => {
    localStorage.setItem(ACTIVE_PLAY_SESSION_STORAGE_KEY, 'deleted-session');
    const fetch = vi.fn().mockResolvedValue({ ok: false, status: 404, json: async () => ({ detail: 'Not found' }) });
    vi.stubGlobal('fetch', fetch);
    await expect(ApiClient.deleteGames(['game/1', 'other-game'])).rejects.toThrow('Not found');
    expect(fetch).toHaveBeenCalledOnce();
    expect(update).not.toHaveBeenCalled();
    expect(localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY)).toBe('deleted-session');
    localStorage.removeItem('spot64_player_token:selected');
    await expect(ApiClient.deleteGame('game/1')).rejects.toThrow('Player authorization is required');
    expect(fetch).toHaveBeenCalledOnce();
    expect(localStorage.getItem('spot64_player_id')).toBe('selected');
  });

  it('cleans up only the exact session IDs returned by a progress reset with games', async () => {
    localStorage.setItem(ACTIVE_PLAY_SESSION_STORAGE_KEY, 'deleted-session');
    vi.mocked(update).mockResolvedValue(undefined);
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      player_id: 'selected', reset_at: '2026-11-16T00:00:00Z', cleared: { games: 1 }, deleted_session_ids: ['deleted-session'],
    }) }));
    await ApiClient.resetProgress('RESET PROGRESS', true);
    expect(localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY)).toBeNull();
    const filter = vi.mocked(update).mock.calls[0][1] as (queue: QueuedMove[]) => QueuedMove[];
    expect(filter(queued)).toEqual([queued[1]]);
  });
});
