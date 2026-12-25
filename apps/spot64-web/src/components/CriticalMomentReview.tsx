import { revealedHintMarks } from './playbackFrames';
import { useEffect, useRef, type ReactNode } from 'react';
import { CoachBoard } from './CoachBoard';
import { Mistake, useMistake } from './Mistake';
import { LessonTrustLabel } from './LessonTrustLabel';
import { useLessonRetry } from './useLessonRetry';
import type { LessonExplanationRead, LessonSpec } from '../api/types';
import { Button, Panel } from './Primitives';
import { BoardWithPanel } from './Layout';
import './CriticalMomentReview.css';

interface Props {
  lesson: LessonSpec;
  opportunityId: string;
  sessionId: string;
  onComplete?: () => void;
  initialAttemptsUsed?: number;
  initialAttemptsRemaining?: number;
  onAttemptRecorded?: (attemptsUsed: number) => void;
  evidence?: LessonExplanationRead;
  visible?: boolean;
  playedMove?: string;
  provisional?: boolean;
  inGame?: {
    orientation: 'white' | 'black';
    promptUnderBoard: boolean;
    renderTable: (board: ReactNode, question: ReactNode) => ReactNode;
  };
}

export function CriticalMomentReview({ lesson, opportunityId, sessionId, onComplete,
  initialAttemptsUsed = 0, initialAttemptsRemaining = lesson.interaction.maximum_attempts - initialAttemptsUsed,
  onAttemptRecorded, evidence, visible = true, playedMove, provisional, inGame }: Props) {
  const retry = useLessonRetry({ lesson, opportunityId, sessionId, initialAttemptsUsed, initialAttemptsRemaining, onAttemptRecorded });
  const { finished, hints, hintIndex, feedback, submitting } = retry;
  const outcome = useRef<HTMLParagraphElement>(null);
  const answer = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (visible && finished) (outcome.current ?? answer.current)?.focus();
  }, [finished, visible]);

  const mistake = useMistake(visible && finished ? lesson : undefined, playedMove, visible && finished ? evidence : undefined);
  if (!visible) return null;
  const currentHint = hints[hintIndex];

  const prompt = lesson.objective.instruction;
  const title = <h2>{prompt}</h2>;
  const board = <CoachBoard
    key={lesson.lesson_id}
    fen={lesson.source.fen}
    orientation={inGame?.orientation ?? (lesson.source.fen.split(' ')[1] === 'b' ? 'black' : 'white')}
    resetAfterAttempt
    showMoves={!inGame}
    statusLabel={inGame?.promptUnderBoard && !finished ? prompt : undefined}
    testId="lesson-board"
    visualizations={!currentHint ? undefined : revealedHintMarks(lesson.source.fen, hints.slice(0, hintIndex + 1))}
    disabled={submitting || finished}
    onMove={retry.record}
    {...mistake.board}
  />;
  const controls = <>
      {finished && <Mistake lesson={lesson} view={mistake} provisional={provisional} answerRef={answer} testId="explanation" />}
      {!finished && <LessonTrustLabel verification={lesson.verification} />}
      {!finished && retry.lastTry && <p>Last try.</p>}
      {feedback && <p ref={outcome} tabIndex={finished ? -1 : undefined} role={typeof feedback === 'string' ? 'status' : 'alert'}>{feedback}</p>}
      {!finished && <div className="hints-container" data-testid="hints-container">
        {hints.map((hint, idx) => (
          <div key={idx} role="status" aria-atomic="true">
            {idx <= hintIndex ? <div className="hint" data-testid={`hint-${idx}`} data-level={hint.level}>{hint.text}</div> : null}
          </div>
        ))}
      </div>}

      <div className="actions">
        {!finished && <>
          <Button type="button" data-testid="request-next-hint" onClick={retry.hint}
            disabled={submitting || hintIndex >= hints.length - 1}>Hint</Button>
          <Button type="button" onClick={retry.showAnswer}
            disabled={submitting}>Show answer</Button>
        </>}
        {finished && <Button type="button" variant="primary" onClick={onComplete}>Finish retry</Button>}
      </div>
      <details>
        <summary>Note what you planned</summary>
        <textarea aria-label="What did you plan to play?" />
      </details>
  </>;

  return inGame ? inGame.renderTable(board, <>{title}{controls}</>) : (
    <Panel className="critical-moment-review working-screen" data-testid="critical-moment-review">
      {title}
      <BoardWithPanel panelLabel="Retry controls" board={board}>{controls}</BoardWithPanel>
    </Panel>
  );
}
