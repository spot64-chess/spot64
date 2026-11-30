import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, ApiRequestError } from './client';

afterEach(() => { vi.unstubAllGlobals(); localStorage.clear(); });
describe('getActivePuzzleRun', () => {
  it('reads the active run and daily practice with the active bearer token without starting a run', async () => {
    localStorage.setItem('spot64_player_id', 'p');
    localStorage.setItem('spot64_player_token:p', 'secret');
    const daily = {
      utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
      overdue_count: 0, total: 10, completed: 0, remaining: 10,
      actual_mix: { due: 4, weak: 5, exploration: 1 }, message: 'Ready',
    };
    const active = { status: 'idle', run: null, daily, streak: { current: 0, best: 0, reset_reason: null }, message: 'Choose a mode, then Start.' };
    const fetch = vi.fn().mockResolvedValue({ ok: true, json: async () => active });
    vi.stubGlobal('fetch', fetch);
    expect(await ApiClient.getActivePuzzleRun()).toEqual(active);
    expect(fetch).toHaveBeenCalledExactlyOnceWith('/v1/puzzles/active', {
      method: 'GET', headers: { Authorization: 'Bearer secret' },
    });
  });

  it('surfaces active puzzle endpoint failures', async () => {
    localStorage.setItem('spot64_player_id', 'p');
    localStorage.setItem('spot64_player_token:p', 'secret');
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false, status: 503, statusText: 'Busy', json: async () => ({ detail: 'Practice unavailable' }),
    }));
    await expect(ApiClient.getActivePuzzleRun()).rejects.toBeInstanceOf(ApiRequestError);
  });
});
