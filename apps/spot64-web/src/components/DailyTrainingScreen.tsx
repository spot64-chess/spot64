import React, { useEffect, useRef, useState } from 'react';
import { Chess } from 'chess.js';

import { ApiClient, LessonAttemptLimitError } from '../api/client';
import type { LessonContext, LessonSpec, SafeOrBlunderChoice, TrainingMode, Visualization } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { Button, EmptyState, Panel } from './Primitives';
import './Study.css';
import './WorkingScreens.css';

type Outcome = 'solved' | 'missed' | 'skipped';
/** A wrong move kept on the board until the player asks to try again. */
interface HeldMove { move: string; san: string; after: string }
/** The accepted move and the engine's reply, played on the board. */
interface Solved { fen: string; lastMove: string; san: string; replySan: string | null }

/** The move in the player's game, in move-number notation: "14. b5" or "14... b5". */
function gameMove(context: LessonContext): string {
  const number = Math.ceil(context.ply / 2);
  return `${number}${context.ply % 2 ? '.' : '...'} ${context.played_san}`;
}

function instruction(lesson: LessonSpec, context: LessonContext | undefined): string {
  if (!context) return lesson.objective.instruction;
  return lesson.diagnosis?.primary === 'threat_processing.allowed_mate'
    ? `Find a better move than ${context.played_san}: one that does not allow checkmate.`
    : `Find a better move than ${context.played_san}.`;
}

function summary(outcomes: Outcome[]): string {
  const count = (outcome: Outcome) => outcomes.filter(value => value === outcome).length;
  const parts = [`solved ${count('solved')}`, `missed ${count('missed')}`];
  if (count('skipped')) parts.push(`skipped ${count('skipped')}`);
  return `You ${parts.slice(0, -1).join(', ')} and ${parts.at(-1)} of ${outcomes.length} ${outcomes.length === 1 ? 'lesson' : 'lessons'}.`;
}

