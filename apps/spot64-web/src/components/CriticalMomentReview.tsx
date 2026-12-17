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
}

export function CriticalMomentReview({ lesson, opportunityId, sessionId, onComplete,
  initialAttemptsUsed = 0, initialAttemptsRemaining = lesson.interaction.maximum_attempts - initialAttemptsUsed,
  onAttemptRecorded, evidence, visible = true }: Props) {
  const hints = useMemo(() => hintsByLevel(lesson.hints), [lesson.hints]);
  const attemptLimit = Math.min(lesson.interaction.maximum_attempts, initialAttemptsUsed + initialAttemptsRemaining);
  const [step, setStep] = useState<number>(initialAttemptsRemaining === 0 ? 6 : initialAttemptsUsed > 0 ? 4 : 1);
  const [intent, setIntent] = useState('');
  const [hintIndex, setHintIndex] = useState(Math.min(initialAttemptsUsed - 1, hints.length - 1));
  const [submittedMove, setSubmittedMove] = useState<string | null>(null);
  const [attemptCount, setAttemptCount] = useState(initialAttemptsUsed);
  const [feedback, setFeedback] = useState<ReactNode>(null);
  const [submitting, setSubmitting] = useState(false);
  const startedAt = useRef(performance.now());
  const heading = useRef<HTMLHeadingElement>(null);
  const firstStep = useRef(step);
  useEffect(() => {
    if (step !== firstStep.current) heading.current?.focus();
    firstStep.current = step;
  }, [step]);

  const recordAttempt = async (move: string) => {
    if (
      submitting
      || submittedMove !== null
      || attemptCount >= attemptLimit
      || step >= 6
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
        setFeedback(`Correct. Attempt recorded.${exactFeedback}`);
      } else {
        const nextHintExists = hintIndex < hints.length - 1;
        setHintIndex(value => Math.min(value + 1, hints.length - 1));
        setStep(value => attemptCount + 1 >= attemptLimit ? 6 : Math.max(value, 4));
        setFeedback(
          (nextHintExists
            ? 'Not accepted. Attempt recorded; the next hint is revealed.'
            : 'Not accepted. Attempt recorded.') + exactFeedback,
        );
      }
    } catch (caught) {
      setFeedback(errorNotice(caught, 'record your answer'));
    } finally {
      setSubmitting(false);
    }
  };

  const handleNextStep = () => {
    if (step === 1) {
      setStep(2);
    } else if (step === 2) {
      setStep(3);
    } else if (step === 3) {
      if (hints.length > 0) {
        setStep(4);
        setHintIndex(value => Math.max(value, 0));
      } else {
        setStep(6);
      }
    } else if (step >= 4 && step <= 5) {
      if (hintIndex < hints.length - 2) {
        setStep(5);
        setHintIndex(hintIndex + 1);
      } else {
        setStep(6);
        setHintIndex(hints.length - 1);
      }
    } else if (step === 6) {
      setStep(7);
    }
  };

  // LessonSpec 1.0 section 4.7-4.8: once the answer is shown, the lesson counts as failed.
  // The board then refuses moves, and only then does the explanation show.
  const answerShown = step >= 6;
  const finished = submittedMove !== null || attemptCount >= attemptLimit || answerShown;
  const playback = useLessonEvidence(visible && finished ? lesson.lesson_id : null);
  const example = playback.preview;
  const currentHint = hints[hintIndex];
  const requestHint = () => {
    setHintIndex(value => Math.min(value + 1, hints.length - 1));
    setStep(value => Math.max(value, 4));
  };

  return (
    <Panel className="critical-moment-review working-screen" data-testid="critical-moment-review">
      <h2 ref={heading} tabIndex={-1}>Critical Moment Review</h2>
      <BoardWithPanel panelLabel="Critical moment controls" board={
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
      <div className="objective">
        <strong>Objective:</strong> {lesson.objective.instruction}
        <LessonTrustLabel verification={lesson.verification} />
        <p role="status" aria-atomic="true">Review step {step} of 7</p>
      </div>
      {(initialAttemptsUsed > 0 || initialAttemptsRemaining < lesson.interaction.maximum_attempts) && (
        <p>{attemptCount} lifetime {attemptCount === 1 ? 'attempt' : 'attempts'} used; {Math.max(0, attemptLimit - attemptCount)} remaining.</p>
      )}
      {feedback && <p role="alert">{feedback}</p>}
      {submittedMove && <p data-testid="critical-attempt-recorded">Attempt recorded.</p>}

      <div className="step-content">
        {step >= 1 && <div data-testid="step-1-restore">Critical position restored.</div>}
        
        {step >= 2 && (
          <div data-testid="step-2-inspect">
            <p>Please inspect the position.</p>
            {step === 2 && (
              <textarea 
                aria-label="What were you thinking?"
                data-testid="intent-input"
                placeholder="What were you thinking?"
                value={intent}
                onChange={(e) => setIntent(e.target.value)}
              />
            )}
            {step > 2 && intent && (
              <div data-testid="intent-display">Your intent: {intent}</div>
            )}
          </div>
        )}

        {step >= 3 && (
          <div data-testid="step-3-request">
            <p>Can you identify the opponent's threats or candidate moves?</p>
          </div>
        )}

        <div className="hints-container" data-testid="hints-container">
          {hints.map((hint, idx) => (
            <div key={idx} role="status" aria-atomic="true">
              {step >= 4 && idx <= hintIndex ? <div className="hint" data-testid={`hint-${idx}`} data-level={hint.level}>Hint {hint.level}: {hint.text}</div> : null}
            </div>
          ))}
        </div>

        {finished && lesson.explanation && (
          <div className="explanation" data-testid="explanation">
            <h3>Explanation</h3>
            <LessonExplanationText lesson={lesson} evidence={evidence} board={playback.board}
              selected={example?.sentence} onPreview={playback.onPreview} />
            {finished && <p>Accepted moves: {lesson.interaction.accepted_moves.map(move => move.san).join(', ') || 'None available'}</p>}
          </div>
        )}

        {step === 7 && (
          <div data-testid="step-7-replay">
            <p>Please replay the corrected line in your head.</p>
          </div>
        )}
      </div>

      <div className="actions">
        <button type="button" className="btn btn--secondary" data-testid="request-next-hint" onClick={requestHint}
          disabled={submitting || finished || hintIndex >= hints.length - 1}>Next hint</button>
        {step < 3 && (
          <button className="btn btn--primary" onClick={handleNextStep} data-testid="next-step-btn">
            Continue
          </button>
        )}
        {step === 3 && (
          <button className="btn btn--primary" onClick={handleNextStep} data-testid="request-cue-btn">Request Cue</button>
        )}
        {step >= 4 && step <= 5 && (
          <button className="btn btn--primary" onClick={handleNextStep} data-testid="request-assist-btn">
            {hintIndex < hints.length - 2 ? 'Request Assistance' : 'Show Answer'}
          </button>
        )}
        {step === 6 && (
          <button className="btn btn--primary" onClick={handleNextStep} data-testid="replay-btn">Replay</button>
        )}
        {step === 7 && (
          <button className="btn btn--primary" onClick={onComplete} data-testid="complete-btn">Finish Review</button>
        )}
      </div>
      </BoardWithPanel>
    </Panel>
  );
}
