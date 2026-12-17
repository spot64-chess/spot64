import { createHash, randomUUID } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, type APIRequestContext, type Page } from '@playwright/test';
import { Chess } from 'chess.js';
import type { CheckpointAnswerRead, CheckpointAttemptRead, CheckpointPositionRead, PathRead } from '../../src/api/types';
import { FOUNDATIONS_ROUTE, foundationsAttemptPath, foundationsUnitPath } from '../../src/foundationsRoute';
import { type Player } from './seed';

interface PackPage {
  id: string; title: string; role: 'introduction' | 'example' | 'checkpoint';
  fen: string; concepts?: string[]; answers: { move: string }[];
}
interface PackUnit {
  id: string; title: string; concepts: string[]; pages: PackPage[];
  checkpoint: { positions: number; review: number; pass: number };
}
interface Pack { id: string; title: string; version: string; chapters: PackUnit[] }

const packFile = readFileSync(resolve(import.meta.dirname, '../../../../src/spot64/learning/foundations-path.json'));
const pack = JSON.parse(packFile.toString()) as Pack;
const unit = (id: string) => pack.chapters.find(item => item.id === id)!;
const attack = unit('attack-and-defence');
const exchange = unit('piece-value-and-exchanges');
const hanging = unit('hanging-pieces');
const check = unit('check-and-checkmate');
const introduction = attack.pages.find(page => page.role === 'introduction')!;
const example = attack.pages.find(page => page.role === 'example')!;

interface FoundationsData {
  player: Player;
  open: CheckpointAttemptRead;
  passed: CheckpointAttemptRead;
  failed: CheckpointAttemptRead;
}
const prepared = new WeakMap<Player, Promise<FoundationsData>>();

// The engine checks every page of the shipped path for each new player: about 2 minutes for eight units on a
// developer laptop. A test that prepares the path waits for that and then plays three checkpoints.
const PATH_CHECK_MS = 300_000;
export const FOUNDATIONS_TEST_MS = 600_000;

export function designFoundations(request: APIRequestContext, seedPlayer: Player): Promise<FoundationsData> {
  const existing = prepared.get(seedPlayer);
  if (existing) return existing;
  const fixture = prepare(request);
  prepared.set(seedPlayer, fixture);
  return fixture;
}

