import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useEffect, useRef, useState } from 'react';
import { Chess } from 'chess.js';
import { ApiClient, ApiRequestError, EngineUnavailableError, ensurePlayerAuthorization, getOrCreatePlayerId } from '../api/client';
import type { PositionExplanationRead } from '../api/types';
import type { EngineLine } from './evaluation';

/** `waiting`: the engine is busy with another position, and this one is asked again shortly. */
export type Evaluation = { state: 'off' } | { state: 'loading'; waiting?: boolean } | { state: 'ready'; lines: EngineLine[] }
  | { state: 'error'; message: ReactNode; busy: boolean };

export type LineExplanation = { state: 'idle' } | { state: 'loading' } | { state: 'ready'; result: PositionExplanationRead }
  | { state: 'error'; message: ReactNode };

/** A burst of steps through a game asks for the last position only. */
const STEP_DELAY_MS = 150;
/**
 * The server searches one free-analysis position at a time and answers 503 to the next
 * until it finishes (about 1.5 s). A busy answer for the shown position is asked again
 * after each of these pauses before the player is told the engine stays busy.
 */
export const BUSY_RETRY_DELAYS_MS = [1000, 1500, 1500];

/**
 * The engine's lines for one position, and their explanation. Each result belongs to the
 * `revision` it was asked for, so an answer for a position that was left is never shown.
 */
export function useEngine(fen: string, revision: number, initiallyOn = true) {
  const [enabled, setEnabled] = useState(initiallyOn);
  const [attempt, setAttempt] = useState(0);
  const [result, setResult] = useState<{ revision: number; evaluation: Evaluation } | null>(null);
  const [explained, setExplained] = useState<{ revision: number; explanation: LineExplanation } | null>(null);
  const accepted = useRef<number | null>(null);
  const started = useRef(false);
  const current = useRef(revision);
  const explanationRequest = useRef<AbortController | null>(null);
  useEffect(() => {
    current.current = revision;
    // Leaving a position aborts its explanation; the server cancels its model
    // call when the player's next explanation starts.
    return () => {
      explanationRequest.current?.abort();
      explanationRequest.current = null;
    };
  }, [revision]);

  useEffect(() => {
    // Loading a FEN already obtained its evaluation; do not search twice.
    const known = accepted.current === revision;
    accepted.current = null;
    if (known || !enabled) return;
    let active = true;
    // An accepted evaluation is already waiting for its position to render: an older answer must not replace it.
    const finish = (evaluation: Evaluation) => {
      if (active && accepted.current === null) setResult({ revision, evaluation });
    };
    let pause = 0;
    const timer = window.setTimeout(() => {
      started.current = true;
      void (async () => {
        for (let tries = 0; ; tries += 1) {
          try {
            const playerId = await ensurePlayerAuthorization(getOrCreatePlayerId());
            if (!active) return;
            const read = await ApiClient.analyzePosition({ player_id: playerId, fen });
            if (!active) return;
            if (new Chess(read.fen).fen() !== new Chess(fen).fen()) throw new Error('Engine returned a different position. Retry analysis.');
            finish({ state: 'ready', lines: read.lines });
          } catch (caught) {
            const busy = caught instanceof ApiRequestError && caught.status === 503 && !(caught instanceof EngineUnavailableError);
            if (busy && active && tries < BUSY_RETRY_DELAYS_MS.length) {
              finish({ state: 'loading', waiting: true });
              // An executor, not Promise.withResolvers: Safari before 17.4 lacks it, and Spot64 supports Safari 14.
              await new Promise<void>(resolve => { pause = window.setTimeout(resolve, BUSY_RETRY_DELAYS_MS[tries]); });
              if (active) continue;
              return;
            }
            finish({
              state: 'error',
              message: errorNotice(caught, 'analyse this position'),
              busy,
            });
          }
          return;
        }
      })();
    }, started.current ? STEP_DELAY_MS : 0);
    return () => { active = false; window.clearTimeout(timer); window.clearTimeout(pause); };
  }, [fen, revision, enabled, attempt]);

  const explain = async () => {
    explanationRequest.current?.abort();
    const controller = new AbortController();
    explanationRequest.current = controller;
    const show = (explanation: LineExplanation) => {
      if (!controller.signal.aborted && current.current === revision) setExplained({ revision, explanation });
    };
    show({ state: 'loading' });
    try {
      const playerId = await ensurePlayerAuthorization(getOrCreatePlayerId());
      if (controller.signal.aborted) return;
      const read = await ApiClient.explainPosition({ player_id: playerId, fen }, controller.signal);
      if (controller.signal.aborted) return;
      if (new Chess(read.fen).fen() !== new Chess(fen).fen()) throw new Error('Engine returned a different position. Retry the explanation.');
      // Show exactly the lines the explanation describes.
      setResult({ revision, evaluation: { state: 'ready', lines: read.lines } });
      show({ state: 'ready', result: read });
    } catch (caught) {
      show({ state: 'error', message: errorNotice(caught, 'explain the engine lines') });
    } finally {
      if (explanationRequest.current === controller) explanationRequest.current = null;
    }
  };

  const evaluation: Evaluation = !enabled ? { state: 'off' }
    : result?.revision === revision ? result.evaluation : { state: 'loading' };
  const explanation: LineExplanation = enabled && explained?.revision === revision ? explained.explanation : { state: 'idle' };
  return {
    evaluation,
    explanation,
    explain,
    toggle: () => {
      explanationRequest.current?.abort();
      setExplained(null);
      setEnabled(on => !on);
    },
    retry: () => {
      setResult(null);
      setExplained(null);
      setAttempt(value => value + 1);
    },
    /** Use an evaluation that the screen obtained itself for a revision it is about to show. */
    accept: (next: number, value: Evaluation) => {
      accepted.current = next;
      setResult({ revision: next, evaluation: value });
    },
  };
}

export type Engine = ReturnType<typeof useEngine>;
