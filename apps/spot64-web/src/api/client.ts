import { update } from 'idb-keyval';
import { apiBase, apiFetch } from '../platform';
import { readProgress } from './progress';
import { discardDeletedSessionState } from './playSessionStorage';
import { NetworkError } from './networkError';
import type {
  AnalysisJobRead,
  AnalysisProgress,
  HealthHintRead,
  BotRead,
  AttemptCreate,
  AttemptRead,
  CoachDashboard,
  CoachStudentDetail,
  SharedCoachesRead,
  FamousGameRead,
  OpeningFamilyRead,
  MissionCheckRead,
  HabitSummaryRead,
  GoalEdit,
  TargetStart,
  TargetRefresh,
  ExpectedPuzzleState,
  PuzzleMoveCreate,
  PuzzleHintCreate,
  PuzzleExplanationCreate,
  ProgressResetCreate,
  GameDeleteCreate,
  HealthHintRequest,
  OpponentMoveCreate,
  BotChoice,
  PlayerProfileUpdate,
  GameCreate,
  GameAnalysisStatusRead,
  GameRead,
  GameDeletionRead,
  OnlineGameImportRequest,
  OnlineGameImportResponse,
  GameLearningSessionRead,
  GameReviewRead,
  ReviewComparisonRead,
  ReviewExactRead,
  ProfileInsightsRead,
  LessonAttemptCreate,
  LessonAttemptRead,
  PlayAssistanceRead,
  PlayAssistanceRequest,
  PlayMoveCreate,
  PlayMoveResponse,
  PlayerCreate,
  PlayerRead,
  PlayerOnboardingRead,
  StrengthRead,
  PlayerGamesPage,
  PlayerRecurrenceReport,
  ConceptResultsReport,
  PatternsReport,
  PlayerProfileRead,
  PlayerProgressReport,
  PlaySessionCreate,
  PlaySessionRead,
  PositionRead,
  InsightStep,
  PositionInsightRequest,
  PositionExplanationRead,
  PositionExplanationRequest,
  PositionHealthRead,
  PositionHealthRequest,
  PositionAnalysisRead,
  PositionAnalysisRequest,
  VariantPositionRead,
  VariantPositionRequest,
  PuzzleRunRead,
  PuzzleStartRead,
  PuzzleRunCreate,
  PuzzleModesRead,
  PuzzleLibraryRead,
  PuzzleMistakesRead,
  PuzzleMistakeStartRead,
  PuzzleReviewRead,
  PuzzleMoveExplanationRead,
  ProgressResetRead,
  TrainingSessionRead,
  TrainingMode,
  WeeklyReport,
} from './types';

const PLAYER_TOKEN_STORAGE_PREFIX = 'spot64_player_token:';

const PLAYER_ID_STORAGE_KEY = 'spot64_player_id';

const pendingPlayerAuthorizations = new Map<string, Promise<string>>();

export class ApiRequestError extends Error {
  readonly status: number;
  readonly code: string | null;
  readonly action?: string;

  readonly technicalDetail?: string;

  constructor(message: string, status: number, code: string | null = null, action?: string, technicalDetail?: string) {
    super(message);
    this.status = status;
    this.code = code;
    this.action = action;
    this.technicalDetail = technicalDetail;
  }
}

export const analysisIsActive = (status: string | undefined) => status === 'pending' || status === 'running';

function waitForAnalysisRetry(delay: number, signal: AbortSignal): Promise<void> {
  signal.throwIfAborted();
  const { promise, resolve } = Promise.withResolvers<void>();
  const timer = setTimeout(finish, delay);
  function finish() {
    clearTimeout(timer);
    signal.removeEventListener('abort', finish);
    resolve();
  }
  signal.addEventListener('abort', finish, { once: true });
  return promise;
}

/** The pasted game is already in the player's games (409 duplicate_game). */
export class DuplicateGameError extends ApiRequestError {
  readonly gameId: string;

  constructor(gameId: string) {
    super('This game is already in your games.', 409, 'duplicate_game', 'import your game');
    this.gameId = gameId;
  }
}

export const BOT_PLAY_UNAVAILABLE_MESSAGE =
  'Bot play is unavailable under the active engine profile. Switch to the Stockfish profile to play the bot.';

/** Why the server cannot play the bot move (``detail.kind``); each has its own fix. */
export type BotPlayUnavailableKind = 'missing_capability' | 'policy_mismatch' | 'elo_out_of_range';

const BOT_PLAY_ADVICE: Record<BotPlayUnavailableKind, string> = {
  missing_capability: BOT_PLAY_UNAVAILABLE_MESSAGE,
  policy_mismatch: 'This game was started under another bot ladder than the server plays now, so it cannot continue. Start a new game.',
  elo_out_of_range: "The engine profile asks the engine for a strength it does not accept. Correct the profile's [ladder] elo values.",
};

/** The server's engine profile cannot play bot moves (503 bot_play_unavailable). */
export class BotPlayUnavailableError extends ApiRequestError {
  readonly reason: string | null;
  readonly kind: BotPlayUnavailableKind;

  constructor(reason: string | null, kind: BotPlayUnavailableKind = 'missing_capability') {
    super(kind === 'missing_capability' || !reason ? BOT_PLAY_ADVICE[kind] : `${BOT_PLAY_ADVICE[kind]} ${reason}`, 503, 'bot_play_unavailable', 'play the bot', kind === 'missing_capability' ? reason ?? undefined : undefined);
    this.reason = reason;
    this.kind = kind;
  }
}

/** A 503 ``detail`` naming bot_play_unavailable, or null. An unknown kind fails loudly. */
function botPlayUnavailable(detail: unknown): BotPlayUnavailableError | null {
  if (detail === null || typeof detail !== 'object' || !('code' in detail) || detail.code !== 'bot_play_unavailable') return null;
  const reason = 'reason' in detail && typeof detail.reason === 'string' ? detail.reason : null;
  const kind = 'kind' in detail ? detail.kind : 'missing_capability';
  if (typeof kind !== 'string' || !Object.hasOwn(BOT_PLAY_ADVICE, kind)) throw new Error(`Unknown bot_play_unavailable kind: ${String(kind)}`);
  return new BotPlayUnavailableError(reason, kind as BotPlayUnavailableKind);
}

