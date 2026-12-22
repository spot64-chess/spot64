import { apiBase, apiFetch } from '../platform';
import { ApiRequestError, getPlayerAuthorizationHeader, requestFailure } from './client';
import type { components } from './schema.gen';

export type TrainingRecordImport = components['schemas']['TrainingRecordImport'];

const EXPORT_NOTICE = 'Spot64-Archive-Notice';
/** The server's own limit, checked before the file is read into memory. */
const MAX_ARCHIVE_BYTES = 256 * 1024 * 1024;
/** What each refusal means here; `errorWords` gives the advice for each code. */
const ARCHIVE_REFUSALS: Record<number, string> = {
  400: 'archive_unreadable', 401: 'archive_no_key', 403: 'archive_no_key', 409: 'archive_player_exists', 413: 'archive_too_large',
};
const TRAINING_REFUSALS: Record<number, string> = {
  400: 'training_record_unreadable', 409: 'training_record_conflict', 413: 'training_record_too_large',
};

function refusal(error: ApiRequestError, codes: Record<number, string>): ApiRequestError {
  return new ApiRequestError(error.message, error.status, error.code ?? codes[error.status] ?? null, error.action, error.technicalDetail);
}

/** The player a chosen archive holds. Refused when this app has no key for that player, because the restore needs it. */
async function archivePlayerId(file: Blob): Promise<string> {
  if (file.size > MAX_ARCHIVE_BYTES) {
    throw new ApiRequestError('The file is too large.', 413, 'archive_too_large', 'restore the player archive');
  }
  let document: unknown = null;
  try { document = JSON.parse(await file.text()); } catch { /* Not JSON: refused below. */ }
  const player = document !== null && typeof document === 'object' && 'player' in document ? document.player : null;
  const id = player !== null && typeof player === 'object' && 'id' in player ? player.id : null;
  if (typeof id !== 'string' || !id) {
    throw new ApiRequestError('The file names no player.', 400, 'archive_unreadable', 'restore the player archive');
  }
  archiveKey(id);
  return id;
}

function archiveKey(playerId: string): Record<string, string> {
  try { return getPlayerAuthorizationHeader(playerId); }
  catch (cause) {
    const text = cause instanceof Error ? cause.message : undefined;
    throw new ApiRequestError('No key for the archive\u2019s player.', 403, 'archive_no_key', 'restore the player archive', text);
  }
}

export const PlayerRecordsApi = {
  /** The archive, and the server's notice when it is too large to restore as it is. */
  saveArchive: async (playerId: string): Promise<{ file: Blob; notice: string | null }> => {
    const response = await apiFetch(`${apiBase()}/exports`, {
      method: 'POST', headers: { ...getPlayerAuthorizationHeader(playerId), 'Content-Type': 'application/json' },
      body: JSON.stringify({ player_id: playerId }),
    });
    if (!response.ok) throw await requestFailure(response, 'save the player archive');
    return { file: await response.blob(), notice: response.headers.get(EXPORT_NOTICE) };
  },
  archivePlayerId,
  restoreArchive: async (playerId: string, file: Blob): Promise<void> => {
    const response = await apiFetch(`${apiBase()}/imports`, {
      method: 'POST', headers: { ...archiveKey(playerId), 'Content-Type': 'application/json' }, body: file,
    });
    if (!response.ok) throw refusal(await requestFailure(response, 'restore the player archive'), ARCHIVE_REFUSALS);
  },
  saveTrainingRecord: async (playerId: string): Promise<Blob> => {
    const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/training-record`, {
      headers: getPlayerAuthorizationHeader(playerId),
    });
    if (!response.ok) throw await requestFailure(response, 'save the training record');
    return await response.blob();
  },
  restoreTrainingRecord: async (playerId: string, file: Blob): Promise<TrainingRecordImport> => {
    const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/training-record`, {
      method: 'POST', headers: { ...getPlayerAuthorizationHeader(playerId), 'Content-Type': 'application/json' }, body: file,
    });
    if (!response.ok) throw refusal(await requestFailure(response, 'restore the training record'), TRAINING_REFUSALS);
    return await response.json() as TrainingRecordImport;
  },
};
