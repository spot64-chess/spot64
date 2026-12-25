import { invoke, isTauri } from '@tauri-apps/api/core';
import { listen, type UnlistenFn } from '@tauri-apps/api/event';
import { rememberPlayerAuthorization, setActivePlayerId } from './api/client';
import { fetchResponse } from './api/networkError';
import type { PlayerCreate, PlayerCreateResponse, PlaySessionCreate, PlaySessionRead } from './api/types';

interface DesktopConnection {
  port: number;
  token: string;
  smoke: boolean;
  smoke_board?: boolean;
  smoke_engine?: boolean;
}

let connection: Promise<DesktopConnection> | undefined;
let smokeToken: string | undefined;
let smokeFinished: Promise<void> | undefined;
let releaseSmokeRequests: (() => void) | undefined;

export function isDesktop(): boolean {
  return isTauri();
}

export function apiBase(): string {
  return '/v1';
}

function desktopConnection(): Promise<DesktopConnection> {
  return connection ??= invoke<DesktopConnection>('desktop_connection');
}

/** Resolve the desktop origin at send time, never from a caller's URL. */
export async function apiFetch(path: string, options?: RequestInit): Promise<Response> {
  if (!isDesktop()) return fetchResponse(path, options, false);
  const beforeSmokeMount = smokeToken === undefined;
  const active = await desktopConnection();
  if (active.smoke) {
    if (beforeSmokeMount) {
      // Older WKWebViews do not have Promise.withResolvers.
      smokeFinished ??= new Promise(resolve => { releaseSmokeRequests = resolve; });
      await smokeFinished;
      throw new DOMException('The smoke screen replaced this request', 'AbortError');
    }
    const authorization = new Headers(options?.headers).get('Authorization');
    if (authorization !== null && authorization !== `Bearer ${smokeToken}`) {
      throw new DOMException('The smoke screen uses a separate player', 'AbortError');
    }
  }
  return desktopFetch(path, options, active);
}

function desktopFetch(path: string, options: RequestInit | undefined, { port, token }: DesktopConnection): Promise<Response> {
  const invalidUrl = 'Desktop API requests must use the connected loopback server';
  if (!/^\/v1(?:[/?]|$)/.test(path)) throw new Error(invalidUrl);
  if (options?.signal?.aborted) throw options.signal.reason ?? new DOMException('The request was cancelled', 'AbortError');
  const origin = `http://127.0.0.1:${port}`;
  const url = new URL(path, origin);
  if (url.origin !== origin || (url.pathname !== '/v1' && !url.pathname.startsWith('/v1/'))) throw new Error(invalidUrl);
  const headers = new Headers(options?.headers);
  headers.set('X-Spot64-Shell-Token', token);
  // Never forward a shell credential through a redirect.
  return fetchResponse(url.href, { ...options, headers, redirect: 'error' }, true);
}

async function checkDesktopBoard(): Promise<void> {
  const deadline = performance.now() + 10_000;
  let bounds: DOMRect | undefined;
  do {
    await new Promise(resolve => setTimeout(resolve, 100));
    bounds = document.querySelector('[data-testid="free-analysis-board"] cg-board')?.getBoundingClientRect();
    if (window.location.pathname === '/analysis' && bounds && bounds.width >= 8 && Math.abs(bounds.width - bounds.height) <= 1) return;
  } while (performance.now() < deadline);
  throw new Error(`Expected a square chessboard in the desktop window, got ${bounds?.width ?? 0} × ${bounds?.height ?? 0}`);
}