async function playRequestError(response: Response, action: string, fallback: string): Promise<ApiRequestError> {
  const body = await readErrorBody(response);
  const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
  if (response.status === 503) {
    const unavailable = botPlayUnavailable(detail);
    if (unavailable) return unavailable;
  }
  return requestFailure(response, action, `${fallback}: ${response.statusText}`, body);
}

async function readErrorBody(response: Response): Promise<unknown> {
  try { return await response.json(); }
  catch { return null; }
}

/** Preserve the server's machine-readable reason independently of its display text. */
export async function requestFailure(response: Response, action: string, fallback = response.statusText, body?: unknown): Promise<ApiRequestError> {
  if (body === undefined) body = await readErrorBody(response);
  const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
  const code = detail !== null && typeof detail === 'object' && 'code' in detail && typeof detail.code === 'string' ? detail.code : null;
  const text = errorDetailText(body, detail === null ? fallback : JSON.stringify(detail));
  return new ApiRequestError(fallback, response.status, code, action, fallback.includes(text) ? undefined : text);
}

/**
 * The text of an error body's ``detail``: the string itself, or for a 503
 * ``engine_capability_unavailable`` its message and the engine's reason.
 */
/** End `text` with exactly one full stop unless it already ends a sentence. */
function sentence(text: string): string {
  return /[.!?]$/.test(text) ? text : `${text}.`;
}

export function errorDetailText(body: unknown, fallback: string): string {
  const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
  if (typeof detail === 'string') return detail;
  if (detail !== null && typeof detail === 'object' && 'message' in detail && typeof detail.message === 'string') {
    const reason = 'reason' in detail && typeof detail.reason === 'string' ? ` ${sentence(detail.reason)}` : '';
    return `${detail.message}${reason}`;
  }
  return fallback;
}

type EngineCapability = { kind: 'line_limit'; requested: number; maximum: number } | { kind: 'unsupported_variant' };

/** The active engine cannot serve a feature (503 ``engine_capability_unavailable``): retrying never helps. */
export class EngineUnavailableError extends ApiRequestError {
  readonly capability?: EngineCapability;

  constructor(message: string, capability?: EngineCapability) {
    super(message, 503, 'engine_capability_unavailable', 'analyse this position');
    this.capability = capability;
  }
}

function engineUnavailable(body: unknown, message: string): EngineUnavailableError | null {
  const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
  if (detail === null || typeof detail !== 'object' || !('code' in detail) || detail.code !== 'engine_capability_unavailable') return null;
  const kind = 'kind' in detail ? detail.kind : undefined;
  if (kind === 'unsupported_variant') return new EngineUnavailableError(message, { kind });
  if (kind === 'line_limit' && 'requested' in detail && typeof detail.requested === 'number'
    && 'maximum' in detail && typeof detail.maximum === 'number') {
    return new EngineUnavailableError(message, { kind, requested: detail.requested, maximum: detail.maximum });
  }
  return new EngineUnavailableError(message);
}

export class LessonAttemptLimitError extends ApiRequestError {
  readonly attemptsUsed: number;

  constructor(attemptsUsed: number) {
    super('No scored attempts remain for this lesson.', 409, 'lesson_attempt_limit_reached', 'record the lesson attempt');
    this.attemptsUsed = attemptsUsed;
  }
}

export class PuzzleConflictError extends ApiRequestError {
  readonly run: PuzzleRunRead;

  constructor(message: string, run: PuzzleRunRead, action = 'update the puzzle', code: string | null = null) {
    super(message, 409, code, action);
    this.run = run;
  }
}

interface PlayerRegistration {
  player: PlayerRead;
  issuedToken: boolean;
}

export function getStoredPlayerId(): string | null {
  return localStorage.getItem(PLAYER_ID_STORAGE_KEY) || null;
}

export function getActivePlayerId(): string {
  const playerId = getStoredPlayerId();
  if (!playerId) throw new Error('No active player identity is stored');
  return playerId;
}

export function getOrCreatePlayerId(): string {
  const existingPlayerId = getStoredPlayerId();
  if (existingPlayerId) return existingPlayerId;

  const playerId = crypto.randomUUID();
  localStorage.setItem(PLAYER_ID_STORAGE_KEY, playerId);
  return playerId;
}

async function registerPlayer(data: PlayerCreate, registrationKey?: string): Promise<PlayerRegistration> {
  const response = await apiFetch(`${apiBase()}/players`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(registrationKey && { Authorization: `Bearer ${registrationKey}` }) },
    body: JSON.stringify(data),
  });
  if (response.status === 409) {
    return { player: { id: data.id, preferences: {} }, issuedToken: false };
  }
  if (!response.ok) {
    throw await requestFailure(response, 'create your player profile', `Failed to create player: ${response.statusText}`);
  }
  const json = await response.json() as PlayerRead & { access_token?: unknown };
  if (typeof json.access_token !== 'string') {
    throw new Error('Player creation response did not include an access token');
  }
  rememberPlayerAuthorization(json.id, json.access_token);
  return {
    player: { id: json.id, preferences: json.preferences },
    issuedToken: true,
  };
}

type PendingPlayer = { id: string; key: string };
const PENDING_PLAYER = 'pending-player-registration';
let pendingFirstPlayer: Promise<string> | undefined;

async function registerFirstPlayer(): Promise<string> {
  let pending: PendingPlayer | undefined;
  // A transaction chooses one identity and recovery key for all tabs of this installation.
  await update<PendingPlayer | undefined>(PENDING_PLAYER, previous => {
    if (getStoredPlayerId() !== null) return previous;
    pending = previous ?? {
      id: crypto.randomUUID(),
      key: Array.from(crypto.getRandomValues(new Uint8Array(32)), byte => byte.toString(16).padStart(2, '0')).join(''),
    };
    return pending;
  });
  const stored = getStoredPlayerId();
  if (stored !== null) return stored;
  if (pending === undefined) throw new Error('No pending player registration');
  const { id, key } = pending;
  const registration = await registerPlayer({ id, display_name: null }, key);
  if (!registration.issuedToken) throw new Error('Could not register a player');
  const active = getStoredPlayerId();
  if (active === null) setActivePlayerId(id);
  await update<PendingPlayer | undefined>(PENDING_PLAYER, previous => previous?.id === id ? undefined : previous);
  return active ?? id;
}

