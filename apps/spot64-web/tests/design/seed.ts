import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { setTimeout as delay } from 'node:timers/promises';
import type { APIRequestContext, Page } from '@playwright/test';
import type { StartupFailure } from '../../src/errorWords';

const ROOT = resolve(import.meta.dirname, '../../../..');

export interface Player { id: string; token: string }
export interface Seed { player: Player; games: string[]; fresh: Player; coach: Player }

/** Public-domain scores. The reference game is the repository's own fixture. */
const GAMES: [string, 'white' | 'black'][] = [
  [readFileSync(resolve(ROOT, 'tests/fixtures/reference_amateur_game.pgn'), 'utf8'), 'white'],
  [`[Event "Paris"]
[White "Morphy, Paul"]
[Black "Duke Karl / Count Isouard"]
[Result "1-0"]

1. e4 e5 2. Nf3 d6 3. d4 Bg4 4. dxe5 Bxf3 5. Qxf3 dxe5 6. Bc4 Nf6 7. Qb3 Qe7 8. Nc3 c6 9. Bg5 b5 10. Nxb5 cxb5 11. Bxb5+ Nbd7 12. O-O-O Rd8 13. Rxd7 Rxd7 14. Rd1 Qe6 15. Bxd7+ Nxd7 16. Qb8+ Nxb8 17. Rd8# 1-0`, 'black'],
  [`[Event "London"]
[White "Anderssen, Adolf"]
[Black "Kieseritzky, Lionel"]
[Result "1-0"]

1. e4 e5 2. f4 exf4 3. Bc4 Qh4+ 4. Kf1 b5 5. Bxb5 Nf6 6. Nf3 Qh6 7. d3 Nh5 8. Nh4 Qg5 9. Nf5 c6 10. g4 Nf6 11. Rg1 cxb5 12. h4 Qg6 13. h5 Qg5 14. Qf3 Ng8 15. Bxf4 Qf6 16. Nc3 Bc5 17. Nd5 Qxb2 18. Bd6 Bxg1 19. e5 Qxa1+ 20. Ke2 Na6 21. Nxg7+ Kd8 22. Qf6+ Nxf6 23. Be7# 1-0`, 'black'],
];