export const DailyTrainingScreen: React.FC = () => {
  const [mode, setMode] = useState<TrainingMode>('review');
  const [round, setRound] = useState(0);
  const [moveChoices, setMoveChoices] = useState<Record<string, SafeOrBlunderChoice[]>>({});
  const [contexts, setContexts] = useState<Record<string, LessonContext>>({});
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessionLessons, setSessionLessons] = useState<LessonSpec[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [hintIndex, setHintIndex] = useState(-1);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [attemptsUsed, setAttemptsUsed] = useState<Record<string, number>>({});
  const [held, setHeld] = useState<HeldMove | null>(null);
  const [solved, setSolved] = useState<Solved | null>(null);
  const [showIdea, setShowIdea] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const [outcomes, setOutcomes] = useState<Record<string, Outcome>>({});
  const activeAttempt = useRef<{ sessionId: string; lessonId: string } | null>(null);
  const startedAt = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const feedbackPanel = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (currentIndex > 0) heading.current?.focus();
  }, [currentIndex]);
  // On the phone the panel is under the board: bring a move's feedback into view.
  useEffect(() => {
    if (feedback !== null) feedbackPanel.current?.scrollIntoView?.({ block: 'nearest' });
  }, [feedback]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const session = await ApiClient.getTrainingSession(mode);
        if (cancelled) return;
        if (mode === 'safe_or_blunder' && session.lessons.some(
          lesson => session.move_choices[lesson.lesson_id]?.length !== 2,
        )) throw new Error('The server did not supply two drill choices');
        if (session.lessons.some(
          lesson => typeof session.attempts_used[lesson.lesson_id] !== 'number',
        )) throw new Error('The server did not supply lesson attempt counts');
        setSessionId(session.session_id);
        setSessionLessons(session.lessons);
        setMoveChoices(session.move_choices);
        setContexts(session.contexts);
        setAttemptsUsed(session.attempts_used);
        startedAt.current = performance.now();
      } catch (caught) {
        if (cancelled) return;
        console.error('Failed to load training session:', caught);
        setError('Could not load your training. Check that Spot64 is running, then reload the page.');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
      activeAttempt.current = null;
    };
  }, [mode, round]);

  const resetLesson = () => {
    setHintIndex(-1);
    setFeedback(null);
    setHeld(null);
    setSolved(null);
    setShowIdea(false);
    setChosen(null);
  };
  const loadSession = (next: TrainingMode) => {
    if (submitting || activeAttempt.current !== null) return;
    activeAttempt.current = null;
    setMode(next);
    setRound(value => value + 1);
    setLoading(true);
    setError(null);
    setSessionId(null);
    setSessionLessons([]);
    setMoveChoices({});
    setContexts({});
    setCurrentIndex(0);
    setAttemptsUsed({});
    setOutcomes({});
    setSubmitting(false);
    resetLesson();
  };
  const renderScreen = (content: React.ReactNode) => <div className="daily-training-screen working-screen">
    <h1 ref={heading} tabIndex={-1}>Train</h1>
    <div role="group" aria-label="Training mode" className="mode-rail">
      <Button aria-pressed={mode === 'review'} disabled={submitting || mode === 'review'}
        onClick={() => loadSession('review')}>Find a move</Button>
      <Button aria-pressed={mode === 'safe_or_blunder'} disabled={submitting || mode === 'safe_or_blunder'}
        onClick={() => loadSession('safe_or_blunder')}>Safe or blunder</Button>
    </div>
    {content}
  </div>;

  if (loading) return renderScreen(<div role="status" data-testid="loading-indicator">Loading your training…</div>);
  if (error) return renderScreen(<div role="alert" data-testid="error-message">{error}</div>);
  if (sessionLessons.length === 0) return renderScreen(<div data-testid="no-eligible-lessons">
    <EmptyState title={mode === 'safe_or_blunder' ? 'No safe-or-blunder drills yet' : 'No lessons yet'}
      action={<a className="study-link" href="/games">Open your games</a>}>
      <p>Spot64 makes lessons from the mistakes in your reviewed games. Play or import a game; once its review is ready, its lessons appear here.</p>
    </EmptyState>
  </div>);
  if (currentIndex >= sessionLessons.length) return renderScreen(<div data-testid="session-complete"><Panel>
    <p className="eyebrow">Session finished</p>
    <h2>{Object.values(outcomes).includes('solved') ? 'Well done' : 'These lessons will come back'}</h2>
    <p>{summary(Object.values(outcomes))}</p>
    {Object.values(outcomes).includes('skipped') ? <p className="meta">Skipped lessons come back in a later session.</p> : null}
    <div className="study-actions">
      <Button variant="primary" onClick={() => loadSession(mode)}>Start another session</Button>
      <a className="study-link" href="/puzzles">Puzzles</a>
      <a className="study-link" href="/games">Review a game</a>
    </div>
  </Panel></div>);

  const lesson = sessionLessons[currentIndex];
  const context = contexts[lesson.lesson_id];
  const drill = mode === 'safe_or_blunder';
  const hint = hintIndex >= 0 ? lesson.hints[hintIndex] : undefined;
  const attemptCount = attemptsUsed[lesson.lesson_id];
  const finished = solved !== null || attemptCount >= lesson.interaction.maximum_attempts;
  const last = currentIndex === sessionLessons.length - 1;

  const submitMove = async (move: string) => {
    if (sessionId === null || submitting || activeAttempt.current !== null || finished || held) return;
    const attempt = { sessionId, lessonId: lesson.lesson_id };
    activeAttempt.current = attempt;
    setSubmitting(true);
    if (drill) setChosen(move);
    const game = new Chess(lesson.source.fen);
    const played = game.move(move);
    try {
      const sourceKind = lesson.verification.engine === 'transfer_catalog'
        ? 'transfer_measurement'
        : 'persisted_opportunity';
      const result = await ApiClient.recordLessonAttempt({
        session_id: sessionId,
        lesson_id: lesson.lesson_id,
        source_kind: sourceKind,
        submitted_move: move,
        elapsed_ms: Math.round(performance.now() - startedAt.current),
        hints_used: Math.max(hintIndex + 1, 0),
      });
      if (activeAttempt.current !== attempt) return;
      setAttemptsUsed(counts => ({ ...counts, [lesson.lesson_id]: result.attempts_used }));
      if (result.success) {
        const reply = result.reply_uci ? game.move(result.reply_uci) : null;
        setSolved({ fen: game.fen(), lastMove: reply ? reply.lan : played.lan, san: played.san, replySan: reply?.san ?? null });
        setOutcomes(values => ({ ...values, [lesson.lesson_id]: 'solved' }));
        setFeedback('Correct.');
        return;
      }
      const exhausted = result.attempts_used >= lesson.interaction.maximum_attempts;
      const nextHintExists = hintIndex < lesson.hints.length - 1;
      setHintIndex(value => Math.min(value + 1, lesson.hints.length - 1));
      if (exhausted) {
        setOutcomes(values => ({ ...values, [lesson.lesson_id]: 'missed' }));
        setFeedback(`${played.san} is not one of the good moves here. That was your last try; the explanation is below.`);
      } else {
        if (!drill) setHeld({ move, san: played.san, after: game.fen() });
        setFeedback(`${played.san} is not one of the good moves here.${nextHintExists ? ' A new hint is shown.' : ''}`);
      }
    } catch (caught) {
      if (activeAttempt.current !== attempt) return;
      if (caught instanceof LessonAttemptLimitError) {
        setAttemptsUsed(counts => ({ ...counts, [lesson.lesson_id]: caught.attemptsUsed }));
        setOutcomes(values => ({ ...values, [lesson.lesson_id]: 'missed' }));
        setFeedback(`All ${caught.attemptsUsed} tries are used. Read the explanation before you go on.`);
        return;
      }
      console.error('Failed to record lesson attempt:', caught);
      setFeedback('Could not save this try. Check that Spot64 is running, then try the move again.');
    } finally {
      if (activeAttempt.current === attempt) {
        activeAttempt.current = null;
        setSubmitting(false);
      }
    }
  };

  const tryAgain = () => {
    setHeld(null);
    setFeedback(null);
  };
  const nextLesson = () => {
    if (submitting || activeAttempt.current !== null) return;
    setOutcomes(values => values[lesson.lesson_id] ? values : { ...values, [lesson.lesson_id]: finished ? 'missed' : 'skipped' });
    setCurrentIndex(index => index + 1);
    resetLesson();
    startedAt.current = performance.now();
  };

  const ideaShown = finished && (solved === null || showIdea);
  const heldMarks: Visualization[] | undefined = held
    ? [{ command: 'highlight_square', squares: [held.move.slice(0, 2), held.move.slice(2, 4)], description: `Your move: ${held.san}` }]
    : undefined;
  const choiceLabel = (choice: SafeOrBlunderChoice) => !finished || !context ? null
    : choice.san === context.played_san ? 'Your game move' : 'The good move';

  return renderScreen(<div className="board-workspace">
    <div className="board-workspace__board">
      <CoachBoard key={lesson.lesson_id} fen={held?.after ?? (ideaShown ? lesson.source.fen : solved?.fen ?? lesson.source.fen)}
        orientation={lesson.source.fen.split(' ')[1] === 'b' ? 'black' : 'white'}
        lastMove={held?.move ?? (ideaShown ? undefined : solved?.lastMove)}
        statusLabel={held ? `Your move ${held.san} is shown.` : !ideaShown && solved
          ? `You played ${solved.san}.${solved.replySan ? ` The best reply is ${solved.replySan}.` : ''}` : undefined}
        resetAfterAttempt testId="lesson-board" disabled={submitting || finished || drill || held !== null}
        visualizations={heldMarks ?? (ideaShown ? lesson.explanation?.visualizations : finished ? undefined : hint?.visualizations)}
        onMove={submitMove} />
    </div>
    <Panel className="board-workspace__side working-controls" aria-label="Training controls">
      <p className="eyebrow" role="status" aria-label="Lesson progress">Lesson {currentIndex + 1} of {sessionLessons.length}</p>
      {context ? <p data-testid="lesson-context">From your game against {context.opponent}, move {Math.ceil(context.ply / 2)}. You played {gameMove(context)}.{' '}
        <a className="study-link" href={`/games/${encodeURIComponent(context.game_id)}/analysis?ply=${context.ply}`}>Open the game</a></p> : null}
      <h2 className="lesson-instruction study-task" data-testid="lesson-instruction">
        {drill ? 'One of these is the move you played. Choose the good one.' : instruction(lesson, context)}
      </h2>
      {drill && <div role="group" aria-label="Move choices" className="study-choices">
        {moveChoices[lesson.lesson_id].map(choice => <Button key={choice.uci} aria-pressed={chosen === choice.uci}
          disabled={submitting || finished} onClick={() => void submitMove(choice.uci)}>
          {choice.san}{choiceLabel(choice) ? <> <small>{choiceLabel(choice)}</small></> : null}
        </Button>)}
      </div>}
      <div ref={feedbackPanel} role="status" aria-atomic="true">{feedback !== null && <p data-testid="lesson-feedback">{feedback}</p>}</div>
      {held ? <div><Button variant="primary" onClick={tryAgain}>Try again</Button></div> : null}
      <div role="status" aria-atomic="true">{hint !== undefined && <p className="study-hint" data-testid="lesson-hint">Hint: {hint.text}</p>}</div>
      <p className="meta">{attemptCount} of {lesson.interaction.maximum_attempts} tries used</p>
      {drill || finished ? null : <Button data-testid="request-hint-button"
        disabled={submitting || hintIndex >= lesson.hints.length - 1}
        onClick={() => setHintIndex(value => Math.min(value + 1, lesson.hints.length - 1))}>
        {hintIndex < 0 ? 'Show hint' : 'Next hint'}
      </Button>}
      {finished && <section data-testid="lesson-explanation"><h3>Explanation</h3><p>{lesson.explanation?.text}</p>
        {solved ? <Button aria-pressed={showIdea} onClick={() => setShowIdea(value => !value)}>
          {showIdea ? 'Show your move' : 'Show the engine’s idea'}</Button> : null}
      </section>}
      <div className="study-next">
        <Button variant={finished ? 'primary' : 'secondary'} data-testid="next-lesson-button" disabled={submitting}
          onClick={nextLesson}>{!finished ? 'Skip this lesson' : last ? 'Finish session' : 'Next lesson'}</Button>
        {!finished ? <p className="meta">A skipped lesson comes back in a later session.</p> : null}
      </div>
    </Panel>
  </div>);
};