export function ensureActivePlayer(): Promise<string> {
  const stored = getStoredPlayerId();
  if (stored !== null) return Promise.resolve(stored);
  pendingFirstPlayer ??= registerFirstPlayer().finally(() => { pendingFirstPlayer = undefined; });
  return pendingFirstPlayer;
}

export async function forgetUnavailablePlayer(playerId: string): Promise<boolean> {
  if (localStorage.getItem(`${PLAYER_TOKEN_STORAGE_PREFIX}${playerId}`) === null) return false;
  try {
    await ApiClient.getPlayerProfile(playerId);
    return false;
  } catch (error) {
    if (!(error instanceof ApiRequestError)) return false;
    const missing = error.status === 404 && error.technicalDetail === 'Profile not found';
    const refused = error.status === 403 && error.technicalDetail === 'Player bearer token does not match';
    if (!missing && !refused) return false;
    if (getStoredPlayerId() !== playerId) return false;
    localStorage.removeItem(PLAYER_ID_STORAGE_KEY);
    return true;
  }
}

export async function ensurePlayerAuthorization(playerId: string): Promise<string> {
  if (localStorage.getItem(`${PLAYER_TOKEN_STORAGE_PREFIX}${playerId}`) !== null) return playerId;
  const existing = pendingPlayerAuthorizations.get(playerId);
  if (existing !== undefined) return await existing;

  const request = (async (): Promise<string> => {
    const registration = await registerPlayer({ id: playerId, display_name: null });
    if (registration.issuedToken) return playerId;

    const freshPlayerId = crypto.randomUUID();
    const freshRegistration = await registerPlayer({ id: freshPlayerId, display_name: null });
    if (!freshRegistration.issuedToken) {
      throw new Error(`Could not authorize a new player identity for ${playerId}`);
    }
    setActivePlayerId(freshPlayerId);
    return freshPlayerId;
  })();
  pendingPlayerAuthorizations.set(playerId, request);
  try {
    return await request;
  } finally {
    pendingPlayerAuthorizations.delete(playerId);
  }
}

/**
 * Record the identity the player is actually playing under so the profile,
 * training, and coach screens read the same player as the play screen.
 */
export function setActivePlayerId(playerId: string): void {
  localStorage.setItem(PLAYER_ID_STORAGE_KEY, playerId);
}


export function rememberPlayerAuthorization(playerId: string, accessToken: string): void {
  localStorage.setItem(`${PLAYER_TOKEN_STORAGE_PREFIX}${playerId}`, accessToken);
}

export function getPlayerAuthorizationHeader(playerId: string): Record<string, string> {
  const token = localStorage.getItem(`${PLAYER_TOKEN_STORAGE_PREFIX}${playerId}`);
  if (!token) {
    throw new Error(`No access token is stored for player ${playerId}`);
  }

  return { Authorization: `Bearer ${token}` };
}

function getActivePlayerAuthorizationHeader(): Record<string, string> {
  try {
    return getPlayerAuthorizationHeader(getActivePlayerId());
  } catch {
    throw new ApiRequestError('Player authorization is required', 401, null, 'authorise your player profile');
  }
}