async function send<T>(request: APIRequestContext, path: string, token?: string, data?: unknown, method = 'POST'): Promise<T> {
  const response = await request.fetch(`/v1${path}`, {
    method, data, headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!response.ok()) throw new Error(`${method} ${path}: ${response.status()} ${await response.text()}`);
  return await response.json() as T;
}

async function createPlayer(request: APIRequestContext, name: string): Promise<Player> {
  const id = crypto.randomUUID();
  const { access_token: token } = await send<{ access_token: string }>(request, '/players', undefined, { id, display_name: name });
  return { id, token };
}

async function analysedGame(request: APIRequestContext, player: Player, pgn: string, owner_color: 'white' | 'black'): Promise<string> {
  const game = await send<{ id: string }>(request, '/games', player.token, { pgn, player_id: player.id, owner_color });
  const job = await send<{ id: string; status: string }>(request, `/games/${game.id}/analysis-jobs`, player.token);
  for (let state = job.status; state !== 'completed';) {
    if (state === 'failed') throw new Error(`Analysis of game ${game.id} failed`);
    await delay(500);
    state = (await send<{ status: string }>(request, `/analysis-jobs/${job.id}`, player.token, undefined, 'GET')).status;
  }
  return game.id;
}

/** White has a rook win but gives it away on the selected move. */
export async function seedEndgameReview(request: APIRequestContext): Promise<{ player: Player; path: string }> {
  const player = await createPlayer(request, 'Anna');
  await send(request, `/players/${player.id}/onboarding`, player.token, { action: 'skip' });
  const id = await analysedGame(request, player, `[Event "Rook ending"]
[White "Anna"]
[Black "Opponent"]
[SetUp "1"]
[FEN "4k3/r7/P7/8/8/8/p7/R3K3 w - - 0 1"]
[Result "*"]

1. Rxa2 Rxa6 2. Rxa6 Kd7 3. Rd6+ *`, 'white');
  return { player, path: `/games/${id}/analysis?ply=5` };
}

/** The same game at its first move, six pieces: review offers the online lookup. */
export async function seedOnlineLookupReview(request: APIRequestContext): Promise<{ player: Player; path: string }> {
  const seeded = await seedEndgameReview(request);
  return { ...seeded, path: seeded.path.replace('ply=5', 'ply=1') };
}

/** Real data through the real API: analysed games, a coach link, and a new player with nothing. */
export async function seed(request: APIRequestContext): Promise<Seed> {
  const player = await createPlayer(request, 'Anna');
  const fresh = await createPlayer(request, 'New player');
  const coach = await createPlayer(request, 'Coach');
  await send(request, `/players/${player.id}/onboarding`, player.token, { action: 'skip' });
  const games: string[] = [];
  for (const [pgn, color] of GAMES) games.push(await analysedGame(request, player, pgn, color));
  // One game stays without analysis, so the review screen's first state can be photographed.
  const plain = await send<{ id: string }>(request, '/games', player.token, { pgn: GAMES[1][0].replace('"Paris"', '"Paris, replay"'), player_id: player.id, owner_color: 'white' });
  games.push(plain.id);
  await send(request, `/coaches/${coach.id}/students/${player.id}`, player.token);
  // Train offers the first test once, before a lesson; blindTest.ts has the players who take it.
  await send(request, '/blind-test/decline', player.token);
  return { player, games, fresh, coach };
}

export async function signIn(page: Page, player: Player): Promise<void> {
  await page.addInitScript(({ id, token }) => {
    localStorage.setItem('spot64_player_id', id);
    localStorage.setItem(`spot64_player_token:${id}`, token);
  }, player);
}

/** The desktop app's page, without the native window. `invoke` answers come from here. */
export async function asDesktopApp(page: Page, options: { update?: object; failure?: StartupFailure } = {}): Promise<void> {
  await page.addInitScript(({ update, failure }) => {
    const status = {
      revision: 1, state: 'available', installedVersion: '1.2.0', availableVersion: '1.3.0', percent: null,
      lastChecked: 1_790_000_000_000, checkAutomatically: true, preview: false, reason: null,
      downloadUrl: 'https://example.invalid/', releaseNotesUrl: 'https://example.invalid/', ...update,
    };
    Object.assign(globalThis, {
      isTauri: true,
      __TAURI_EVENT_PLUGIN_INTERNALS__: { unregisterListener: () => undefined },
      __TAURI_INTERNALS__: {
        transformCallback: () => 1,
        unregisterCallback: () => undefined,
        invoke: (command: string) => {
          if (command === 'desktop_connection' || command === 'restart_server') {
            return failure ? Promise.reject(failure) : Promise.resolve({ port: Number(location.port), token: 'screens', smoke: false });
          }
          return Promise.resolve(command.endsWith('update_status') ? status : command === 'plugin:event|listen' ? 1 : null);
        },
      },
    });
  }, options);
  // A mocked stream cannot stay open, so the import is finished.
  const done = { revision: 2, status: 'succeeded', phase: 'save', done: 50_000, total: 50_000, unit: 'puzzles', bytes_per_second: null, error: null,
    summary: { accepted: 50_000, inserted: 50_000, existing: 0, read: 412_000 } };
  await page.route('**/v1/app/puzzle-import**', route => route.fulfill(route.request().url().endsWith('/events')
    ? { contentType: 'application/x-ndjson', body: `${JSON.stringify(done)}\n` } : { json: done }));
  const tables = {
    revision: 1, status: 'idle', files_done: 36, files_total: 220, bytes_done: 16_000_000, bytes_total: 979_611_840,
    bytes_per_second: null, error: null, error_code: null, installed: {
      complete: false, materials_covered: 0, materials_total: 110, covered_materials: [], files_on_disk: 36, bytes_on_disk: 16_000_000, rejected_files: [],
    },
  };
  await page.route('**/v1/app/endgame-tables**', route => route.fulfill(route.request().url().endsWith('/events')
    ? { contentType: 'application/x-ndjson', body: `${JSON.stringify(tables)}\n` } : { json: tables }));
}
