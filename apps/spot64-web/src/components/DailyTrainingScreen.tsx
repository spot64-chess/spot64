import { hintMarks } from './playbackFrames';
import React, { useEffect, useRef, useState } from 'react';
import { errorNotice } from './ErrorNotice';
import { Chess } from 'chess.js';

import { ApiClient, getOrCreatePlayerId, LessonAttemptLimitError } from '../api/client';
import type { LessonContext, LessonSpec, SafeOrBlunderChoice, TrainingMode, TrainingSessionRead, Visualization } from '../api/types';
import { AppLink } from './AppLink';
import { CoachBoard } from './CoachBoard';
import { LessonExplanationText } from './LessonExplanationText';
import { LessonTrustLabel } from './LessonTrustLabel';
import { useLessonEvidence } from './useLessonEvidence';
import { hintsByLevel } from '../utils/lessonHints';
import { endgameAttemptFeedback } from '../utils/endgameAttemptFeedback';
import { BoardWithPanel, Column } from './Layout';
import { Button, LoadingLine, SegmentedControl } from './Primitives';
import { FOUNDATIONS_ROUTE } from '../foundationsRoute';
import { Rules } from './Study';
import { betterMoveTask, lessonCondition } from '../labels';
import './Study.css';
import './WorkingScreens.css';

/** "spent": the lesson's tries were all used outside this session (earlier, or in another tab). */
type Outcome = 'solved' | 'missed' | 'skipped' | 'spent';
/** A wrong move kept on the board until the player asks to try again. */
interface HeldMove { move: string; san: string; after: string }
/** How a lesson ended this session: the move played (and the engine's reply to a correct one). */
interface Ending { correct: boolean; fen: string; lastMove: string; san: string; replySan: string | null }

/** Explanation wording before a session loads. */
const NO_WORDING = { explanation_outcomes: {}, explanation_sentences: {} };

const TRAINING_MODES = [
  { value: 'review', label: 'Your lessons' },
  { value: 'safe_or_blunder', label: 'Safe or blunder' },
  { value: 'foundations', label: 'Foundations' },
] as const;

/** The move in the player's game, in move-number notation: "14. b5" or "14... b5". */
function gameMove(context: LessonContext): string {
  const number = Math.ceil(context.ply / 2);
  return `${number}${context.ply % 2 ? '.' : '...'} ${context.played_san}`;
}

function instruction(lesson: LessonSpec, context: LessonContext | undefined): string {
  if (context) return `${betterMoveTask(context.played_san, lesson.objective.instruction)}.`;
  // A replay of a game move whose game can no longer be named still gets a plain task.
  if (lesson.objective.type !== 'exact_replay') return lesson.objective.instruction;
  const condition = lessonCondition(lesson.objective.instruction);
  return `Find a good move${condition ? ` that ${condition}` : ''}.`;
}

function lessons(count: number): string {
  return `${count} ${count === 1 ? 'lesson' : 'lessons'}`;
}

function summary(outcomes: Outcome[]): string {
  const count = (outcome: Outcome) => outcomes.filter(value => value === outcome).length;
  const played = outcomes.length - count('spent');
  const sentences: string[] = [];
  if (played) {
    const parts = [`solved ${count('solved')}`, `missed ${count('missed')}`];
    if (count('skipped')) parts.push(`skipped ${count('skipped')}`);
    sentences.push(`You ${parts.slice(0, -1).join(', ')} and ${parts.at(-1)} of ${lessons(played)}.`);
  }
  if (count('spent')) sentences.push(`${lessons(count('spent'))} had no tries left.`);
  return sentences.join(' ');
}

