import { useEffect, useRef, useState, type ComponentProps, type ReactNode } from 'react';
import type { GameReviewRead } from '../api/types';
import { betterMoveTask } from '../labels';
import type { CoachBoard } from './CoachBoard';
import { LessonTrustLabel } from './LessonTrustLabel';
import { revealedHintMarks } from './playbackFrames';
import { Button, Dialog } from './Primitives';
import { useLessonRetry, type LessonRetry } from './useLessonRetry';

type Moment = GameReviewRead['key_moments'][number];
interface RetryOnReview extends LessonRetry {
  board: Partial<ComponentProps<typeof CoachBoard>>;
  moment: Moment;
}

export function useReviewRetry(moment: Moment | undefined, sessionId: string | null, onAttemptRecorded: (id: string, count: number) => void): RetryOnReview | null {
  const retry = useLessonRetry(moment && sessionId !== null ? {
    lesson: moment.lesson, opportunityId: moment.lesson_id, sessionId,
    initialAttemptsUsed: moment.attempts_used, initialAttemptsRemaining: moment.attempts_remaining,
    explained: true,
    onAttemptRecorded: count => onAttemptRecorded(moment.lesson_id, count),
  } : null);
  if (!moment || !retry) return null;
  const board: Partial<ComponentProps<typeof CoachBoard>> = {
    fen: moment.lesson.source.fen, pgn: undefined, selectedPly: undefined,
    positionLabel: undefined, preview: false, resetAfterAttempt: true,
    visualizations: revealedHintMarks(moment.lesson.source.fen, retry.hints.slice(0, retry.hintIndex + 1)),
    disabled: retry.submitting || retry.finished, onMove: retry.record,
  };
  return { ...retry, board, moment };
}

export function ReviewRetry({ retry, move, answer, onClose }: { retry: RetryOnReview; move: string; answer: ReactNode; onClose: () => void }) {
  const { moment, finished, hintIndex, hints, submitting, feedback } = retry;
  const { lesson } = moment;
  const heading = useRef<HTMLHeadingElement>(null);
  const outcome = useRef<HTMLParagraphElement>(null);
  const [noteOpen, setNoteOpen] = useState(false);
  useEffect(() => {
    (finished ? outcome.current ?? heading.current : heading.current)?.focus({ preventScroll: true });
  }, [finished]);
  return <div role="region" aria-label={`Retry ${move}`} data-testid="critical-moment-review" className="review-retry">
    <div className="review-retry__head">
      <h4 tabIndex={-1} ref={heading}>{betterMoveTask(move, lesson.objective.instruction)}</h4>
      {!finished && <Button onClick={retry.showAnswer} disabled={submitting}>Show answer</Button>}
    </div>
    {finished ? answer : <div className="review-retry__actions">
      <Button data-testid="request-next-hint" onClick={retry.hint} disabled={submitting || hintIndex >= hints.length - 1}>Hint</Button>
      <Button onClick={() => setNoteOpen(true)}>Note what you planned</Button>
      <Button onClick={onClose}>Close retry</Button>
    </div>}
    {!finished && <LessonTrustLabel verification={lesson.verification} />}
    {!finished && retry.lastTry && <p>Last try.</p>}
    {feedback && <p ref={outcome} tabIndex={finished ? -1 : undefined} role={typeof feedback === 'string' ? 'status' : 'alert'}>{feedback}</p>}
    {!finished && hints[hintIndex] && <p role="status" data-testid={`hint-${hintIndex}`}>{hints[hintIndex].text}</p>}
    {finished && <Button onClick={onClose}>Finish retry</Button>}
    {noteOpen && <Dialog open title="Note what you planned" onClose={() => setNoteOpen(false)}>
      <textarea aria-label="What did you plan to play?" value={retry.note ?? ''} onChange={event => retry.writeNote(event.target.value)} />
    </Dialog>}
  </div>;
}
