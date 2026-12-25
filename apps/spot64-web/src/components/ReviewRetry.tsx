import { useEffect, useMemo, useRef, useState, type ComponentProps } from 'react';
import { Chess } from 'chess.js';
import type { GameReviewRead, Visualization } from '../api/types';
import { numberedMove } from '../labels';
import { betterMoveTask } from '../labels';
import type { CoachBoard } from './CoachBoard';
import { LessonExplanationText } from './LessonExplanationText';
import { LessonTrustLabel } from './LessonTrustLabel';
import { resolveMove } from './moveEntry';
import { revealedHintMarks } from './playbackFrames';
import { Button, Dialog } from './Primitives';
import { useLessonEvidence } from './useLessonEvidence';
import { useLessonRetry, type LessonRetry } from './useLessonRetry';

type Moment = GameReviewRead['key_moments'][number];
type LessonExplanationProps = ComponentProps<typeof LessonExplanationText>;
interface RetryOnReview extends LessonRetry {
  board: Partial<ComponentProps<typeof CoachBoard>>;
  playback: Pick<LessonExplanationProps, 'board' | 'onPreview'> & {
    preview: { sentence: LessonExplanationProps['selected'] } | null;
    clear: () => void;
  };
  moment: Moment;
}

export function useReviewRetry(moment: Moment | undefined, sessionId: string | null, onAttemptRecorded: (id: string, count: number) => void): RetryOnReview | null {
  const retry = useLessonRetry(moment && sessionId !== null ? {
    lesson: moment.lesson, opportunityId: moment.lesson_id, sessionId,
    initialAttemptsUsed: moment.attempts_used, initialAttemptsRemaining: moment.attempts_remaining,
    explained: true,
    onAttemptRecorded: count => onAttemptRecorded(moment.lesson_id, count),
  } : null);
  const playback = useLessonEvidence(retry?.finished ? moment?.lesson_id ?? null : null);
  const lesson = moment?.lesson;
  const answer = retry?.finished ? lesson?.interaction.accepted_moves[0] : undefined;
  const answerMarks = useMemo((): Visualization[] | undefined => {
    if (!lesson || !answer) return undefined;
    const move = resolveMove(new Chess(lesson.source.fen), answer.lan ?? answer.san);
    return move.kind === 'move' ? [{
      command: 'draw_arrow', origin: move.move.from, target: move.move.to, description: `Better move: ${answer.san}`,
    }] : lesson.explanation?.visualizations;
  }, [lesson, answer]);
  if (!moment || !retry || !lesson) return null;
  const { preview } = playback;
  const board: Partial<ComponentProps<typeof CoachBoard>> = {
    fen: preview?.fen ?? lesson.source.fen, frameRef: playback.board,
    pgn: undefined, selectedPly: undefined, positionLabel: undefined, preview: preview !== null,
    lastMove: preview?.lastMove, resetAfterAttempt: true,
    visualizations: preview ? preview.marks : retry.finished ? answerMarks : revealedHintMarks(lesson.source.fen, retry.hints.slice(0, retry.hintIndex + 1)),
    disabled: retry.submitting || retry.finished, onMove: retry.record,
  };
  return { ...retry, board, playback, moment };
}

export function ReviewRetry({ retry, move, onClose }: { retry: RetryOnReview; move: string; onClose: () => void }) {
  const { moment, finished, hintIndex, hints, submitting, feedback, playback } = retry;
  const { lesson } = moment;
  const heading = useRef<HTMLHeadingElement>(null);
  const outcome = useRef<HTMLParagraphElement>(null);
  const answer = useRef<HTMLDivElement>(null);
  const [dialog, setDialog] = useState<'note' | 'explanation' | null>(null);
  useEffect(() => {
    (finished ? outcome.current ?? answer.current : heading.current)?.focus({ preventScroll: true });
  }, [finished]);
  return <div role="region" aria-label={`Retry ${move}`} data-testid="critical-moment-review" className="review-retry">
    <div className="review-retry__head">
      <h4 tabIndex={-1} ref={heading}>{betterMoveTask(move, lesson.objective.instruction)}</h4>
      <Button onClick={onClose}>{finished ? 'Finish retry' : 'Close retry'}</Button>
    </div>
    <LessonTrustLabel verification={lesson.verification} />
    {!finished && retry.lastTry && <p>Last try.</p>}
    {feedback && <p ref={outcome} tabIndex={finished ? -1 : undefined} role={typeof feedback === 'string' ? 'status' : 'alert'}>{feedback}</p>}
    {!finished && <>
      {hints[hintIndex] && <p role="status" data-testid={`hint-${hintIndex}`}>{hints[hintIndex].text}</p>}
      <div className="review-retry__actions">
        <Button data-testid="request-next-hint" onClick={retry.hint} disabled={submitting || hintIndex >= hints.length - 1}>Hint</Button>
        <Button onClick={retry.showAnswer} disabled={submitting}>Show answer</Button>
        <Button onClick={() => setDialog('note')}>Note what you planned</Button>
      </div>
    </>}
    {finished && <div ref={answer} tabIndex={-1} data-testid="explanation" className="review-retry__answer">
      <p>Better move: <strong>{lesson.interaction.accepted_moves.map(accepted => numberedMove(lesson.source.fen, accepted.san)).join(', ')}</strong></p>
      {lesson.explanation?.text && <Button aria-expanded={dialog === 'explanation'} onClick={() => {
        if (dialog === 'explanation') playback.clear();
        setDialog(dialog === 'explanation' ? null : 'explanation');
      }}>Lesson lines</Button>}
      {dialog === 'explanation' && <LessonExplanationText lesson={lesson} evidence={moment} board={playback.board}
        selected={playback.preview?.sentence} onPreview={playback.onPreview} />}
    </div>}
    {dialog === 'note' && <Dialog open title="Note what you planned" onClose={() => setDialog(null)}>
      <textarea aria-label="What did you plan to play?" value={retry.note ?? ''} onChange={event => retry.writeNote(event.target.value)} />
    </Dialog>}
  </div>;
}
