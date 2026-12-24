import { apiBase, apiFetch } from '../platform';
import { ensurePlayerAuthorization, getOrCreatePlayerId, getPlayerAuthorizationHeader, requestFailure } from './client';
import type { CheckpointAnswerCreate, CheckpointAnswerRead, CheckpointAttemptRead, PathRead, UnitOpeningRead } from './types';

async function request<T>(path: string, action: string, method = 'GET', input?: CheckpointAnswerCreate): Promise<T> {
  const playerId = await ensurePlayerAuthorization(getOrCreatePlayerId());
  const response = await apiFetch(`${apiBase()}/foundations${path}`, {
    method,
    headers: { ...getPlayerAuthorizationHeader(playerId), ...(input ? { 'Content-Type': 'application/json' } : {}) },
    ...(input ? { body: JSON.stringify(input) } : {}),
  });
  if (!response.ok) throw await requestFailure(response, action, `Foundations request failed (${response.status})`);
  return await response.json() as T;
}

const attemptPath = (id: string) => `/attempts/${encodeURIComponent(id)}`;

export const FoundationsApi = {
  // Opening installs, updates or re-checks the path; reading it starts no engine work.
  open: () => request<PathRead>('', 'open the foundations path', 'POST'),
  path: () => request<PathRead>('', 'load the foundations path'),
  // Records when the player opened the unit; Spot64 keeps the first and the last time.
  openUnit: (unitId: string) => request<UnitOpeningRead>(`/units/${encodeURIComponent(unitId)}/openings`, 'save that you opened this unit', 'POST'),
  start: (unitId: string) => request<CheckpointAttemptRead>(`/units/${encodeURIComponent(unitId)}/attempts`, 'start the checkpoint', 'POST'),
  attempt: (id: string) => request<CheckpointAttemptRead>(attemptPath(id), 'load the checkpoint'),
  answer: (id: string, input: CheckpointAnswerCreate) => request<CheckpointAnswerRead>(`${attemptPath(id)}/answers`, 'check the checkpoint move', 'POST', input),
};
