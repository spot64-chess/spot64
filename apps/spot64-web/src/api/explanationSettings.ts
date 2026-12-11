import { apiBase, apiFetch } from '../platform';
import { getPlayerAuthorizationHeader, getStoredPlayerId } from './client';

/** Narrator voices: tone of the plain words around the engine facts. */
export const NARRATOR_VOICES = ['coach', 'terse', 'playful'] as const;
export type NarratorVoice = typeof NARRATOR_VOICES[number];
export const DEFAULT_NARRATOR_VOICE: NarratorVoice = 'coach';

export interface ExplanationSettings {
  mode: 'disabled' | 'local' | 'operator';
  model: string | null;
  /** Saved with a local grant; null or absent otherwise. */
  voice?: NarratorVoice | null;
}

export interface LocalExplanationProbe {
  available: boolean;
  models: string[];
  /** The default narrator model, when available. */
  recommended_model?: string;
}

export type ExplanationFallback = 'rejected' | 'timeout' | 'provider_error' | 'invalid_evidence';

/** One model's saved lesson explanations: how many it tried and how many it worded. */
export interface ModelAcceptance {
  model: string;
  /** The model of this player's grant; listed first. */
  current: boolean;
  tried: number;
  passed: number;
  /** Null below `minimum_tried`; `low` and `high` bound a 95% interval. */
  rate: number | null;
  low: number | null;
  high: number | null;
  fallbacks: Partial<Record<ExplanationFallback, number>>;
}

export interface ExplanationAcceptance {
  minimum_tried: number;
  models: ModelAcceptance[];
}

/** Choose the saved model, else the recommended one, else the first listed. */
export function initialModel(probe: LocalExplanationProbe, saved: string | null | undefined): string {
  if (saved && probe.models.includes(saved)) return saved;
  if (probe.recommended_model && probe.models.includes(probe.recommended_model)) return probe.recommended_model;
  return probe.models[0] ?? '';
}

export function storedExplanationOwner(): string | null {
  try {
    const playerId = getStoredPlayerId();
    if (playerId) getPlayerAuthorizationHeader(playerId);
    return playerId;
  } catch {
    return null;
  }
}

async function request<T>(playerId: string, method: 'GET' | 'POST' | 'PUT', signal: AbortSignal, data?: { model: string | null; consent: boolean; voice?: NarratorVoice }, path = method === 'POST' ? '/probe' : ''): Promise<T> {
  if (storedExplanationOwner() !== playerId) throw new Error('Open Settings with your active player identity.');
  const response = await apiFetch(`${apiBase()}/players/${encodeURIComponent(playerId)}/explanation-settings${path}`, {
    method,
    signal,
    headers: { ...getPlayerAuthorizationHeader(playerId), ...(data ? { 'Content-Type': 'application/json' } : {}) },
    ...(data ? { body: JSON.stringify(data) } : {}),
  });
  if (!response.ok) throw new Error(`Settings request failed (${response.status}). Check that Spot64 is running and your player is signed in, then reopen Settings.`);
  return await response.json() as T;
}

export function readExplanationSettings(playerId: string, signal: AbortSignal): Promise<ExplanationSettings> {
  return request(playerId, 'GET', signal);
}

export function readExplanationAcceptance(playerId: string, signal: AbortSignal): Promise<ExplanationAcceptance> {
  return request(playerId, 'GET', signal, undefined, '/acceptance');
}

export function probeLocalExplanations(playerId: string, signal: AbortSignal): Promise<LocalExplanationProbe> {
  return request(playerId, 'POST', signal);
}

export function saveExplanationSettings(playerId: string, model: string | null, signal: AbortSignal, voice?: NarratorVoice): Promise<ExplanationSettings> {
  return request(playerId, 'PUT', signal, { model, consent: model !== null, ...(model !== null && voice ? { voice } : {}) });
}
