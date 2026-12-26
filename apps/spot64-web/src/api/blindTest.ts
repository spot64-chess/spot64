import { apiBase, apiFetch } from '../platform';
import { ensurePlayerAuthorization, getOrCreatePlayerId, getPlayerAuthorizationHeader, requestFailure } from './client';
import type { BlindAnswerCreate, BlindTestResult, BlindTestState } from './types';

async function request<T>(path: string, action: string, method = 'GET', input?: BlindAnswerCreate): Promise<T> {
  const playerId = await ensurePlayerAuthorization(getOrCreatePlayerId());
  const response = await apiFetch(`${apiBase()}/blind-test${path}`, {
    method,
    headers: { ...getPlayerAuthorizationHeader(playerId), ...(input ? { 'Content-Type': 'application/json' } : {}) },
    ...(input ? { body: JSON.stringify(input) } : {}),
  });
  if (!response.ok) throw await requestFailure(response, action, `Blind test request failed (${response.status})`);
  return await response.json() as T;
}

const testPath = (id: string) => `/tests/${encodeURIComponent(id)}`;

export const BlindTestApi = {
  state: () => request<BlindTestState>('', 'load the test'),
  start: () => request<BlindTestState>('/tests', 'start the test', 'POST'),
  rest: () => request<BlindTestState>('/rest', 'rest these ideas', 'POST'),
  // Declines what is offered, or ends a rest early.
  decline: () => request<BlindTestState>('/decline', 'save your choice', 'POST'),
  nextPart: (id: string) => request<BlindTestState>(`${testPath(id)}/parts`, 'open the next part', 'POST'),
  answer: (id: string, input: BlindAnswerCreate) => request<BlindTestState>(`${testPath(id)}/answers`, 'save your move', 'POST', input),
  stop: (id: string) => request<BlindTestState>(`${testPath(id)}/close`, 'stop the test', 'POST'),
  // Null until the second test is over.
  result: () => request<BlindTestResult | null>('/result', 'load your test results'),
};