async function prepare(request: APIRequestContext): Promise<FoundationsData> {
  const player = { id: randomUUID(), token: '' };
  async function api<T>(path: string, data?: unknown, method = data === undefined ? 'GET' : 'POST'): Promise<T> {
    const response = await request.fetch(`/v1${path}`, {
      method, data, headers: player.token ? { Authorization: `Bearer ${player.token}` } : {},
    });
    if (!response.ok()) throw new Error(`${path}: ${response.status()} ${await response.text()}`);
    return await response.json() as T;
  }
  player.token = (await api<{ access_token: string }>('/players', { id: player.id, display_name: 'Foundations' })).access_token;

  // Import completed history for the spent unit rather than making the suite wait through retries.
  // The other three states are reached by playing real attempts against the shipped pack below.
  const { positions, review, pass } = check.checkpoint;
  const ownCount = positions - review;
  const checkpointPages = check.pages.filter(page => page.role === 'checkpoint');
  const own = checkpointPages.filter(page => page.concepts?.some(concept => check.concepts.includes(concept)));
  const reviewPages = checkpointPages.filter(page => !own.includes(page));
  const then = '2025-01-01T00:00:00Z';
  const packHash = createHash('sha256').update(packFile).digest('hex');
  const attempts = [];
  const shown = [];
  for (let offset = 0; offset < own.length; offset += ownCount) {
    const id = randomUUID();
    attempts.push({
      id, player_id: player.id, pack_id: pack.id, pack_version: pack.version, pack_sha256: packHash,
      unit_id: check.id, state: 'interrupted', positions, review, pass_mark: pass, started_at: then, finished_at: then, retry_from: null,
    });
    const reviews = reviewPages.slice(offset / ownCount * review, (offset / ownCount + 1) * review);
    const pages = [...own.slice(offset, offset + ownCount).map(page => ({ page, review: false })), ...reviews.map(page => ({ page, review: true }))];
    shown.push(...pages.map(({ page, review }, i) => ({
      id: randomUUID(), attempt_id: id, player_id: player.id, position: i, page_id: page.id,
      review, position_key: new Chess(page.fen).fen().split(' ').slice(0, 4).join(' '), concepts: page.concepts ?? [],
      served_at: then, answered_at: null, move: null, verdict: null,
    })));
  }
  // Import accepts only a complete archive, so restore the new player's own export with that history added.
  const archive = await api<{ player: Record<string, unknown> }>('/exports', { player_id: player.id });
  await api(`/players/${player.id}/data`, { dry_run: false, confirmation: `delete-${player.id}` }, 'DELETE');
  await api('/imports', {
    ...archive, player: { ...archive.player, created_at: then }, checkpoint_attempts: attempts, checkpoint_positions: shown,
  });
  await api<PathRead>('/foundations', {});
  await expect.poll(async () => (await api<PathRead>('/foundations')).state, { timeout: PATH_CHECK_MS, intervals: [1500] }).toBe('verified');

  const start = (id: string) => api<CheckpointAttemptRead>(`/foundations/units/${id}/attempts`, {});
  async function answer(attempt: CheckpointAttemptRead, choose: (position: CheckpointPositionRead) => string) {
    const current = attempt.current;
    if (!current) throw new Error('Expected an unanswered checkpoint position');
    return await api<CheckpointAnswerRead>(`/foundations/attempts/${attempt.id}/answers`, { position: current.position, move: choose(current) });
  }
  const correct = (position: CheckpointPositionRead) => pack.chapters.flatMap(item => item.pages)
    .find(page => page.id === position.page_id)!.answers[0].move;
  const wrong: Record<string, string> = { 'hanging-pieces-c01': 'g1h1', 'hanging-pieces-c02': 'g7h8' };
  async function finish(id: string, choose: (position: CheckpointPositionRead) => string) {
    let attempt = await start(id);
    while (attempt.current) attempt = (await answer(attempt, choose)).attempt;
    return attempt;
  }
  const open = (await answer(await start(attack.id), correct)).attempt;
  const passed = await finish(exchange.id, correct);
  const failed = await finish(hanging.id, position => wrong[position.page_id] ?? correct(position));
  expect(passed.state).toBe('passed');
  expect(failed.state).toBe('failed');
  return { player, open, passed, failed };
}

export const foundationsScreens = [
  { name: 'foundations-list', path: () => FOUNDATIONS_ROUTE, title: pack.title, board: false },
  { name: 'foundations-unit', path: () => foundationsUnitPath(attack.id), title: attack.title, board: false },
  { name: 'foundations-introduction', path: () => foundationsUnitPath(attack.id, introduction.id), title: introduction.title, board: false },
  { name: 'foundations-example', path: () => foundationsUnitPath(attack.id, example.id), title: example.title, board: true },
  { name: 'foundations-checkpoint', path: (data: FoundationsData) => foundationsAttemptPath(data.open.id), title: `Position 2 of ${attack.checkpoint.positions}`, board: true },
  { name: 'foundations-passed', path: (data: FoundationsData) => foundationsAttemptPath(data.passed.id), title: 'Passed', board: false },
  { name: 'foundations-not-passed', path: (data: FoundationsData) => foundationsAttemptPath(data.failed.id), title: 'Not passed yet', board: false },
  { name: 'foundations-waiting', path: () => foundationsUnitPath(hanging.id), title: hanging.title, text: 'Waiting for a retry', board: false },
  { name: 'foundations-no-unseen', path: () => foundationsUnitPath(check.id), title: check.title, text: 'No unseen positions left', board: false },
];

export async function visitFoundations(page: Page, screen: typeof foundationsScreens[number], data: FoundationsData) {
  await page.goto(screen.path(data));
  await expect(page.getByRole('heading', { name: screen.title, exact: true })).toBeVisible();
  if (screen.text) await expect(page.getByText(screen.text, { exact: true })).toBeVisible();
}
