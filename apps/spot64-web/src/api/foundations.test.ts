import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { apiFetch } from '../platform';
import { FoundationsApi } from './foundations';

vi.mock('../platform', () => ({ apiBase: () => '/v1', apiFetch: vi.fn() }));
beforeEach(() => {
  localStorage.setItem('spot64_player_id', 'path-owner');
  localStorage.setItem('spot64_player_token:path-owner', 'owner-token');
  vi.mocked(apiFetch).mockReset();
});
afterEach(() => localStorage.clear());

const headers = { Authorization: 'Bearer owner-token' };

describe('Foundations API', () => {
  it('reads and starts checkpoints under the player’s authorization', async () => {
    vi.mocked(apiFetch).mockImplementation(async () => Response.json({}));
    await FoundationsApi.open();
    await FoundationsApi.path();
    await FoundationsApi.start('unit/id');
    await FoundationsApi.attempt('attempt/id');
    await FoundationsApi.openUnit('unit/id');
    expect(apiFetch).toHaveBeenNthCalledWith(1, '/v1/foundations', { method: 'POST', headers });
    expect(apiFetch).toHaveBeenNthCalledWith(2, '/v1/foundations', { method: 'GET', headers });
    expect(apiFetch).toHaveBeenNthCalledWith(3, '/v1/foundations/units/unit%2Fid/attempts', { method: 'POST', headers });
    expect(apiFetch).toHaveBeenNthCalledWith(4, '/v1/foundations/attempts/attempt%2Fid', { method: 'GET', headers });
    expect(apiFetch).toHaveBeenNthCalledWith(5, '/v1/foundations/units/unit%2Fid/openings', { method: 'POST', headers });
  });

  it('sends the answer with its position and preserves a conflict without replaying the move', async () => {
    vi.mocked(apiFetch).mockResolvedValue(Response.json({ detail: 'This position is already answered; reload the checkpoint.' }, { status: 409 }));
    await expect(FoundationsApi.answer('attempt/id', { position: 0, move: 'e2e4' })).rejects.toMatchObject({ status: 409 });
    expect(apiFetch).toHaveBeenCalledExactlyOnceWith('/v1/foundations/attempts/attempt%2Fid/answers', {
      method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' }, body: '{"position":0,"move":"e2e4"}',
    });
  });
});
