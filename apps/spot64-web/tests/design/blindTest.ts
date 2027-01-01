import { randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, type APIRequestContext, type Page } from '@playwright/test';
import { Chess } from 'chess.js';
import { TEST_ANSWERS_ROUTE } from '../../src/blindTestRoute';
import { signIn, type Player } from './seed';

interface Probe { id: string; fen: string; accepted_moves: string[]; test_set: number; idea?: string }

const probes = JSON.parse(readFileSync(resolve(import.meta.dirname, '../../../../src/spot64/content/transfer_probes.json'), 'utf8')) as Probe[];
const FORK = 'tactics.fork.knight';
const THREAT = 'threat_processing.missed_direct_threat';
const HANGING = 'board_awareness.hanging_piece';
// Foundations units that each teach one idea: opening one trains it.
const UNITS = { [FORK]: 'double-attacks-and-forks', [THREAT]: 'opponent-threats' };

const daysAgo = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();

/** One idea's answers: how many of the ten are right. */
type Right = Record<string, number>;

function testRecords(player: string, kind: 'first' | 'second', days: number, right: Right, trained: Partial<Record<string, string>>) {
  const id = randomUUID();
  const at = daysAgo(days);
  const set = kind === 'first' ? 1 : 2;
  const chosen = Object.entries(right).flatMap(([idea, count]) => probes
    .filter(probe => probe.test_set === set && (probe.idea ?? 'safe') === idea).slice(0, 10)
    .map((probe, place) => ({ probe, passed: place < count })));
  return {
    test: { id, player_id: player, kind, created_at: at, rest_ideas: [], rest_until: null, test_set: set, opened_at: at, closed_at: at },
    positions: chosen.map(({ probe, passed }, number) => ({
      id: randomUUID(), test_id: id, player_id: player, part: 1, number, position_id: probe.id, fen: probe.fen, idea: probe.idea ?? null,
      served_at: at, answered_at: at, passed, last_trained_at: probe.idea ? trained[probe.idea] ?? null : null,
      move: passed ? probe.accepted_moves[0] : new Chess(probe.fen).moves({ verbose: true }).map(move => move.lan).find(move => !probe.accepted_moves.includes(move))!,
    })),
  };
}

/** A player with a finished first test who trained two ideas `trained` days ago, and with `second` a finished second test. */
async function taker(request: APIRequestContext, trained: number, second = false): Promise<Player> {
  const player = { id: randomUUID(), token: '' };
  async function api<T>(path: string, data: unknown, method = 'POST'): Promise<T> {
    const response = await request.fetch(`/v1${path}`, { method, data, headers: player.token ? { Authorization: `Bearer ${player.token}` } : {} });
    if (!response.ok()) throw new Error(`${path}: ${response.status()} ${await response.text()}`);
    return await response.json() as T;
  }
  player.token = (await api<{ access_token: string }>('/players', { id: player.id, display_name: 'Tests' })).access_token;
  const archive = await api<{ player: Record<string, unknown> }>('/exports', { player_id: player.id });
  await api(`/players/${player.id}/data`, { dry_run: false, confirmation: `delete-${player.id}` }, 'DELETE');
  const opened = daysAgo(trained);
  const tests = [testRecords(player.id, 'first', 100, { [FORK]: 3, [THREAT]: 4, [HANGING]: 5, safe: 6 }, {})];
  if (second) tests.push(testRecords(player.id, 'second', 1, { [FORK]: 9, [THREAT]: 8, [HANGING]: 5, safe: 7 }, { [FORK]: opened, [THREAT]: opened }));
  await api('/imports', {
    ...archive, player: { ...archive.player, created_at: daysAgo(200) },
    unit_openings: Object.values(UNITS).map(unit => ({
      id: randomUUID(), player_id: player.id, pack_id: 'spot64-foundations', unit_id: unit, first_opened_at: opened, last_opened_at: opened,
    })),
    blind_tests: tests.map(({ test }) => test), blind_test_positions: tests.flatMap(({ positions }) => positions),
  });
  return player;
}

/** Each screen of the two tests, with a player whose saved history leads to it. */
export const blindTestScreens: {
  name: string; board: boolean; setup: (request: APIRequestContext) => Promise<{ player: Player; path: string }>; open: (page: Page) => Promise<void>;
}[] = [
  { name: 'test-offer', board: false, setup: async request => ({ player: await taker(request, 40), path: '/training' }),
    open: page => expect(page.getByRole('heading', { name: 'Your second test is ready' })).toBeVisible() },
  { name: 'test-rest', board: false, setup: async request => ({ player: await taker(request, 5), path: '/training' }),
    open: page => expect(page.getByRole('heading', { name: 'Rest some ideas before your second test?' })).toBeVisible() },
  { name: 'test-board', board: true, setup: async request => {
    const player = await taker(request, 40);
    const started = await request.post('/v1/blind-test/tests', { headers: { Authorization: `Bearer ${player.token}` } });
    expect(started.ok()).toBe(true);
    return { player, path: '/training' };
  }, open: page => expect(page.getByText('Position 1 of 10')).toBeVisible() },
  { name: 'test-result', board: false, setup: async request => ({ player: await taker(request, 40, true), path: '/profile#tests' }),
    open: page => expect(page.getByRole('heading', { name: 'Your two tests' })).toBeVisible() },
  { name: 'test-answers', board: true, setup: async request => ({ player: await taker(request, 40, true), path: TEST_ANSWERS_ROUTE }),
    open: page => expect(page.getByText(/^Position 1 of/)).toBeVisible() },
];

export async function visitBlindTest(page: Page, screen: typeof blindTestScreens[number]): Promise<void> {
  const { player, path } = await screen.setup(page.request);
  await signIn(page, player);
  await page.goto(path);
  await screen.open(page);
}