export class ApiClient {
  private static async puzzleRequest<T>(
    path: string, method: 'GET' | 'POST', action: string,
    data?: PuzzleRunCreate | PuzzleMoveCreate | PuzzleHintCreate | ExpectedPuzzleState | PuzzleExplanationCreate,
  ): Promise<T> {
    const response = await apiFetch(`${apiBase()}/puzzles${path}`, {
      method,
      headers: { ...getActivePlayerAuthorizationHeader(), ...(data ? { 'Content-Type': 'application/json' } : {}) },
      ...(data ? { body: JSON.stringify(data) } : {}),
    });
    const body: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
      if (response.status === 409 && detail !== null && typeof detail === 'object'
        && 'message' in detail && typeof detail.message === 'string' && 'run' in detail
        && detail.run !== null && typeof detail.run === 'object' && 'run_id' in detail.run) {
        throw new PuzzleConflictError(detail.message, detail.run as PuzzleRunRead, action, 'code' in detail && typeof detail.code === 'string' ? detail.code : null);
      }
      throw await requestFailure(response, action, typeof detail === 'string' ? detail : `Puzzle request failed: ${response.statusText}`, body);
    }
    return body as T;
  }

  static getActivePuzzleRun(): Promise<PuzzleStartRead> {
    return this.puzzleRequest('/active', 'GET', 'load the active puzzle');
  }

  static startPuzzleRun(body?: PuzzleRunCreate): Promise<PuzzleStartRead> {
    return this.puzzleRequest('/runs', 'POST', 'start the puzzle', body);
  }

  static getPuzzleModes(): Promise<PuzzleModesRead> {
    return this.puzzleRequest('/modes', 'GET', 'load practice modes');
  }

  static getPuzzleLibrary(): Promise<PuzzleLibraryRead> {
    return this.puzzleRequest('/library', 'GET', 'load your puzzle library');
  }

  static getPuzzleMistakes(offset = 0, limit = 20): Promise<PuzzleMistakesRead> {
    return this.puzzleRequest(`/mistakes?offset=${offset}&limit=${limit}`, 'GET', 'load your mistakes');
  }

  static startPuzzleMistake(lessonId: string): Promise<PuzzleMistakeStartRead> {
    return this.puzzleRequest(`/mistakes/${encodeURIComponent(lessonId)}/start`, 'POST', 'start practice on this mistake');
  }

  static getPuzzleRun(runId: string): Promise<PuzzleRunRead> {
    return this.puzzleRequest(`/runs/${encodeURIComponent(runId)}`, 'GET', 'load the puzzle');
  }

  static submitPuzzleMove(runId: string, body: PuzzleMoveCreate): Promise<PuzzleRunRead> {
    return this.puzzleRequest(`/runs/${encodeURIComponent(runId)}/moves`, 'POST', 'check your puzzle move', body);
  }

  static revealPuzzleHint(runId: string, body: PuzzleHintCreate): Promise<PuzzleRunRead> {
    return this.puzzleRequest(`/runs/${encodeURIComponent(runId)}/hints`, 'POST', 'get a puzzle hint', body);
  }

  static abandonPuzzleRun(runId: string, body: ExpectedPuzzleState): Promise<PuzzleRunRead> {
    return this.puzzleRequest(`/runs/${encodeURIComponent(runId)}/abandon`, 'POST', 'leave the puzzle', body);
  }

  static getPuzzleReview(runId: string): Promise<PuzzleReviewRead> {
    return this.puzzleRequest(`/runs/${encodeURIComponent(runId)}/review`, 'GET', 'load the puzzle solution');
  }

  static explainPuzzleMove(runId: string, body: PuzzleExplanationCreate): Promise<PuzzleMoveExplanationRead> {
    return this.puzzleRequest(`/runs/${encodeURIComponent(runId)}/explanations`, 'POST', 'explain the puzzle move', body);
  }

  static async resetProgress(confirmation: ProgressResetCreate['confirmation'], deleteAllGames = false): Promise<ProgressResetRead> {
    const playerId = getActivePlayerId();
    const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/progress/reset`, {
      method: 'POST',
      headers: { ...getPlayerAuthorizationHeader(playerId), 'Content-Type': 'application/json' },
      body: JSON.stringify({ confirmation, delete_all_games: deleteAllGames } satisfies ProgressResetCreate),
    });
    if (!response.ok) {
      const body = await readErrorBody(response);
      const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
      throw await requestFailure(response, 'reset your progress', typeof detail === 'string' ? detail : `Progress reset failed (${response.status}).`, body);
    }
    const result = await response.json() as ProgressResetRead;
    await this.discardDeletedPlayState(result.deleted_session_ids ?? []);
    return result;
  }

  static async getPositionInsight(data: PositionInsightRequest): Promise<InsightStep> {
    const response = await apiFetch(`${apiBase()}/insights/position`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getPlayerAuthorizationHeader(data.player_id) },
      body: JSON.stringify(data),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = errorDetailText(body, response.statusText);
      throw await requestFailure(response, 'get a hint', `Failed to get hint: ${detail}`, body);
    }
    return await response.json() as InsightStep;
  }

  static async variantPosition(playerId: string, data: VariantPositionRequest): Promise<VariantPositionRead> {
    const response = await apiFetch(`${apiBase()}/variants/position`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getPlayerAuthorizationHeader(playerId) },
      body: JSON.stringify(data),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      throw await requestFailure(response, 'read this position', errorDetailText(body, response.statusText), body);
    }
    return await response.json() as VariantPositionRead;
  }

  static async analyzePosition(data: PositionAnalysisRequest): Promise<PositionAnalysisRead> {
    const response = await apiFetch(`${apiBase()}/analysis/position`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getPlayerAuthorizationHeader(data.player_id) },
      body: JSON.stringify(data),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = errorDetailText(body, response.statusText);
      if (response.status === 503) {
        const unavailable = engineUnavailable(body, `Failed to analyse position: ${detail}`);
        if (unavailable) throw unavailable;
      }
      throw await requestFailure(response, 'analyse this position', `Failed to analyse position: ${detail}`, body);
    }
    return await response.json() as PositionAnalysisRead;
  }

  /** `player_id` authorises the request; the server reads the player from the token, not the body. */
  static async positionHealth(data: PositionHealthRequest & { player_id: string }, signal?: AbortSignal): Promise<PositionHealthRead> {
    const { player_id, ...body } = data;
    const response = await apiFetch(`${apiBase()}/analysis/position/health`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getPlayerAuthorizationHeader(player_id) },
      body: JSON.stringify(body),
      ...(signal ? { signal } : {}),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = body !== null && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string'
        ? body.detail : response.statusText;
      throw await requestFailure(response, 'read the health of this position', `Failed to read position health: ${detail}`, body);
    }
    return await response.json() as PositionHealthRead;
  }

  static async explainPosition(data: PositionExplanationRequest, signal?: AbortSignal): Promise<PositionExplanationRead> {
    const response = await apiFetch(`${apiBase()}/analysis/position/explanation`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getPlayerAuthorizationHeader(data.player_id) },
      body: JSON.stringify(data),
      ...(signal ? { signal } : {}),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = errorDetailText(body, response.statusText);
      throw await requestFailure(response, 'explain engine lines', `Failed to explain engine lines: ${detail}`, body);
    }
    return await response.json() as PositionExplanationRead;
  }

  static async createGame(data: GameCreate): Promise<GameRead> {
    const response = await apiFetch(`${apiBase()}/games`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getPlayerAuthorizationHeader(data.player_id),
      },
      body: JSON.stringify(data),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
      if (response.status === 409 && detail !== null && typeof detail === 'object' && 'code' in detail && detail.code === 'duplicate_game') {
        if (!('game_id' in detail) || typeof detail.game_id !== 'string') throw new Error('The server did not name the saved copy of a duplicate game');
        throw new DuplicateGameError(detail.game_id);
      }
      throw await requestFailure(response, 'import your game', `Failed to create game: ${errorDetailText(body, response.statusText)}`, body);
    }
    const json = await response.json();
    return json as unknown as GameRead;
  }

  static async importOnlineGames(data: OnlineGameImportRequest): Promise<OnlineGameImportResponse> {
    const sourceName = data.source === 'lichess' ? 'Lichess' : 'Chess.com';
    let response: Response;
    try {
      response = await apiFetch(`${apiBase()}/games/import-online`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', ...getActivePlayerAuthorizationHeader() },
        body: JSON.stringify(data),
      });
    } catch (error) {
      if (error instanceof NetworkError) throw new NetworkError(error.cause, error.desktop, `import games from ${sourceName}`);
      throw error;
    }
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = body !== null && typeof body === 'object' && 'detail' in body && typeof body.detail === 'string'
        ? body.detail : `Import failed (${response.status}). Please try again.`;
      throw await requestFailure(response, `import games from ${sourceName}`, detail, body);
    }
    return await response.json() as OnlineGameImportResponse;
  }

  static async getGame(gameId: string): Promise<GameRead> {
    const response = await apiFetch(`${apiBase()}/games/${gameId}`, {
      headers: getActivePlayerAuthorizationHeader(),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'load the game', `Failed to get game: ${response.statusText}`);
    }
    return await response.json() as GameRead;
  }

  static deleteGame(gameId: string): Promise<GameDeletionRead> {
    return this.deleteGameRequest(`/games/${encodeURIComponent(gameId)}`, 'DELETE');
  }

  static deleteGames(gameIds: string[]): Promise<GameDeletionRead> {
    return this.deleteGameRequest('/games/delete', 'POST', { game_ids: gameIds });
  }

  private static async deleteGameRequest(path: string, method: 'DELETE' | 'POST', data?: GameDeleteCreate): Promise<GameDeletionRead> {
    const response = await apiFetch(`${apiBase()}${path}`, {
      method,
      headers: { ...getActivePlayerAuthorizationHeader(), ...(data ? { 'Content-Type': 'application/json' } : {}) },
      ...(data ? { body: JSON.stringify(data) } : {}),
    });
    const body: unknown = await response.json().catch(() => null);
    if (!response.ok) {
      throw await requestFailure(response, 'delete games', `Failed to delete games: ${errorDetailText(body, response.statusText)}`, body);
    }
    const result = body as GameDeletionRead;
    await this.discardDeletedPlayState(result.deleted_session_ids ?? []);
    return result;
  }

  private static async discardDeletedPlayState(sessionIds: string[]): Promise<void> {
    if (sessionIds.length === 0) return;
    try {
      await discardDeletedSessionState(sessionIds);
    } catch (error) {
      // The server has already committed; a local storage failure cannot undo it.
      console.warn('Failed to clear deleted play session state.', error);
    }
  }

  static async getPlayerGames(playerId: string, cursor?: string): Promise<PlayerGamesPage> {
    const query = cursor ? `?cursor=${encodeURIComponent(cursor)}` : '';
    const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/games${query}`,
    { headers: getPlayerAuthorizationHeader(playerId) },);
    if (!response.ok) {
      throw await requestFailure(response, 'load your games', `Failed to get player games: ${response.statusText}`);
    }
    return await response.json() as PlayerGamesPage;
  }

  static async getPositions(gameId: string): Promise<PositionRead[]> {
    const response = await apiFetch(`${apiBase()}/games/${gameId}/positions`, {
      headers: getActivePlayerAuthorizationHeader(),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'load positions', `Failed to get positions: ${response.statusText}`);
    }
    const json = await response.json();
    return json as unknown as PositionRead[];
  }

  static async getGameAnalysisStatus(gameId: string, signal?: AbortSignal): Promise<GameAnalysisStatusRead> {
    const response = await apiFetch(`${apiBase()}/games/${gameId}/analysis-status`, {
      headers: getActivePlayerAuthorizationHeader(),
      signal,
    });
    if (!response.ok) {
      throw await requestFailure(response, 'load analysis status');
    }
    return await response.json() as GameAnalysisStatusRead;
  }

  static async getGameReview(gameId: string, signal?: AbortSignal): Promise<GameReviewRead> {
    const response = await apiFetch(`${apiBase()}/games/${encodeURIComponent(gameId)}/review`, {
      headers: getActivePlayerAuthorizationHeader(),
      signal,
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      throw await requestFailure(response, 'load the game review', `Failed to get game review: ${errorDetailText(body, response.statusText)}`, body);
    }
    return await response.json() as GameReviewRead;
  }

  static async explainReviewMove(gameId: string, ply: number): Promise<ReviewComparisonRead | null> {
    const response = await apiFetch(`${apiBase()}/games/${encodeURIComponent(gameId)}/review/${ply}/explanation`, {
      method: 'POST', headers: getActivePlayerAuthorizationHeader(),
    });
    if (!response.ok) throw await requestFailure(response, 'explain this move');
    return await response.json() as ReviewComparisonRead | null;
  }

  /** Sends the move's positions to the public endgame table service; only on the player's request. */
  static async lookUpExactMoveOnline(gameId: string, ply: number): Promise<ReviewExactRead> {
    const response = await apiFetch(`${apiBase()}/games/${encodeURIComponent(gameId)}/review/${ply}/exact-online`, {
      method: 'POST', headers: getActivePlayerAuthorizationHeader(),
    });
    if (!response.ok) throw await requestFailure(response, 'look up the exact result online');
    return await response.json() as ReviewExactRead;
  }

  static async backfillGameReview(gameId: string): Promise<GameReviewRead> {
    const response = await apiFetch(`${apiBase()}/games/${encodeURIComponent(gameId)}/review/backfill`, {
      method: 'POST',
      headers: getActivePlayerAuthorizationHeader(),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = errorDetailText(body, response.statusText);
      throw await requestFailure(response, 'complete the game review', `Failed to backfill game review: ${detail}`, body);
    }
    return await response.json() as GameReviewRead;
  }

  static async getLearningOpportunities(gameId: string): Promise<GameLearningSessionRead> {
    let playerId = getOrCreatePlayerId();
    playerId = await ensurePlayerAuthorization(playerId);
    const response = await apiFetch(`${apiBase()}/games/${gameId}/learning-opportunities?player_id=${encodeURIComponent(playerId)}`,
    { headers: getPlayerAuthorizationHeader(playerId) },);
    if (!response.ok) {
      throw await requestFailure(response, 'load learning opportunities', `Failed to fetch learning opportunities: ${response.statusText}`);
    }
    return await response.json() as GameLearningSessionRead;
  }

  static async createAnalysisJob(gameId: string): Promise<AnalysisJobRead> {
    const response = await apiFetch(`${apiBase()}/games/${gameId}/analysis-jobs`, {
      method: 'POST',
      headers: getActivePlayerAuthorizationHeader(),
    });
    if (!response.ok) {
      const error: unknown = await response.json().catch(() => null);
      throw await requestFailure(response, 'start analysis', `Failed to create analysis job: ${errorDetailText(error, response.statusText)}`, error);
    }
    const json = await response.json();
    return json as unknown as AnalysisJobRead;
  }

  static async getAnalysisJob(jobId: string, signal?: AbortSignal): Promise<AnalysisJobRead> {
    const response = await apiFetch(`${apiBase()}/analysis-jobs/${jobId}`, {
      headers: getActivePlayerAuthorizationHeader(),
      signal,
    });
    if (!response.ok) {
      throw await requestFailure(response, 'load analysis', `Failed to get analysis job: ${response.statusText}`);
    }
    const json = await response.json();
    return json as unknown as AnalysisJobRead;
  }

  static async watchAnalysisJob(
    jobId: string,
    onUpdate: (job: AnalysisJobRead) => void,
    signal: AbortSignal,
    includeProgress = false,
  ): Promise<AnalysisJobRead> {
    const query = includeProgress ? '?include_progress=true' : '';
    const response = await apiFetch(`${apiBase()}/analysis-jobs/${jobId}/events${query}`, {
      headers: getActivePlayerAuthorizationHeader(),
      signal,
    });
    if (!response.ok) {
      throw await requestFailure(response, 'watch analysis progress', `Failed to watch analysis job: ${response.statusText}`);
    }
    return readProgress<AnalysisJobRead>(response, signal, job => {
      if (!['pending', 'running', 'completed', 'failed'].includes(job.status)) throw new Error('Malformed analysis progress.');
      onUpdate(job);
    }, job => job.status === 'completed' || job.status === 'failed');
  }

  /** Follow an unfinished review without mistaking the end of a connection for the end of the job. */
  static async followGameAnalysis(
    gameId: string,
    initialJobId: string | null | undefined,
    update: (status: GameAnalysisStatusRead, progress?: AnalysisProgress | null) => void,
    connectionError: (error: unknown) => void,
    signal: AbortSignal,
  ): Promise<{ status: GameAnalysisStatusRead; review: GameReviewRead | null }> {
    let jobId = initialJobId;
    let poll = !jobId;
    let completed: GameAnalysisStatusRead | null = null;
    let delay = 250;
    const stateOf = (job: AnalysisJobRead) => ({ status: job.status, job_id: job.id });
    const publish = (status: GameAnalysisStatusRead, progress?: AnalysisProgress | null) => {
      signal.throwIfAborted();
      connectionError(null);
      if (analysisIsActive(status.status)) update(status, progress);
    };
    const pollStatus = async (): Promise<GameAnalysisStatusRead> => {
      if (jobId) {
        try {
          const job = await ApiClient.getAnalysisJob(jobId, signal);
          const status = stateOf(job);
          publish(status, job.progress);
          return status;
        } catch (error) {
          if (!(error instanceof ApiRequestError) || error.status !== 404) throw error;
        }
      }
      const status = await ApiClient.getGameAnalysisStatus(gameId, signal);
      publish(status);
      return status;
    };
    while (true) {
      signal.throwIfAborted();
      try {
        if (!completed) {
          const status = poll || !jobId ? await pollStatus()
            : stateOf(await ApiClient.watchAnalysisJob(jobId, job => publish(stateOf(job), job.progress), signal, true));
          signal.throwIfAborted();
          if (status.status === 'completed') completed = status;
          else if (!analysisIsActive(status.status)) return { status, review: null };
          else {
            jobId = status.job_id;
            poll = false;
            if (jobId) continue;
          }
        }
        if (completed) {
          const review = await ApiClient.getGameReview(gameId, signal);
          return { status: completed, review };
        }
      } catch (error) {
        signal.throwIfAborted();
        if (error instanceof ApiRequestError && ([401, 403].includes(error.status)
          || (error.status === 404 && (poll || completed)))) throw error;
        connectionError(error);
        poll = true;
      }
      await waitForAnalysisRetry(delay, signal);
      delay = Math.min(delay * 2, 4000);
    }
  }

  static async getBots(): Promise<BotRead[]> {
    const response = await apiFetch(`${apiBase()}/bots`);
    if (!response.ok) throw await requestFailure(response, 'load bots', `Failed to fetch bots: ${response.statusText}`);
    return await response.json() as BotRead[];
  }

  static async takebackPlaySession(sessionId: string): Promise<PlaySessionRead> {
    const response = await apiFetch(`${apiBase()}/play-sessions/${sessionId}/takeback`, {
      method: 'POST',
      headers: getPlayerAuthorizationHeader(getActivePlayerId()),
    });
    if (!response.ok) throw await requestFailure(response, 'take back the move', `Failed to take back: ${response.statusText}`);
    return await response.json() as PlaySessionRead;
  }

  static async createPlaySession(data: PlaySessionCreate): Promise<PlaySessionRead> {
    const response = await apiFetch(`${apiBase()}/play-sessions`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getPlayerAuthorizationHeader(data.player_id),
      },
      body: JSON.stringify(data),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
      const unavailable = response.status === 503 ? botPlayUnavailable(detail) : null;
      if (unavailable) throw unavailable;
      throw await requestFailure(response, 'start a game', typeof detail === 'string' ? detail : `Failed to create play session: ${response.statusText}`, body);
    }
    const json = await response.json();
    return json as unknown as PlaySessionRead;
  }

  static async getPlaySession(sessionId: string, afterClockVersion?: number): Promise<PlaySessionRead> {
    const query = afterClockVersion === undefined ? '' : `?after_clock_version=${afterClockVersion}`;
    const response = await apiFetch(`${apiBase()}/play-sessions/${sessionId}${query}`, {
      headers: getPlayerAuthorizationHeader(getActivePlayerId()),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'load the game', `Failed to get play session: ${response.statusText}`);
    }
    return await response.json() as PlaySessionRead;
  }
  static async gradePlayMoves(sessionId: string, request: PlayAssistanceRequest): Promise<PlayAssistanceRead> {
    const response = await apiFetch(`${apiBase()}/play-sessions/${sessionId}/assistance`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getPlayerAuthorizationHeader(request.player_id),
      },
      body: JSON.stringify(request),
    });
    if (!response.ok) {
      const error: unknown = await response.json().catch(() => null);
      const detail = error !== null && typeof error === 'object' && 'detail' in error && typeof error.detail === 'string'
        ? error.detail : response.statusText;
      throw await requestFailure(response, 'check moves', `Could not grade moves: ${detail}`, error);
    }
    return await response.json() as PlayAssistanceRead;
  }

  /** Count reading the health meters at ``fen`` as the first hint level. */
  static async recordHealthHint(sessionId: string, playerId: string, fen: string): Promise<HealthHintRead> {
    const response = await apiFetch(`${apiBase()}/play-sessions/${sessionId}/health-hint`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...getPlayerAuthorizationHeader(playerId) },
      body: JSON.stringify({ player_id: playerId, fen } satisfies HealthHintRequest),
    });
    if (!response.ok) throw await playRequestError(response, 'record the health reading as a hint', 'Could not record the health reading as a hint');
    return await response.json() as HealthHintRead;
  }

  static async resumePlaySessionOpponentMove(sessionId: string, expectedClockVersion: number): Promise<PlayMoveResponse> {
    const response = await apiFetch(`${apiBase()}/play-sessions/${sessionId}/opponent-move`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getPlayerAuthorizationHeader(getActivePlayerId()),
      },
      body: JSON.stringify({ expected_clock_version: expectedClockVersion } satisfies OpponentMoveCreate),
    });
    if (!response.ok) {
      throw await playRequestError(response, 'resume the opponent move', 'Failed to resume opponent move');
    }
    return await response.json() as PlayMoveResponse;
  }

  static async makePlaySessionMove(sessionId: string, move: PlayMoveCreate): Promise<PlayMoveResponse> {
    const response = await apiFetch(`${apiBase()}/play-sessions/${sessionId}/moves`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getPlayerAuthorizationHeader(getActivePlayerId()),
      },
      body: JSON.stringify(move),
    });
    if (!response.ok) {
      throw await playRequestError(response, 'save your move', 'Failed to make move');
    }
    const json = await response.json();
    return json as unknown as PlayMoveResponse;
  }


  static async resumePlaySession(sessionId: string, playerId: string): Promise<PlayMoveResponse> {
    const response = await apiFetch(`${apiBase()}/play-sessions/${sessionId}/resume`, {
      method: 'POST',
      headers: getPlayerAuthorizationHeader(playerId),
    });
    if (!response.ok) {
      throw await playRequestError(response, 'resume the bot turn', 'Failed to resume bot turn');
    }
    return await response.json() as PlayMoveResponse;
  }
  static async resignPlaySession(sessionId: string): Promise<PlaySessionRead> {
    const response = await apiFetch(`${apiBase()}/play-sessions/${sessionId}/resign`, {
      method: 'POST',
      headers: getPlayerAuthorizationHeader(getActivePlayerId()),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'resign from the game', `Failed to resign: ${response.statusText}`);
    }
    return await response.json() as PlaySessionRead;
  }

  static async createPlayer(data: PlayerCreate): Promise<PlayerRead> {
    return (await registerPlayer(data)).player;
  }

  static async getFamousGames(): Promise<FamousGameRead[]> {
    const response = await apiFetch(`${apiBase()}/content/famous-games`);
    if (!response.ok) {
      throw await requestFailure(response, 'load the famous games', `Failed to fetch famous games: ${response.statusText}`);
    }
    const json = await response.json();
    return json as unknown as FamousGameRead[];
  }

  static async getFamousGame(id: string): Promise<FamousGameRead> {
    const response = await apiFetch(`${apiBase()}/content/famous-games/${id}`);
    if (!response.ok) {
      throw await requestFailure(response, 'load the famous game', `Failed to fetch famous game: ${response.statusText}`);
    }
    const json = await response.json();
    return json as unknown as FamousGameRead;
  }

  static async recordFamousGameAttempt(id: string, attempt: AttemptCreate): Promise<AttemptRead> {
    const response = await apiFetch(`${apiBase()}/content/famous-games/${id}/attempts`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getPlayerAuthorizationHeader(attempt.player_id),
      },
      body: JSON.stringify(attempt),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'record your answer', `Failed to record attempt: ${response.statusText}`);
    }
    const json = await response.json();
    return json as unknown as AttemptRead;
  }

  static async getOpeningFamilies(): Promise<OpeningFamilyRead[]> {
    const response = await apiFetch(`${apiBase()}/content/opening-families`);
    if (!response.ok) {
      throw await requestFailure(response, 'load opening families', 'Could not load opening families.');
    }
    return await response.json() as OpeningFamilyRead[];
  }

  static async checkOpeningMission(familyId: string, missionId: string, moves: string[]): Promise<MissionCheckRead> {
    const response = await apiFetch(`${apiBase()}/content/opening-families/${encodeURIComponent(familyId)}/missions/${encodeURIComponent(missionId)}/check?moves=${encodeURIComponent(moves.join(','))}`);
    if (!response.ok) {
      throw await requestFailure(response, 'check the mission', 'Could not check the mission.');
    }
    return await response.json() as MissionCheckRead;
  }

  static async getTrainingSession(mode: TrainingMode = 'review'): Promise<TrainingSessionRead> {
    let playerId = getOrCreatePlayerId();
    playerId = await ensurePlayerAuthorization(playerId);
    const response = await apiFetch(`${apiBase()}/learning/session?player_id=${encodeURIComponent(playerId)}&mode=${mode}`, {
      headers: getPlayerAuthorizationHeader(playerId),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'load the training session', `Failed to fetch training session: ${response.statusText}`);
    }
    return await response.json() as TrainingSessionRead;
  }

  static async recordLessonAttempt(attempt: LessonAttemptCreate): Promise<LessonAttemptRead> {
    const response = await apiFetch(`${apiBase()}/learning/lesson-attempts`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...getPlayerAuthorizationHeader(getOrCreatePlayerId()),
      },
      body: JSON.stringify(attempt),
    });
    if (!response.ok) {
      const body = await readErrorBody(response);
      if (response.status === 409) {
        const detail = body !== null && typeof body === 'object' && 'detail' in body ? body.detail : null;
        if (typeof detail === 'object' && detail !== null && 'code' in detail
          && detail.code === 'lesson_attempt_limit_reached') {
          const used = 'attempts_used' in detail ? detail.attempts_used : undefined;
          if (typeof used !== 'number' || !Number.isInteger(used) || used < 0) {
            throw new Error('Invalid lesson attempt budget response');
          }
          throw new LessonAttemptLimitError(used);
        }
      }
      throw await requestFailure(response, 'record the lesson attempt', `Failed to record lesson attempt: ${response.statusText}`, body);
    }
    return await response.json() as LessonAttemptRead;
  }

  private static async getPlayerResource<T>(
    playerId: string,
    resource: string,
    action: string,
  ): Promise<T> {
    const response = await apiFetch(`${apiBase()}/players/${playerId}/${resource}`, {
      headers: getPlayerAuthorizationHeader(playerId),
    });
    if (!response.ok) {
      throw await requestFailure(response, action, `Failed to fetch player ${resource}: ${response.statusText}`);
    }
    return await response.json() as T;
  }

  static async getPlayerProfile(playerId: string): Promise<PlayerProfileRead> {
    return this.getPlayerResource<PlayerProfileRead>(playerId, 'profile', 'load your profile');
  }

  static async updatePlayerDisplayName(playerId: string, displayName: string | null): Promise<PlayerProfileRead> {
    const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/profile`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', ...getPlayerAuthorizationHeader(playerId) },
      body: JSON.stringify({ display_name: displayName } satisfies PlayerProfileUpdate),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'save your display name', `Failed to save display name: ${response.statusText}`);
    }
    return await response.json() as PlayerProfileRead;
  }

  static getPlayerOnboarding(playerId: string): Promise<PlayerOnboardingRead> {
    return this.getPlayerResource<PlayerOnboardingRead>(playerId, 'onboarding', 'load your introduction');
  }

  static getPlayerStrength(playerId: string): Promise<StrengthRead> {
    return this.getPlayerResource<StrengthRead>(playerId, 'strength', 'load your strength');
  }

  private static async habitRequest(
    playerId: string,
    path: string,
    method: 'GET' | 'POST',
    data?: GoalEdit | TargetStart | TargetRefresh,
  ): Promise<HabitSummaryRead> {
    const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/habit${path}`, {
      method,
      headers: { ...getPlayerAuthorizationHeader(playerId), ...(data ? { 'Content-Type': 'application/json' } : {}) },
      ...(data ? { body: JSON.stringify(data) } : {}),
    });
    if (!response.ok) {
      const body: unknown = await response.json().catch(() => null);
      const detail = errorDetailText(body, response.statusText);
      throw await requestFailure(response, 'update your habits', `Habit request failed: ${detail}`, body);
    }
    return await response.json() as HabitSummaryRead;
  }

  static getPlayerHabit(playerId: string): Promise<HabitSummaryRead> {
    return this.habitRequest(playerId, '', 'GET');
  }

  static updateHabitGoal(playerId: string, goal: number): Promise<HabitSummaryRead> {
    return this.habitRequest(playerId, '/goal', 'POST', { goal });
  }

  static startHabitTarget(playerId: string, code: string): Promise<HabitSummaryRead> {
    return this.habitRequest(playerId, '/targets', 'POST', { code });
  }

  static refreshHabitTarget(playerId: string, targetId: string): Promise<HabitSummaryRead> {
    return this.habitRequest(playerId, `/targets/${encodeURIComponent(targetId)}/refresh`, 'POST', {});
  }

  static async setPlayerBotChoice(playerId: string, botLevel: number): Promise<PlayerOnboardingRead> {
    const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/bot-choice`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json', ...getPlayerAuthorizationHeader(playerId) },
      body: JSON.stringify({ bot_level: botLevel } satisfies BotChoice),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'save your bot choice', `Could not save bot choice: ${response.statusText}`);
    }
    return await response.json() as PlayerOnboardingRead;
  }

  static async getPlayerProgress(playerId: string): Promise<PlayerProgressReport> {
    return this.getPlayerResource<PlayerProgressReport>(playerId, 'progress', 'load your progress');
  }

  static getPatternRecurrence(playerId: string): Promise<PlayerRecurrenceReport> {
    return this.getPlayerResource<PlayerRecurrenceReport>(playerId, 'progress/pattern-recurrence', 'load your pattern progress');
  }

  static getPlayerConcepts(playerId: string): Promise<ConceptResultsReport> {
    return this.getPlayerResource<ConceptResultsReport>(playerId, 'concepts', 'load what you know');
  }

  static async getCoachPacket(playerId: string, signal?: AbortSignal): Promise<Blob> {
    const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/progress/coach-packet`, {
      headers: getPlayerAuthorizationHeader(playerId),
      ...(signal ? { signal } : {}),
    });
    if (!response.ok) {
      throw await requestFailure(response, 'download the coach packet', `Coach packet download failed (${response.status}). Please try again.`);
    }
    return response.blob();
  }

  static async getPlayerInsights(playerId: string): Promise<ProfileInsightsRead> {
    return this.getPlayerResource<ProfileInsightsRead>(playerId, 'insights', 'load your accuracy');
  }

  static async getWeeklyReport(playerId: string): Promise<WeeklyReport> {
    const response = await apiFetch(`${apiBase()}/reports/weekly?player_id=${encodeURIComponent(playerId)}`,
    { headers: getPlayerAuthorizationHeader(playerId) },);
    if (!response.ok) {
      throw await requestFailure(response, 'load the weekly report', `Failed to fetch weekly report: ${response.statusText}`);
    }
    return await response.json() as WeeklyReport;
  }

  static async getPlayerPatterns(playerId: string): Promise<PatternsReport> {
    return this.getPlayerResource<PatternsReport>(playerId, 'patterns', 'load your patterns');
  }

  /** The coach's students, one summary each. */
  static async getCoachDashboard(coachId: string): Promise<CoachDashboard> {
    return this.coachRequest<CoachDashboard>(coachId, `/coaches/${encodeURIComponent(coachId)}/dashboard`, 'load your students');
  }

  /** One linked student's details, loaded only when the coach opens them. */
  static async getCoachStudent(coachId: string, studentId: string): Promise<CoachStudentDetail> {
    return this.coachRequest<CoachStudentDetail>(coachId,
      `/coaches/${encodeURIComponent(coachId)}/students/${encodeURIComponent(studentId)}`, 'load this student');
  }

  /** The coaches this player shares their progress with. */
  static async getSharedCoaches(playerId: string): Promise<SharedCoachesRead> {
    return this.coachRequest<SharedCoachesRead>(playerId, `/players/${encodeURIComponent(playerId)}/coaches`, 'load your coaches');
  }

  /** Share this player's progress with the coach whose code (player id) they entered. */
  static async shareWithCoach(playerId: string, coachCode: string): Promise<void> {
    await this.coachRequest<unknown>(playerId,
      `/coaches/${encodeURIComponent(coachCode)}/students/${encodeURIComponent(playerId)}`, 'share with this coach', 'POST');
  }

  static async stopSharingWithCoach(playerId: string, coachId: string): Promise<void> {
    await this.coachRequest<unknown>(playerId,
      `/coaches/${encodeURIComponent(coachId)}/students/${encodeURIComponent(playerId)}`, 'stop sharing', 'DELETE');
  }

  private static async coachRequest<T>(playerId: string, path: string, action: string, method: 'GET' | 'POST' | 'DELETE' = 'GET'): Promise<T> {
    const response = await apiFetch(`${apiBase()}${path}`, { method, headers: getPlayerAuthorizationHeader(playerId) });
    const body: unknown = response.status === 204 ? null : await response.json().catch(() => null);
    if (!response.ok) throw await requestFailure(response, action, `Could not ${action}: ${errorDetailText(body, response.statusText)}`, body);
    return body as T;
  }
}
