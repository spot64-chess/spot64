import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const invoke = vi.fn();
const server = { port: 43123, token: 'per-launch-secret', smoke: false };

// Dynamic imports below intentionally reload the module's private connection state for each test.
beforeEach(() => {
  vi.resetModules();
  invoke.mockReset().mockResolvedValue(server);
  vi.doMock('@tauri-apps/api/core', () => ({ invoke, isTauri: () => true }));
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.doUnmock('@tauri-apps/api/core');
  localStorage.clear();
});

describe('desktop platform', () => {
  it('returns the native selected path or cancellation and preserves picker errors', async () => {
    const { choosePuzzleFile } = await import('./platform');
    invoke.mockResolvedValueOnce('/tmp/puzzles.csv.zst');
    expect(await choosePuzzleFile()).toBe('/tmp/puzzles.csv.zst');
    expect(invoke).toHaveBeenLastCalledWith('choose_puzzle_file');
    invoke.mockResolvedValueOnce(null);
    expect(await choosePuzzleFile()).toBeNull();
    invoke.mockRejectedValueOnce('Puzzle file is not readable');
    await expect(choosePuzzleFile()).rejects.toThrow('Puzzle file is not readable');
  });

  it('sends early API requests and streams once the shared shell connection is ready', async () => {
    const platform = await import('./platform');
    const pending = Promise.withResolvers<typeof server>();
    invoke.mockReturnValueOnce(pending.promise);
    const response = new Response();
    const fetch = vi.fn().mockResolvedValue(response);
    vi.stubGlobal('fetch', fetch);
    const board = platform.apiFetch(`${platform.apiBase()}/play-sessions`);
    const stream = platform.apiFetch(`${platform.apiBase()}/analysis-jobs/job/events`);
    const start = platform.initializeDesktop();
    expect(fetch).not.toHaveBeenCalled();
    expect(invoke).toHaveBeenCalledExactlyOnceWith('desktop_connection');
    pending.resolve(server);
    await expect(Promise.all([board, stream, start])).resolves.toEqual([response, response, undefined]);
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      'http://127.0.0.1:43123/v1/play-sessions',
      'http://127.0.0.1:43123/v1/analysis-jobs/job/events',
    ]);
    for (const [, options] of fetch.mock.calls) {
      expect(new Headers(options.headers).get('X-Spot64-Shell-Token')).toBe(server.token);
      expect(options.redirect).toBe('error');
    }
  });

  it('does not send an early request that was cancelled while waiting', async () => {
    const platform = await import('./platform');
    const pending = Promise.withResolvers<typeof server>();
    invoke.mockReturnValueOnce(pending.promise);
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    const controller = new AbortController();
    const request = platform.apiFetch('/v1/analysis-jobs/job/events', { signal: controller.signal });
    controller.abort();
    pending.resolve(server);
    await expect(request).rejects.toMatchObject({ name: 'AbortError' });
    expect(fetch).not.toHaveBeenCalled();
  });

  it('adds the shell header without replacing player authorization or mutating caller headers', async () => {
    const platform = await import('./platform');
    await platform.initializeDesktop();
    const response = { ok: true };
    const fetch = vi.fn().mockResolvedValue(response);
    vi.stubGlobal('fetch', fetch);
    const headers = new Headers({ Authorization: 'Bearer player-secret', 'Content-Type': 'application/json' });
    const signal = new AbortController().signal;
    const url = `${platform.apiBase()}/games`;
    expect(await platform.apiFetch(url, { method: 'POST', headers, body: '{}', signal })).toBe(response);
    const options = fetch.mock.calls[0][1] as RequestInit;
    expect(fetch.mock.calls[0][0]).toBe(`http://127.0.0.1:${server.port}${url}`);
    expect(options).toMatchObject({ method: 'POST', body: '{}', signal });
    expect(new Headers(options.headers).get('Authorization')).toBe('Bearer player-secret');
    expect(new Headers(options.headers).get('X-Spot64-Shell-Token')).toBe(server.token);
    expect(headers.has('X-Spot64-Shell-Token')).toBe(false);
  });

  it('never sends the shell token to another host, port or non-API URL', async () => {
    const platform = await import('./platform');
    await platform.initializeDesktop();
    const fetch = vi.fn();
    vi.stubGlobal('fetch', fetch);
    for (const url of ['https://example.com/v1/bots', '//example.com/v1/bots', 'http://127.0.0.1:43124/v1/bots', '/v10/bots', '/v1/%2e%2e/health']) {
      await expect(platform.apiFetch(url)).rejects.toThrow('connected loopback server');
    }
    expect(fetch).not.toHaveBeenCalled();
  });

  it('updates the connection after restart while leaving the page origin and stored identity alone', async () => {
    const platform = await import('./platform');
    await platform.initializeDesktop();
    const origin = window.location.origin;
    localStorage.setItem('spot64_player_id', 'existing-player');
    const pending = Promise.withResolvers<typeof server>();
    invoke.mockReturnValueOnce(pending.promise);
    const restart = platform.restartDesktopServer();
    expect(invoke).toHaveBeenLastCalledWith('restart_server');
    const fetch = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal('fetch', fetch);
    const request = platform.apiFetch(`${platform.apiBase()}/bots`);
    expect(fetch).not.toHaveBeenCalled();
    pending.resolve({ ...server, port: 43210, token: 'replacement-secret' });
    await Promise.all([restart, request]);
    expect(fetch.mock.calls[0][0]).toBe('http://127.0.0.1:43210/v1/bots');
    expect(new Headers(fetch.mock.calls[0][1].headers).get('X-Spot64-Shell-Token')).toBe('replacement-secret');
    expect(window.location.origin).toBe(origin);
    expect(localStorage.getItem('spot64_player_id')).toBe('existing-player');
    localStorage.removeItem('spot64_player_id');
  });

  it('preserves the log path on startup and later server failures and invalidates the old connection', async () => {
    const platform = await import('./platform');
    const failure = { kind: 'stopped', message: 'Server exited', logPath: '/tmp/spot64/server.log' };
    invoke.mockRejectedValueOnce(failure);
    await expect(platform.initializeDesktop()).rejects.toBe(failure);
    await expect(platform.apiFetch('/v1/bots')).rejects.toBe(failure);
    await platform.restartDesktopServer();
    invoke.mockRejectedValueOnce(failure);
    await expect(platform.refreshDesktopConnection()).rejects.toBe(failure);
    await expect(platform.apiFetch('/v1/bots')).rejects.toBe(failure);
  });

  it('reveals only the shell-owned log without accepting a client-supplied path', async () => {
    const platform = await import('./platform');
    await platform.showServerLog();
    expect(invoke).toHaveBeenLastCalledWith('show_server_log');
  });

  it('records a successful tokened create-player request from the bundled page origin', async () => {
    const platform = await import('./platform');
    invoke.mockResolvedValueOnce({ ...server, smoke: true });
    vi.stubGlobal('window', { location: { protocol: 'tauri:', host: 'localhost', origin: 'null' } });
    const json = vi.fn().mockResolvedValue({ id: 'smoke-player', access_token: 'player-secret' });
    const fetch = vi.fn().mockResolvedValue({ ok: true, status: 200, json });
    vi.stubGlobal('fetch', fetch);
    await platform.initializeDesktop();
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0][0]).toBe('http://127.0.0.1:43123/v1/players');
    const options = fetch.mock.calls[0][1] as RequestInit;
    expect(options.method).toBe('POST');
    expect(JSON.parse(options.body as string)).toMatchObject({ display_name: 'Desktop smoke' });
    expect(new Headers(options.headers).get('X-Spot64-Shell-Token')).toBe(server.token);
    expect(json).toHaveBeenCalledOnce();
    expect(invoke).toHaveBeenLastCalledWith('smoke_complete', { origin: 'tauri://localhost', path: '/v1/players', status: 200 });
  });

  it('opens the ordinary analysis board with only the fresh smoke player', async () => {
    const platform = await import('./platform');
    const { getPlayerAuthorizationHeader, getStoredPlayerId } = await import('./api/client');
    invoke.mockResolvedValueOnce({ ...server, smoke: true, smoke_board: true });
    const originPath = window.location.pathname + window.location.search;
    const fetch = vi.fn().mockResolvedValue({
      ok: true, status: 200,
      json: async () => ({ id: 'board-smoke-player', access_token: 'player-secret' }),
    });
    vi.stubGlobal('fetch', fetch);
    localStorage.setItem('spot64_player_id', 'previous-player');
    const previous = { Authorization: 'Bearer previous-secret' };
    const early = expect(platform.apiFetch('/v1/players/previous-player/games', { headers: previous }))
      .rejects.toMatchObject({ name: 'AbortError' });
    const frame = document.createElement('div');
    frame.dataset.testid = 'free-analysis-board';
    const board = document.createElement('cg-board');
    frame.append(board);
    vi.spyOn(board, 'getBoundingClientRect').mockReturnValue(new DOMRect(0, 0, 456, 456));
    try {
      const open = vi.fn(() => { document.body.append(frame); });
      await platform.initializeDesktop(open);
      await early;
      expect(open).toHaveBeenCalledExactlyOnceWith(true);
      expect(window.location.pathname).toBe('/analysis');
      expect(getStoredPlayerId()).toBe('board-smoke-player');
      await expect(platform.apiFetch('/v1/players/previous-player/games', { headers: previous }))
        .rejects.toMatchObject({ name: 'AbortError' });
      await platform.apiFetch('/v1/players/board-smoke-player/games', { headers: getPlayerAuthorizationHeader('board-smoke-player') });
      expect(fetch.mock.calls.map(([url]) => url)).toEqual([
        'http://127.0.0.1:43123/v1/players',
        'http://127.0.0.1:43123/v1/players/board-smoke-player/games',
      ]);
      expect(invoke).toHaveBeenLastCalledWith('smoke_complete', {
        origin: `${window.location.protocol}//${window.location.host}`,
        path: '/v1/players', status: 200,
      });
    } finally {
      window.history.replaceState({}, '', originPath);
      frame.remove();
    }
  });

  it('plays a bundled-engine move before recording packaged smoke success', async () => {
    const platform = await import('./platform');
    invoke.mockResolvedValueOnce({ ...server, smoke: true, smoke_engine: true });
    const fetch = vi.fn()
      .mockResolvedValueOnce({
        ok: true, status: 200,
        json: async () => ({ id: 'engine-smoke-player', access_token: 'player-secret' }),
      })
      .mockResolvedValueOnce({
        ok: true, status: 200, json: async () => ({ opponent_move: 'e2e4' }),
      });
    vi.stubGlobal('fetch', fetch);
    await platform.initializeDesktop();
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(fetch.mock.calls[1][0]).toBe('http://127.0.0.1:43123/v1/play-sessions');
    const options = fetch.mock.calls[1][1] as RequestInit;
    expect(new Headers(options.headers).get('Authorization')).toBe('Bearer player-secret');
    expect(new Headers(options.headers).get('X-Spot64-Shell-Token')).toBe(server.token);
    expect(JSON.parse(options.body as string)).toMatchObject({
      player_id: 'engine-smoke-player', player_color: 'black',
    });
    expect(invoke).toHaveBeenLastCalledWith('smoke_complete', expect.anything());
    expect(JSON.stringify(invoke.mock.calls)).not.toContain('player-secret');
  });

  it('does not certify packaged smoke without a bot move', async () => {
    const platform = await import('./platform');
    invoke.mockResolvedValueOnce({ ...server, smoke: true, smoke_engine: true });
    const fetch = vi.fn()
      .mockResolvedValueOnce({
        ok: true, status: 200,
        json: async () => ({ id: 'engine-smoke-player', access_token: 'player-secret' }),
      })
      .mockResolvedValueOnce({
        ok: true, status: 200, json: async () => ({ opponent_move: null }),
      });
    vi.stubGlobal('fetch', fetch);
    await expect(platform.initializeDesktop()).rejects.toThrow('bot move');
    expect(invoke).not.toHaveBeenCalledWith('smoke_complete', expect.anything());
  });

  it('does not record smoke success after an unsuccessful API response', async () => {
    const platform = await import('./platform');
    invoke.mockResolvedValueOnce({ ...server, smoke: true });
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, status: 401 }));
    await expect(platform.initializeDesktop()).rejects.toThrow('HTTP 401');
    expect(invoke).not.toHaveBeenCalledWith('smoke_complete', expect.anything());
    expect(invoke).toHaveBeenLastCalledWith('smoke_failed', {
      origin: `${window.location.protocol}//${window.location.host}`,
      reason: 'Error: Desktop smoke request failed: HTTP 401',
    });
  });

  it('redacts the shell credential from smoke failure diagnostics', async () => {
    const platform = await import('./platform');
    invoke.mockResolvedValueOnce({ ...server, smoke: true });
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new Error(`Blocked ${server.token}`)));
    await expect(platform.initializeDesktop()).rejects.toThrow('Blocked');
    expect(invoke).toHaveBeenLastCalledWith('smoke_failed', {
      origin: `${window.location.protocol}//${window.location.host}`,
      reason: 'Error: Blocked [redacted]',
    });
  });
});
