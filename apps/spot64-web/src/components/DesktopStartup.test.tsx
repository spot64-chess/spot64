import { act, cleanup, render, screen } from '@testing-library/react';
import { StrictMode } from 'react';
import { expect, it, vi } from 'vitest';
import { rememberPlayerAuthorization, setActivePlayerId } from '../api/client';
import { browserUpdateStatus } from '../platform';
import { DesktopHost } from './DesktopHost';
import { onboardingFixture } from './strength.test-fixtures';

const invoke = vi.hoisted(() => vi.fn());
vi.mock('@tauri-apps/api/core', () => ({ isTauri: () => true, invoke }));
vi.mock('@tauri-apps/api/event', () => ({ listen: async () => () => {} }));

it('draws Today for a stored player and fills it in after a ten-second desktop start', async () => {
  const connecting = Promise.withResolvers<{ port: number; token: string; smoke: boolean }>();
  invoke.mockImplementation((command: string) => {
    if (command === 'desktop_connection') return connecting.promise;
    if (command === 'update_status') return Promise.resolve(browserUpdateStatus);
    return Promise.reject(new Error(`Unexpected command: ${command}`));
  });
  const replies: Record<string, unknown> = {
    '/v1/players/player-1/games': { items: [], next_cursor: null },
    '/v1/reports/weekly': { player_id: 'player-1', games_played: 0, active_concepts_observed: 0, active_mastery: [], top_recurring_diagnosis: null },
    '/v1/players/player-1/patterns': { player_id: 'player-1', minimum_occurrences: 3, eligible_game_count: 0, recent_game_count: 0, provisional: [], recent_mistakes: [] },
    '/v1/puzzles/active': { status: 'empty', run: null },
    '/v1/puzzles/modes': { themes: [], streak: { current: 0, best: 0, reset_reason: null } },
    '/v1/players/player-1/onboarding': { ...onboardingFixture, status: 'skipped' },
    '/v1/players/player-1/habit': { utc_day: '2026-11-13', goal: 3, qualifying_solves: 0, remaining: 3, reset_at: '2026-11-14T00:00:00Z', days: [], supply: { remaining_daily_slots: 0, eligible_lesson_retries: 0, extra_modes_available: false }, targets: [] },
  };
  const fetch = vi.fn(async (url: string, _options?: RequestInit) => {
    const path = new URL(url).pathname;
    if (path === '/v1/app/puzzle-import/events') return new Response('');
    if (!(path in replies)) throw new Error(`Unexpected request: ${path}`);
    return Response.json(replies[path]);
  });
  setActivePlayerId('player-1');
  rememberPlayerAuthorization('player-1', 'stored-player-token');
  vi.stubGlobal('innerWidth', 1440);
  vi.stubGlobal('fetch', fetch);
  try {
    render(<StrictMode><DesktopHost /></StrictMode>);
    const today = await screen.findByRole('heading', { name: 'Today' }, { timeout: 5_000 });
    vi.useFakeTimers();
    await act(async () => { await vi.advanceTimersByTimeAsync(10_000); });
    expect(today).toBeVisible();
    expect(screen.getByText('Loading your study table…')).toBeVisible();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(fetch).not.toHaveBeenCalled();
    expect(invoke.mock.calls.filter(([command]) => command === 'desktop_connection')).toHaveLength(1);

    await act(async () => { connecting.resolve({ port: 43123, token: 'shell-token', smoke: false }); });
    expect(screen.getByRole('heading', { name: 'Your next step' })).toBeVisible();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    const request = fetch.mock.calls.find(([url]) => url === 'http://127.0.0.1:43123/v1/players/player-1/games');
    const headers = new Headers(request?.[1]?.headers);
    expect(headers.get('Authorization')).toBe('Bearer stored-player-token');
    expect(headers.get('X-Spot64-Shell-Token')).toBe('shell-token');
  } finally {
    cleanup();
    localStorage.clear();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  }
});
