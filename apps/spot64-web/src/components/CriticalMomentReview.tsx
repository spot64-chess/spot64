import { betterMoveTask, numberedMove } from '../labels';
import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiClient } from '../api/client';
import { CoachBoard } from './CoachBoard';
import { LessonExplanationText } from './LessonExplanationText';
import { LessonTrustLabel } from './LessonTrustLabel';
import { hintsByLevel } from '../utils/lessonHints';
import { endgameAttemptFeedback } from '../utils/endgameAttemptFeedback';
import type { LessonExplanationRead, LessonSpec } from '../api/types';
import { useLessonEvidence } from './useLessonEvidence';
import { Panel } from './Primitives';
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
}

export function CriticalMomentReview({ lesson, opportunityId, sessionId, onComplete,
  initialAttemptsUsed = 0, initialAttemptsRemaining = lesson.interaction.maximum_attempts - initialAttemptsUsed,
  onAttemptRecorded, evidence, visible = true, playedMove }: Props) {
  const hints = useMemo(() => hintsByLevel(lesson.hints), [lesson.hints]);
  const attemptLimit = Math.min(lesson.interaction.maximum_attempts, initialAttemptsUsed + initialAttemptsRemaining);
  const [answerShown, setAnswerShown] = useState(initialAttemptsRemaining === 0);
  const [hintIndex, setHintIndex] = useState(Math.min(initialAttemptsUsed - 1, hints.length - 1));
  const [submittedMove, setSubmittedMove] = useState<string | null>(null);
  const [attemptCount, setAttemptCount] = useState(initialAttemptsUsed);
  const [feedback, setFeedback] = useState<ReactNode>(null);
  const [submitting, setSubmitting] = useState(false);
  const startedAt = useRef(performance.now());
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (visible && answerShown) heading.current?.focus();
  }, [answerShown, visible]);

  const recordAttempt = async (move: string) => {
    if (
      submitting
      || submittedMove !== null
      || attemptCount >= attemptLimit
      || answerShown
    ) return;
    setSubmitting(true);
    try {
      const result = await ApiClient.recordLessonAttempt({
        session_id: sessionId,
        lesson_id: opportunityId,
        source_kind: 'persisted_opportunity',
        submitted_move: move,
        elapsed_ms: Math.round(performance.now() - startedAt.current),
        hints_used: Math.max(hintIndex + 1, 0),
      });
      const exactFeedback = endgameAttemptFeedback(result);
      setAttemptCount(attemptCount + 1);
      onAttemptRecorded?.(attemptCount + 1);
      if (result.success) {
        setSubmittedMove(move);
        setFeedback(`Correct.${exactFeedback}`);
      } else {
        setHintIndex(value => Math.min(value + 1, hints.length - 1));
        setFeedback(`That is not a better move.${exactFeedback}`);
      }
    } catch (caught) {
      setFeedback(errorNotice(caught, 'record your answer'));
    } finally {
      setSubmitting(false);
    }
  };

  const finished = submittedMove !== null || attemptCount >= attemptLimit || answerShown;
  const playback = useLessonEvidence(visible && finished ? lesson.lesson_id : null);
  const example = playback.preview;
  const currentHint = hints[hintIndex];
  const requestHint = () => {
    setHintIndex(value => Math.min(value + 1, hints.length - 1));
  };

  return (
    <Panel className="critical-moment-review working-screen" data-testid="critical-moment-review">
      <h2 ref={heading} tabIndex={-1}>{playedMove ? betterMoveTask(playedMove, lesson.objective.instruction) : lesson.objective.instruction}</h2>
      <BoardWithPanel panelLabel="Retry controls" board={
        <CoachBoard
          key={lesson.lesson_id}
          fen={example?.fen ?? lesson.source.fen}
          frameRef={playback.board}
          preview={example !== null}
          lastMove={example?.lastMove}
          orientation={lesson.source.fen.split(' ')[1] === 'b' ? 'black' : 'white'}
          resetAfterAttempt
          testId="lesson-board"
          visualizations={example ? example.marks : finished ? lesson.explanation?.visualizations : currentHint?.visualizations}
          disabled={submitting || finished}
          onMove={recordAttempt}
        />
      }>
      <LessonTrustLabel verification={lesson.verification} />
      {!finished && attemptLimit - attemptCount === 1 && <p>Last try.</p>}
      {feedback && <p role={typeof feedback === 'string' ? 'status' : 'alert'}>{feedback}</p>}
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

        {finished && <div className="explanation" data-testid="explanation">
          <p>Better moves: {lesson.interaction.accepted_moves.map(move => numberedMove(lesson.source.fen, move.san)).join(', ')}</p>
          <LessonExplanationText lesson={lesson} evidence={evidence} board={playback.board}
            selected={example?.sentence} onPreview={playback.onPreview} />
        </div>}
      </div>

      <div className="actions">
        {!finished && <>
          <button type="button" className="btn btn--secondary" data-testid="request-next-hint" onClick={requestHint}
            disabled={submitting || hintIndex >= hints.length - 1}>Hint</button>
          <button type="button" className="btn btn--secondary" onClick={() => setAnswerShown(true)}
            disabled={submitting}>Show answer</button>
        </>}
        {finished && <button type="button" className="btn btn--primary" onClick={onComplete}>Finish retry</button>}
      </div>
      </BoardWithPanel>
    </Panel>
  );
}