/** Signal readiness, remounting the screen only to use the isolated smoke player. */
export async function initializeDesktop(connected: (smoke: boolean) => void = () => {}): Promise<void> {
  if (!isDesktop()) return;
  const startup = await desktopConnection();
  if (!startup.smoke) {
    connected(false);
    return;
  }

  // This is a real page-origin HTTP round trip, not a Rust HTTP proxy or readiness probe.
  const path = '/v1/players';
  // Custom-scheme WebViews may report location.origin as "null".
  const origin = `${window.location.protocol}//${window.location.host}`;
  try {
    const response = await desktopFetch(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id: crypto.randomUUID(), display_name: 'Desktop smoke' } satisfies PlayerCreate),
      signal: AbortSignal.timeout(15_000),
    }, startup);
    if (!response.ok) throw new Error(`Desktop smoke request failed: HTTP ${response.status}`);
    const player = await response.json() as PlayerCreateResponse;
    if (!player.id || !player.access_token) throw new Error('Desktop smoke did not receive a player identity');
    if (startup.smoke_engine) {
      // Engines are lazy: play a real move before proving that killing the shell
      // tears down its live engine children, rather than checking an empty tree.
      const session = await desktopFetch(`${apiBase()}/play-sessions`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${player.access_token}`,
        },
        body: JSON.stringify({
          player_id: player.id, player_color: 'black',
          opponent_config: { provider: 'stockfish', bot_level: '1' },
        } satisfies PlaySessionCreate),
        signal: AbortSignal.timeout(60_000),
      }, startup);
      if (!session.ok) throw new Error(`Desktop engine smoke failed: HTTP ${session.status}`);
      const move = (await session.json() as PlaySessionRead).opponent_move;
      if (typeof move !== 'string' || !/^[a-h][1-8][a-h][1-8][qrbn]?$/.test(move)) {
        throw new Error('Desktop engine smoke did not receive a legal-shaped bot move');
      }
    }
    rememberPlayerAuthorization(player.id, player.access_token);
    setActivePlayerId(player.id);
    if (startup.smoke_board) window.history.replaceState({}, '', '/analysis');
    smokeToken = player.access_token;
    connected(true);
    releaseSmokeRequests?.();
    if (startup.smoke_board) await checkDesktopBoard();
    await invoke('smoke_complete', { origin, path, status: response.status });
  } catch (error) {
    const reason = String(error).replaceAll(startup.token, '[redacted]');
    await invoke('smoke_failed', { origin, reason });
    throw error;
  } finally {
    // A late continuation from the old screen must still see a settled barrier.
    smokeFinished ??= Promise.resolve();
    releaseSmokeRequests?.();
  }
}

/** Poll the shell's child-process state, without another HTTP health-check convention. */
export async function refreshDesktopConnection(): Promise<void> {
  if (isDesktop()) await (connection = invoke<DesktopConnection>('desktop_connection'));
}

export async function restartDesktopServer(): Promise<void> {
  if (isDesktop()) await (connection = invoke<DesktopConnection>('restart_server'));
}

export async function showServerLog(): Promise<void> {
  await invoke('show_server_log');
}

/** Native paths never enter browser installs; cancellation is not an error. */
export async function choosePuzzleFile(): Promise<string | null> {
  if (!isDesktop()) return null;
  try {
    return await invoke<string | null>('choose_puzzle_file');
  } catch (error) {
    throw typeof error === 'string' ? new Error(error) : error;
  }
}

export async function saveCoachPacket(packet: ArrayBuffer): Promise<void> {
  try {
    await invoke('save_coach_packet', packet);
  } catch (error) {
    throw typeof error === 'string' ? new Error(error) : error;
  }
}

export interface UpdateStatus {
  revision: number;
  state: 'idle' | 'checking' | 'upToDate' | 'available' | 'downloading' | 'ready' | 'installing' | 'failed' | 'unavailable';
  installedVersion: string;
  availableVersion: string | null;
  percent: number | null;
  lastChecked: number | null;
  checkAutomatically: boolean;
  preview: boolean;
  reason: string | null;
  downloadUrl: string;
  releaseNotesUrl: string;
}

export const browserUpdateStatus: UpdateStatus = {
  revision: 0, state: 'unavailable', installedVersion: 'Browser version', availableVersion: null,
  percent: null, lastChecked: null, checkAutomatically: false, preview: false,
  reason: 'In-app updates are available in the Spot64 desktop app.',
  downloadUrl: 'https://github.com/spot64-chess/spot64/releases/latest',
  releaseNotesUrl: 'https://github.com/spot64-chess/spot64/releases/latest',
};

export function subscribeDesktopMenu(onRoute: (route: string) => void): Promise<UnlistenFn> {
  return listen<string>('spot64-menu-route', event => onRoute(event.payload));
}

export async function updateStatus(): Promise<UpdateStatus> {
  return isDesktop() ? invoke<UpdateStatus>('update_status') : browserUpdateStatus;
}

/** Listen before reading the snapshot so updates during bootstrap cannot be lost. */
export async function subscribeUpdateStatus(onStatus: (status: UpdateStatus) => void, signal: AbortSignal): Promise<() => void> {
  let disposed = false;
  let unlisten: UnlistenFn | undefined;
  let revision = -1;
  function cleanup() {
    if (disposed) return;
    disposed = true;
    signal.removeEventListener('abort', cleanup);
    const stop = unlisten;
    unlisten = undefined;
    stop?.();
  }
  function receive(status: UpdateStatus) {
    if (disposed || status.revision <= revision) return;
    revision = status.revision;
    onStatus(status);
  }
  if (signal.aborted) {
    cleanup();
    return cleanup;
  }
  signal.addEventListener('abort', cleanup, { once: true });
  try {
    if (!isDesktop()) {
      receive(browserUpdateStatus);
      return cleanup;
    }
    const stop = await listen<UpdateStatus>('spot64-update-status', (event) => receive(event.payload));
    if (disposed) {
      stop();
      return cleanup;
    }
    unlisten = stop;
    receive(await updateStatus());
    return cleanup;
  } catch (error) {
    cleanup();
    throw error;
  }
}

export async function checkUpdates(): Promise<UpdateStatus> {
  return isDesktop() ? invoke<UpdateStatus>('check_updates') : browserUpdateStatus;
}

export async function downloadUpdate(): Promise<UpdateStatus> {
  return isDesktop() ? invoke<UpdateStatus>('download_update') : browserUpdateStatus;
}

export async function cancelUpdateDownload(): Promise<UpdateStatus> {
  return isDesktop() ? invoke<UpdateStatus>('cancel_update_download') : browserUpdateStatus;
}

export async function retryUpdate(): Promise<UpdateStatus> {
  return isDesktop() ? invoke<UpdateStatus>('retry_update') : browserUpdateStatus;
}

export async function restartToUpdate(): Promise<UpdateStatus> {
  return isDesktop() ? invoke<UpdateStatus>('restart_to_update') : browserUpdateStatus;
}

export async function setCheckAutomatically(enabled: boolean): Promise<UpdateStatus> {
  return isDesktop() ? invoke<UpdateStatus>('set_check_automatically', { enabled }) : browserUpdateStatus;
}

export async function setPreviewUpdates(enabled: boolean): Promise<UpdateStatus> {
  return isDesktop() ? invoke<UpdateStatus>('set_preview_updates', { enabled }) : browserUpdateStatus;
}

/** Desktop links are opened by the shell; browser anchors retain their normal navigation. */
export async function openReleaseUrl(url: string): Promise<void> {
  if (isDesktop()) await invoke('open_release_url', { url });
}

const FEEDBACK_ISSUE_URL = 'https://github.com/spot64-chess/spot64/issues/new';
/** Same bound as the desktop shell: longer request lines are rejected by browsers and GitHub. */
export const FEEDBACK_URL_LIMIT = 8000;

/** Percent-encode everything except RFC 3986 unreserved characters, exactly as the desktop shell does. */
function encodeStrict(value: string): string {
  return encodeURIComponent(value).replace(/[!'()*]/g, character => `%${character.charCodeAt(0).toString(16).toUpperCase()}`);
}

/** Browser anchors open this prefilled form; the desktop shell builds the same URL itself. */
export function feedbackIssueUrl(title: string, body: string): string {
  return `${FEEDBACK_ISSUE_URL}?title=${encodeStrict(title)}&body=${encodeStrict(body)}`;
}

/** Desktop only: the shell validates the text and opens GitHub's form in the system browser. */
export async function openFeedbackIssue(title: string, body: string): Promise<void> {
  try {
    await invoke('open_feedback_issue', { title, body });
  } catch (error) {
    throw typeof error === 'string' ? new Error(error) : error;
  }
}
