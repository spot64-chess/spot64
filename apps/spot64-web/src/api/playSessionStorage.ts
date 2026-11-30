import { update } from 'idb-keyval';
import type { QueuedMove } from './offlineQueue';

export const ACTIVE_PLAY_SESSION_STORAGE_KEY = 'spot64_active_play_session_id';
export const QUEUED_MOVES_KEY = 'spot64_offline_moves';

/** Discard only the sessions the server has confirmed were deleted. */
export async function discardDeletedSessionState(sessionIds: readonly string[]): Promise<void> {
  if (sessionIds.length === 0) return;
  const deleted = new Set(sessionIds);
  const active = localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY);
  if (active !== null && deleted.has(active)) localStorage.removeItem(ACTIVE_PLAY_SESSION_STORAGE_KEY);
  await update<QueuedMove[]>(QUEUED_MOVES_KEY, queue => (queue ?? []).filter(move => !deleted.has(move.sessionId)));
}
