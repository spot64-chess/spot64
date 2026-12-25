import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { ApiClient } from '../api/client';
import type { Hint, LessonSpec } from '../api/types';
import { endgameAttemptFeedback } from '../utils/endgameAttemptFeedback';
import { hintsByLevel } from '../utils/lessonHints';
import { errorNotice } from './ErrorNotice';

interface Options {
  lesson: LessonSpec;
  opportunityId: string;
  sessionId: string;
  initialAttemptsUsed?: number;
  initialAttemptsRemaining?: number;
  /** The player has seen the better move, so every try counts as helped. */
  explained?: boolean;
  onAttemptRecorded?: (attemptsUsed: number) => void;
}

interface Attempt {
  count: number;
  hintIndex: number;
  answerShown: boolean;
  solved: boolean;
  feedback?: ReactNode;
  note?: string;
}

export interface LessonRetry extends Attempt {
  hints: Hint[];
  finished: boolean;
  submitting: boolean;
  lastTry: boolean;
  hint: () => void;
  showAnswer: () => void;
  writeNote: (note: string) => void;
  record: (move: string) => Promise<void>;
}

const NO_HINTS: LessonSpec['hints'] = [];

/** The lesson's try and hint budget does not depend on where the board is drawn. */
export function useLessonRetry(options: Options): LessonRetry;
export function useLessonRetry(options: Options | null): LessonRetry | null;
export function useLessonRetry(options: Options | null): LessonRetry | null {
  const [attempts, setAttempts] = useState<Record<string, Attempt>>({});
  const [submitting, setSubmitting] = useState<string | null>(null);
  const pending = useRef<string | null>(null);
  const started = useRef(new Map<string, number>());
  const key = options ? `${options.sessionId}:${options.opportunityId}` : null;
  const sourceHints = options?.lesson.hints ?? NO_HINTS;
  const hints = useMemo(() => hintsByLevel(sourceHints), [sourceHints]);
  useEffect(() => {
    if (key !== null && !started.current.has(key)) started.current.set(key, performance.now());
  }, [key]);
  if (!options || key === null) return null;

  const { lesson, opportunityId, sessionId, initialAttemptsUsed = 0, onAttemptRecorded } = options;
  const remaining = options.initialAttemptsRemaining ?? lesson.interaction.maximum_attempts - initialAttemptsUsed;
  const limit = Math.min(lesson.interaction.maximum_attempts, initialAttemptsUsed + remaining);
  const initial: Attempt = {
    count: initialAttemptsUsed, hintIndex: Math.min(initialAttemptsUsed - 1, hints.length - 1),
    answerShown: remaining === 0, solved: false,
  };
  const attempt = attempts[key] ?? initial;
  const update = (next: (current: Attempt) => Partial<Attempt>) => {
    setAttempts(all => {
      const current = all[key] ?? initial;
      return { ...all, [key]: { ...current, ...next(current) } };
    });
  };
  const finished = attempt.solved || attempt.count >= limit || attempt.answerShown;
  const record = async (move: string) => {
    if (pending.current !== null || finished) return;
    pending.current = key;
    setSubmitting(key);
    try {
      const result = await ApiClient.recordLessonAttempt({
        session_id: sessionId, lesson_id: opportunityId, source_kind: 'persisted_opportunity', submitted_move: move,
        elapsed_ms: Math.round(performance.now() - (started.current.get(key) ?? performance.now())),
        hints_used: Math.max(attempt.hintIndex + 1, options.explained ? 1 : 0),
      });
      const exact = endgameAttemptFeedback(result);
      const count = attempt.count + 1;
      update(current => ({ count, solved: result.success === true,
        hintIndex: result.success ? current.hintIndex : Math.min(current.hintIndex + 1, hints.length - 1),
        feedback: `${result.success ? 'Correct.' : 'That is not a better move.'}${exact}`,
      }));
      onAttemptRecorded?.(count);
    } catch (caught) {
      update(() => ({ feedback: errorNotice(caught, 'record your answer') }));
    } finally {
      pending.current = null;
      setSubmitting(null);
    }
  };
  return {
    ...attempt, hints, finished, submitting: submitting !== null, lastTry: limit - attempt.count === 1,
    hint: () => update(current => ({ hintIndex: Math.min(current.hintIndex + 1, hints.length - 1) })),
    showAnswer: () => update(() => ({ answerShown: true })),
    writeNote: (note: string) => update(() => ({ note })),
    record,
  };
}