export const DailyTrainingScreen: React.FC<{ onNavigate: (path: string) => void }> = ({ onNavigate }) => {
  const [mode, setMode] = useState<TrainingMode>('review');
  const [hasGames, setHasGames] = useState(false);
  const [round, setRound] = useState(0);
  const [moveChoices, setMoveChoices] = useState<Record<string, SafeOrBlunderChoice[]>>({});
  const [contexts, setContexts] = useState<Record<string, LessonContext>>({});
  const [wording, setWording] = useState<Pick<TrainingSessionRead, 'explanation_outcomes' | 'explanation_sentences'>>(NO_WORDING);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<React.ReactNode>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessionLessons, setSessionLessons] = useState<LessonSpec[]>([]);
  const [currentIndex, setCurrentIndex] = useState(0);
  const [hintIndex, setHintIndex] = useState(-1);
  const [feedback, setFeedback] = useState<React.ReactNode>(null);
  const [submitting, setSubmitting] = useState(false);
  const [attemptsUsed, setAttemptsUsed] = useState<Record<string, number>>({});
  const [held, setHeld] = useState<HeldMove | null>(null);
  const [ending, setEnding] = useState<Ending | null>(null);
  const [showIdea, setShowIdea] = useState(false);
  const [chosen, setChosen] = useState<string | null>(null);
  const [outcomes, setOutcomes] = useState<Record<string, Outcome>>({});
  const activeAttempt = useRef<{ sessionId: string; lessonId: string } | null>(null);
  const startedAt = useRef(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const feedbackBlock = useRef<HTMLDivElement>(null);
  const resultBlock = useRef<HTMLElement>(null);
  const playback = useLessonEvidence(sessionLessons[currentIndex]?.lesson_id ?? null);
  const example = playback.preview;
  useEffect(() => {
    if (currentIndex > 0) heading.current?.focus();
  }, [currentIndex]);
  // On the phone the panel is under the board: bring a move's feedback and the next step into view.
  useEffect(() => {
    if (feedback === null) return;
    (resultBlock.current ?? feedbackBlock.current)?.scrollIntoView?.({ block: 'nearest' });
    if (resultBlock.current) feedbackBlock.current?.focus({ preventScroll: true });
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
        if (!session.lessons.length) {
          // The games only choose the next step, so Train opens without them.
          const games = await ApiClient.getPlayerGames(getOrCreatePlayerId()).catch(() => null);
          if (cancelled) return;
          setHasGames(Boolean(games?.items.length));
        }
        setSessionId(session.session_id);
        setSessionLessons(session.lessons);
        setMoveChoices(session.move_choices);
        setContexts(session.contexts);
        setWording({ explanation_outcomes: session.explanation_outcomes, explanation_sentences: session.explanation_sentences });
        setAttemptsUsed(session.attempts_used);
        startedAt.current = performance.now();
      } catch (caught) {
        if (cancelled) return;
        setError(errorNotice(caught, 'load your training'));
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
    setEnding(null);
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
    setWording(NO_WORDING);
    setCurrentIndex(0);
    setAttemptsUsed({});
    setOutcomes({});
    setSubmitting(false);
    resetLesson();
  };
  const renderScreen = (content: React.ReactNode) => <Column className="daily-training-screen">
    <header className="training-heading">
      <h1 ref={heading} tabIndex={-1}>Train</h1>
      <AppLink className="btn btn--secondary" path="/library" onNavigate={onNavigate}>Library</AppLink>
    </header>
    <SegmentedControl className="study-modes" label="Training mode" options={TRAINING_MODES} value={mode}
      disabled={submitting} onChange={next => next === 'foundations' ? onNavigate(FOUNDATIONS_ROUTE) : loadSession(next)} />
    {content}
  </Column>;

  if (loading) return renderScreen(<LoadingLine data-testid="loading-indicator">Loading your training…</LoadingLine>);
  if (error) return renderScreen(<div role="alert" data-testid="error-message">{error}</div>);
  if (sessionLessons.length === 0) return renderScreen(<div className="study-empty" data-testid="no-eligible-lessons">
    <p>{mode === 'safe_or_blunder' ? 'No safe-or-blunder drills yet.' : 'No lessons yet.'}</p>
    <Button variant="primary" onClick={() => onNavigate(hasGames ? '/games' : '/play')}>{hasGames ? 'Review a game' : 'Play a game'}</Button>
  </div>);
  if (currentIndex >= sessionLessons.length) return renderScreen(<div data-testid="session-complete" className="training-result">
    <p>{summary(Object.values(outcomes))}</p>
    <Button variant="primary" onClick={() => loadSession(mode)}>Practise again</Button>
  </div>);

  const lesson = sessionLessons[currentIndex];
  const context = contexts[lesson.lesson_id];
  const drill = mode === 'safe_or_blunder';
  const hints = hintsByLevel(lesson.hints);
  const hint = hintIndex >= 0 ? hints[hintIndex] : undefined;
  const attemptCount = attemptsUsed[lesson.lesson_id];
  const finished = ending !== null || attemptCount >= lesson.interaction.maximum_attempts;
  const explanation = wording.explanation_sentences[lesson.lesson_id];
  const reason = finished ? explanation?.find(sentence => sentence.kind !== 'advice')?.text ?? lesson.explanation?.text : undefined;
  const best = finished ? lesson.interaction.accepted_moves[0] : undefined;
  const better = finished ? best?.lan ?? best?.san ?? lesson.interaction.solution[0] : undefined;
  const betterMove = better ? new Chess(lesson.source.fen).move(better) : null;

  const submitMove = async (move: string) => {
    if (sessionId === null || submitting || activeAttempt.current !== null || finished || held) return;
    const attempt = { sessionId, lessonId: lesson.lesson_id };
    activeAttempt.current = attempt;
    setSubmitting(true);
    if (drill) setChosen(move);
    const game = new Chess(lesson.source.fen);
    const played = game.move(move);
    try {
      const result = await ApiClient.recordLessonAttempt({
        session_id: sessionId,
        lesson_id: lesson.lesson_id,
        source_kind: 'persisted_opportunity',
        submitted_move: move,
        elapsed_ms: Math.round(performance.now() - startedAt.current),
        hints_used: Math.max(hintIndex + 1, 0),
      });
      if (activeAttempt.current !== attempt) return;
      const exactFeedback = endgameAttemptFeedback(result);
      setAttemptsUsed(counts => ({ ...counts, [lesson.lesson_id]: result.attempts_used }));
      if (result.success) {
        const reply = result.reply_uci ? game.move(result.reply_uci) : null;
        setEnding({ correct: true, fen: game.fen(), lastMove: reply ? reply.lan : played.lan, san: played.san, replySan: reply?.san ?? null });
        setShowIdea(false);
        setOutcomes(values => ({ ...values, [lesson.lesson_id]: 'solved' }));
        setFeedback(`Correct.${exactFeedback}`);
        return;
      }
      const exhausted = result.attempts_used >= lesson.interaction.maximum_attempts;
      if (drill || exhausted) {
        // A drill has two choices, so one wrong answer gives the other away: it ends the drill.
        setEnding({ correct: false, fen: game.fen(), lastMove: played.lan, san: played.san, replySan: null });
        setShowIdea(false);
        setOutcomes(values => ({ ...values, [lesson.lesson_id]: 'missed' }));
        setFeedback((drill ? `${played.san} is the move from your game.` : `${played.san} is not one of the good moves here.`) + exactFeedback);
      } else {
        const nextHintExists = hintIndex < hints.length - 1;
        setHintIndex(value => Math.min(value + 1, hints.length - 1));
        setHeld({ move, san: played.san, after: game.fen() });
        setFeedback(`${played.san} is not one of the good moves here.${nextHintExists ? ' A new hint is shown.' : ''}${exactFeedback}`);
      }
    } catch (caught) {
      if (activeAttempt.current !== attempt) return;
      if (caught instanceof LessonAttemptLimitError) {
        // The server recorded nothing: the tries were used outside this session, so this is not a miss.
        setAttemptsUsed(counts => ({ ...counts, [lesson.lesson_id]: caught.attemptsUsed }));
        setFeedback('Read the explanation before you go on.');
        return;
      }
      setFeedback(errorNotice(caught, 'save this try'));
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
    // A lesson finished without an outcome from this session had its tries used outside it.
    setOutcomes(values => values[lesson.lesson_id] ? values : { ...values, [lesson.lesson_id]: finished ? 'spent' : 'skipped' });
    setCurrentIndex(index => index + 1);
    resetLesson();
    startedAt.current = performance.now();
  };

  const ideaShown = finished && (ending === null || showIdea);
  const ideaMarks = lesson.explanation?.visualizations;
  const ideaMove = ideaShown && !ideaMarks?.length ? betterMove : null;
  const heldMarks: Visualization[] | undefined = held
    ? [{ command: 'highlight_square', squares: [held.move.slice(0, 2), held.move.slice(2, 4)], description: `Your move: ${held.san}` }]
    : undefined;
  // A drill names its choices only once it is answered: before that the labels would give the answer away.
  const choiceLabel = (choice: SafeOrBlunderChoice) => !finished || !context ? null
    : choice.san === context.played_san ? 'Your game move' : 'The good move';
  const revealGameMove = !drill || finished;

  return renderScreen(<BoardWithPanel className="training-workspace" panelLabel="Training controls" board={
    <CoachBoard key={lesson.lesson_id} fen={example?.fen ?? held?.after ?? (ideaShown ? ideaMove?.after ?? lesson.source.fen : ending?.fen ?? lesson.source.fen)}
      orientation={lesson.source.fen.split(' ')[1] === 'b' ? 'black' : 'white'}
      frameRef={playback.board} preview={example !== null}
      lastMove={example ? example.lastMove : held?.move ?? (ideaShown ? ideaMove?.lan : ending?.lastMove)}
      statusLabel={example ? undefined : held ? `Your move ${held.san} is shown.` : ideaShown || !ending ? undefined
        : ending.correct ? `You played ${ending.san}.${ending.replySan ? ` The best reply is ${ending.replySan}.` : ''}`
        : `Your move ${ending.san} is shown.`}
      resetAfterAttempt showMoves={false} testId="lesson-board" disabled={submitting || finished || drill || held !== null}
      visualizations={example ? example.marks : heldMarks ?? (ideaShown ? ideaMarks : finished || !hint ? undefined : hint.visualizations?.length ? hint.visualizations : hintMarks(lesson.source.fen, hint.text))}
      onMove={submitMove} />
  }>
    <h2 className="lesson-instruction study-task" data-testid="lesson-instruction">
      {drill ? 'One of these is the move you played. Choose the good one.' : instruction(lesson, context)}
    </h2>
    {drill && <div role="group" aria-label="Move choices" className="study-choices">
      {moveChoices[lesson.lesson_id].map(choice => <Button key={choice.uci} aria-pressed={chosen === choice.uci}
        disabled={submitting || finished} onClick={() => void submitMove(choice.uci)}>
        {choice.san}{choiceLabel(choice) ? <> <small>{choiceLabel(choice)}</small></> : null}
      </Button>)}
    </div>}
    <div ref={feedbackBlock} tabIndex={finished ? -1 : undefined} className="study-feedback">
      <div role="status" aria-atomic="true">{feedback !== null && <p data-testid="lesson-feedback">{feedback}</p>}</div>
      {held ? <Button variant="primary" onClick={tryAgain}>Try again</Button> : null}
    </div>
    <div role="status" aria-atomic="true">{!finished && hint !== undefined && <p className="study-hint" data-testid="lesson-hint" data-level={hint.level}>{hint.text}</p>}</div>
    {!finished && lesson.interaction.maximum_attempts - attemptCount === 1 ? <p className="meta">Last try.</p> : null}
    {finished ? <section ref={resultBlock} className="training-result" data-testid="lesson-explanation">
      {reason ? <p>{reason}</p> : null}
      {reason && wording.explanation_outcomes[lesson.lesson_id]?.kind === 'accepted' ? <p className="meta">Written by your local model</p> : null}
      {betterMove && !ending?.correct ? <p>Better move: <strong>{betterMove.san}</strong></p> : null}
      <div className="study-button-row">
        <Button variant="primary" data-testid="next-lesson-button" disabled={submitting} onClick={nextLesson}>Next</Button>
        {ending ? <Button onClick={() => { playback.clear(); setShowIdea(value => !value); }}>
          {showIdea ? 'Show your move' : 'Show on the board'}</Button> : null}
        <LessonTrustLabel verification={lesson.verification} />
      </div>
    </section> : <div className="study-button-row">
      {!drill ? <Button data-testid="request-hint-button" disabled={submitting || hintIndex >= hints.length - 1}
        onClick={() => setHintIndex(value => Math.min(value + 1, hints.length - 1))}>Hint</Button> : null}
      <Button data-testid="next-lesson-button" disabled={submitting} onClick={nextLesson}>Skip</Button>
      <LessonTrustLabel verification={lesson.verification} />
    </div>}
    {context || (finished && explanation?.length) ? <Rules title={finished ? 'More about this move' : 'From your game'}>
      {context ? <p data-testid="lesson-context">From your game against {context.opponent}, move {Math.ceil(context.ply / 2)}.
        {revealGameMove ? <> You played {gameMove(context)}.{' '}
          <AppLink className="study-link" path={`/games/${encodeURIComponent(context.game_id)}/analysis?ply=${context.ply}`} onNavigate={onNavigate}>Open the game</AppLink></> : null}</p> : null}
      {finished && explanation?.length ? <LessonExplanationText lesson={lesson} evidence={{ explanation_outcome: null, explanation_sentences: explanation }} board={playback.board} selected={example?.sentence} onPreview={playback.onPreview} /> : null}
    </Rules> : null}
  </BoardWithPanel>);
};
