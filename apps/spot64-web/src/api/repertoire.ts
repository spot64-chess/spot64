import { apiBase, apiFetch } from '../platform';
import { requestFailure, ensurePlayerAuthorization, getOrCreatePlayerId, getPlayerAuthorizationHeader } from './client';
import type { RepertoireAttemptInput, RepertoireAttemptRead, RepertoireDeviationReport, RepertoireImport, RepertoireRead } from './types';

async function request<T>(path: string, method: 'GET' | 'POST', action: string, body?: RepertoireImport | RepertoireAttemptInput): Promise<T> {
  const playerId = await ensurePlayerAuthorization(getOrCreatePlayerId());
  const response = await apiFetch(`${apiBase()}/repertoires${path}`, {
    method,
    headers: { ...getPlayerAuthorizationHeader(playerId), ...(body ? { 'Content-Type': 'application/json' } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  const result: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = result && typeof result === 'object' && 'detail' in result ? result.detail : null;
    throw await requestFailure(response, action, typeof detail === 'string' ? detail : `Repertoire request failed (${response.status})`, result);
  }
  return result as T;
}

export const RepertoireApi = {
  list: () => request<RepertoireRead[]>('', 'GET', 'load your repertoires'),
  importPgn: (pgn: string) => request<RepertoireRead[]>('', 'POST', 'import the repertoire', { pgn }),
  deviations: (id: string) => request<RepertoireDeviationReport>(`/${encodeURIComponent(id)}/deviations`, 'GET', 'compare your games'),
  review: (id: string, attempt: RepertoireAttemptInput) => request<RepertoireAttemptRead>(`/${encodeURIComponent(id)}/attempts`, 'POST', 'save your practice move', attempt),
};
