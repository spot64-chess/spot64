import { hintMarks, lessonMarks } from './playbackFrames';
import { betterMoveTask, numberedMove } from '../labels';
import { useEffect, useRef, type ReactNode } from 'react';
import { CoachBoard } from './CoachBoard';
import { LessonExplanationText } from './LessonExplanationText';
import { LessonTrustLabel } from './LessonTrustLabel';
import { useLessonRetry } from './useLessonRetry';
import type { LessonExplanationRead, LessonSpec } from '../api/types';
import { useLessonEvidence } from './useLessonEvidence';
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
  inGame?: {
    orientation: 'white' | 'black';
    promptUnderBoard: boolean;
    renderTable: (board: ReactNode, question: ReactNode) => ReactNode;
  };
}

export function CriticalMomentReview({ lesson, opportunityId, sessionId, onComplete,
  initialAttemptsUsed = 0, initialAttemptsRemaining = lesson.interaction.maximum_attempts - initialAttemptsUsed,
  onAttemptRecorded, evidence, visible = true, playedMove, inGame }: Props) {
  const retry = useLessonRetry({ lesson, opportunityId, sessionId, initialAttemptsUsed, initialAttemptsRemaining, onAttemptRecorded });
  const { finished, hints, hintIndex, feedback, submitting } = retry;
  const outcome = useRef<HTMLParagraphElement>(null);
  const answer = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (visible && finished) (outcome.current ?? answer.current)?.focus();
  }, [finished, visible]);

  const playback = useLessonEvidence(visible && finished ? lesson.lesson_id : null);
  const example = playback.preview;
  const currentHint = hints[hintIndex];

  const prompt = playedMove ? betterMoveTask(playedMove, lesson.objective.instruction) : lesson.objective.instruction;
  const title = <h2>{prompt}</h2>;
  const board = <CoachBoard
    key={lesson.lesson_id}
    fen={example?.fen ?? lesson.source.fen}
    frameRef={playback.board}
    preview={example !== null}
    lastMove={example?.lastMove}
    orientation={inGame?.orientation ?? (lesson.source.fen.split(' ')[1] === 'b' ? 'black' : 'white')}
    resetAfterAttempt
    showMoves={!inGame}
    statusLabel={inGame?.promptUnderBoard && !finished ? prompt : undefined}
    testId="lesson-board"
    visualizations={example ? example.marks : finished ? lessonMarks(lesson) : !currentHint ? undefined
      : currentHint.visualizations?.length ? currentHint.visualizations : hintMarks(lesson.source.fen, currentHint.text)}
    disabled={submitting || finished}
    onMove={retry.record}
  />;
  const controls = <>
      <LessonTrustLabel verification={lesson.verification} />
      {!finished && retry.lastTry && <p>Last try.</p>}
      {feedback && <p ref={outcome} tabIndex={finished ? -1 : undefined} role={typeof feedback === 'string' ? 'status' : 'alert'}>{feedback}</p>}
      <div className="step-content">
        <details>
          <summary>Note what you planned</summary>
          <textarea aria-label="What did you plan to play?" />
        </details>
        <div className="hints-container" data-testid="hints-container">
          {hints.map((hint, idx) => (
            <div key={idx} role="status" aria-atomic="true">
              {idx <= hintIndex ? <div className="hint" data-testid={`hint-${idx}`} data-level={hint.level}>{hint.text}</div> : null}
            </div>
          ))}
        </div>

        {finished && <div ref={answer} tabIndex={-1} className="explanation" data-testid="explanation">
          <p>Better moves: {lesson.interaction.accepted_moves.map(move => numberedMove(lesson.source.fen, move.san)).join(', ')}</p>
          <LessonExplanationText lesson={lesson} evidence={evidence} board={playback.board}
            selected={example?.sentence} onPreview={playback.onPreview} />
        </div>}
      </div>

      <div className="actions">
        {!finished && <>
          <Button type="button" data-testid="request-next-hint" onClick={retry.hint}
            disabled={submitting || hintIndex >= hints.length - 1}>Hint</Button>
          <Button type="button" onClick={retry.showAnswer}
            disabled={submitting}>Show answer</Button>
        </>}
        {finished && <Button type="button" variant="primary" onClick={onComplete}>Finish retry</Button>}
      </div>
  </>;

  return inGame ? inGame.renderTable(board, <>{title}{controls}</>) : (
    <Panel className="critical-moment-review working-screen" data-testid="critical-moment-review">
      {title}
      <BoardWithPanel panelLabel="Retry controls" board={board}>{controls}</BoardWithPanel>
    </Panel>
  );
}
