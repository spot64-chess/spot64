import { errorNotice } from './ErrorNotice';
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { Chess } from 'chess.js';
import { ApiClient, PuzzleConflictError } from '../api/client';
import type { PuzzleDailyRead, PuzzleMoveExplanationRead, PuzzlePreviewRead, PuzzleReviewRead, PuzzleRunRead, Visualization } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { BoardWithPanel } from './Layout';
import { Button, LoadingLine } from './Primitives';
import './PuzzleRound.css';

interface Attempt {
  move: string;
  runCursor: number;
  /** A hint asked for after the move returns the board to the puzzle, where the hint marks are. */
  hintStep: number;
  before: string;
  after: string;
  san: string;
  reviewCursor?: number;
}
interface Replay {
  fen: string;
  pgn: string;
  ply: number;
  labels: string[];
  explanation?: PuzzleMoveExplanationRead;
}
interface Practice { fen: string; cursor: number; complete: boolean; last: string }
/** The puzzle rating and streak when the round began, to show what the result changed. */
export interface RoundBaseline { rating: number; streak: number }

export function puzzleRatingText(daily: PuzzleDailyRead): string {
  const rating = Math.round(daily.rating);
  return `Puzzle rating: ${rating}${daily.provisional ? ` after ${daily.rated_count} ${daily.rated_count === 1 ? 'puzzle' : 'puzzles'}` : ''}`;
}

function outcome(run: PuzzleRunRead, baseline: RoundBaseline | null): string | null {
  // Unhinted solves add one, so a solved round that leaves the streak at 0 used a hint.
  if (run.mode === 'streak' && run.state === 'solved' && run.streak.current === 0) return 'You used a hint, so your streak starts again.';
  if (run.mode === 'streak' && run.state === 'solved') return `Solve streak: ${run.streak.current}`;
  if (run.mode === 'streak' && baseline?.streak) return `Your streak ended at ${baseline.streak}.`;
  if (!run.rated) return null;
  const label = puzzleRatingText(run.daily);
  if (!baseline) return label;
  const change = Math.round(run.daily.rating) - Math.round(baseline.rating);
  return `${label}, ${change > 0 ? '+' : change < 0 ? '−' : '±'}${Math.abs(change)}`;
}

function replayLine(fen: string, moves: string[]): Replay {
  const game = new Chess(fen);
  const labels = ['Start of the puzzle.'];
  for (const move of moves) {
    const { before, color, san } = game.move(move);
    labels.push(`${before.split(' ')[5]}${color === 'w' ? '.' : '...'} ${san}.`);
  }
  return { fen, pgn: game.pgn(), ply: 0, labels };
}

export function PuzzleRound({ position, run, baseline, pending, needsRefresh, next, hint, onMove, onAbandon, onRunChange, children }: {
  position: PuzzlePreviewRead;
  run: PuzzleRunRead | null;
  baseline: RoundBaseline | null;
  pending: boolean;
  needsRefresh: boolean;
  next: ReactNode;
  hint: ReactNode;
  onMove: (move: string) => Promise<PuzzleRunRead | undefined>;
  onAbandon: () => Promise<PuzzleRunRead | undefined>;
  onRunChange: (run: PuzzleRunRead) => void;
  children: ReactNode;
}) {
  const [storedAttempt, setAttempt] = useState<Attempt | null>(null);
  const [review, setReview] = useState<PuzzleReviewRead | null>(null);
  const [practice, setPractice] = useState<Practice | null>(null);
  const [storedReplay, setReplay] = useState<Replay | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ReactNode>('');
  const [message, setMessage] = useState('');
  const alive = useRef(true);
  const working = useRef(false);
  const frame = useRef<HTMLDivElement>(null);
  const feedback = useRef<HTMLElement>(null);
  const cursor = run?.cursor ?? 0;
  const latestCursor = useRef(cursor);
  latestCursor.current = cursor;
  // A hint asked for after the move hides it; a finished run reports no hint step, so only an active run compares.
  const hintedSince = (held: Attempt) => run?.state === 'active' && held.hintStep !== run.hint_step && !storedReplay?.explanation;
  const attempt = storedAttempt?.runCursor === cursor && !hintedSince(storedAttempt) ? storedAttempt : null;
  const replay = storedAttempt && !attempt ? null : storedReplay;
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  useEffect(() => {
    if (!storedAttempt) return;
    if (storedAttempt.runCursor === cursor) {
      // A hint returned the board to the puzzle; drop the hidden move so it cannot resurface later.
      if (!attempt) { setAttempt(null); setReplay(null); }
      return;
    }
    setAttempt(null); setReplay(null); setError('');
    setMessage('The puzzle position changed. Choose a move from the latest position.');
  }, [storedAttempt, attempt, cursor]);
  // On the phone the panel is under the board: bring a move's feedback or the result into view.
  const feedbackKey = attempt ? `attempt:${attempt.move}` : run?.state === 'active' ? '' : run?.state ?? '';
  const shownFeedback = useRef(feedbackKey);
  useEffect(() => {
    if (feedbackKey && feedbackKey !== shownFeedback.current) {
      feedback.current?.scrollIntoView?.({ block: 'nearest' });
    }
    shownFeedback.current = feedbackKey;
  }, [feedbackKey]);
  // The board stops taking moves when the round ends, also after a last wrong move that is still shown.
  const outcomePanel = useRef<HTMLElement>(null);
  const shownState = useRef(run.state);
  useEffect(() => {
    if (shownState.current === 'active' && run.state !== 'active') outcomePanel.current?.focus({ preventScroll: true });
    shownState.current = run.state;
  }, [run.state]);

  const active = !run || run.state === 'active';
  const terminal = !active;
  const solverBlack = (position.fen.split(' ')[1] === 'b') !== ((run?.played_moves.length ?? 0) % 2 === 1);
  const blocked = pending || loading || needsRefresh;

  const clearAttempt = () => {
    if (terminal && !practice) {
      void openReview(true);
      return;
    }
    setAttempt(null); setReplay(null); setError('');
    setMessage(practice ? 'Practice: try another move.' : 'Your turn. Try another move.');
    requestAnimationFrame(() => frame.current?.querySelector<HTMLInputElement>('input')?.focus());
  };

  const play = async (move: string): Promise<void> => {
    if (working.current || blocked || attempt || replay || practice?.complete) return;
    const before = practice?.fen ?? position.fen;
    const game = new Chess(before);
    const played = game.move(move);
    const candidate: Attempt = { move, runCursor: cursor, hintStep: run?.hint_step ?? 0, before, after: game.fen(), san: played.san,
      ...(practice ? { reviewCursor: practice.cursor } : {}) };
    setError(''); setMessage('');
    if (practice && review) {
      if (move !== review.solution[practice.cursor] && !game.isCheckmate()) {
        flushSync(() => setAttempt(candidate));
        return;
      }
      let cursor = practice.cursor + 1;
      let last = move;
      if (!game.isCheckmate() && cursor < review.solution.length) game.move(last = review.solution[cursor++]);
      const complete = game.isCheckmate() || cursor >= review.solution.length;
      flushSync(() => setPractice({ fen: game.fen(), cursor, complete, last }));
      setMessage(complete ? 'Solved in practice.' : 'Correct. Keep going.');
      return;
    }
    if (!active) return;
    working.current = true;
    try {
      const next = await onMove(move);
      if (!alive.current || !next || latestCursor.current !== candidate.runCursor) return;
      if (next.wrong_attempts > (run?.wrong_attempts ?? 0)) {
        // Commit the held position before CoachBoard restores its controlled FEN.
        flushSync(() => setAttempt({ ...candidate, hintStep: next.hint_step }));
      }
    } finally { working.current = false; }
  };

  const openReview = async (retry: boolean, completed = run) => {
    if (!completed || completed.state === 'active' || working.current || blocked) return;
    working.current = true; setLoading(true); setError('');
    try {
      const result = review ?? await ApiClient.getPuzzleReview(completed.run_id);
      if (!alive.current) return;
      const line = replayLine(result.initial_fen, result.solution);
      setReview(result); setAttempt(null);
      if (retry) {
        setReplay(null);
        setPractice({ fen: result.initial_fen, cursor: 0, complete: false, last: completed.setup });
        setMessage('');
      } else {
        setPractice(null); setReplay(line); setMessage('');
      }
    } catch (failure) {
      if (alive.current) setError(errorNotice(failure, 'load the solution'));
    } finally {
      working.current = false;
      if (alive.current) setLoading(false);
    }
  };

  const explain = async () => {
    if (!run || !attempt || attempt.runCursor !== latestCursor.current || working.current || blocked) return;
    working.current = true; setLoading(true); setError('');
    try {
      const result = await ApiClient.explainPuzzleMove(run.run_id, {
        expected_cursor: run.cursor, expected_revision: run.revision, move: attempt.move,
        ...(attempt.reviewCursor !== undefined ? { review_cursor: attempt.reviewCursor } : {}),
      });
      if (!alive.current || latestCursor.current !== attempt.runCursor) return;
      const line = replayLine(result.fen_before, [result.move, ...result.reply_line]);
      onRunChange(result.run);
      setReplay({ ...line, ply: 1, explanation: result });
    } catch (failure) {
      if (!alive.current || latestCursor.current !== attempt.runCursor) return;
      if (failure instanceof PuzzleConflictError) {
        onRunChange(failure.run); setAttempt(null); setReplay(null);
      }
      setError(errorNotice(failure, 'analyse this move'));
    } finally {
      working.current = false;
      if (alive.current) setLoading(false);
    }
  };

  const showingAttempt = !!attempt && (!replay || replay.ply === 1);
  const annotations: Visualization[] | undefined = showingAttempt ? [
    { command: 'highlight_square', squares: [attempt.move.slice(0, 2), attempt.move.slice(2, 4)], description: `Your move: ${attempt.san}` },
    ...(replay?.explanation?.visualizations.filter(item => item.command !== 'animate_line') ?? []),
  ] : replay || practice ? undefined : run?.hints.at(-1)?.visualizations;
  const solutionOpen = !!replay && !replay.explanation;

  const result = run && terminal ? outcome(run, baseline) : null;
  return <BoardWithPanel ref={frame} className={`puzzle-round${showingAttempt ? ' puzzle-round--attempt' : ''}`} role="region"
    aria-label="Puzzle workspace" panelLabel="Current puzzle" board={
      <CoachBoard flippable fen={replay?.fen ?? attempt?.after ?? practice?.fen ?? position.fen}
        pgn={replay?.pgn} selectedPly={replay?.ply}
        onSelectedPlyChange={replay ? ply => setReplay({ ...replay, ply }) : undefined}
        orientation={solverBlack ? 'black' : 'white'}
        lastMove={attempt?.move ?? practice?.last ?? run?.played_moves.at(-1) ?? position.setup}
        statusLabel={showingAttempt && !replay ? `Your move ${attempt.san} is shown.` : undefined}
        positionLabel={replay?.labels[replay.ply]}
        disabled={blocked || !!attempt || !!replay || (practice ? practice.complete : !active)}
        resetAfterAttempt showMoves={!!replay} testId="puzzle-board" onMove={play} visualizations={annotations} />
  }>
    {run?.state === 'solved' ? <section ref={element => { outcomePanel.current = element; if (!attempt) feedback.current = element; }} tabIndex={-1} className="puzzle-result puzzle-result--solved" role="status">
      <span className="puzzle-result__mark" aria-hidden="true">✓</span>
      <div><h2>Puzzle solved</h2>{result ? <p>{result}</p> : null}</div>
    </section> : run?.state === 'failed' || run?.state === 'abandoned' ? <section ref={element => { outcomePanel.current = element; if (!attempt) feedback.current = element; }} tabIndex={-1} className="puzzle-result" role="status">
      <h2>{run.mode === 'streak' ? 'Streak over' : run.state === 'abandoned' ? 'You gave up' : 'Not solved'}</h2>
      {result ? <p>{result}</p> : null}
    </section> : null}
    {practice ? <section className="puzzle-feedback" aria-label="Practice">
      <h3>{practice.complete ? 'Solved in practice' : 'Practice'}</h3>
    </section> : null}
    {attempt ? <section ref={feedback} className="puzzle-feedback puzzle-feedback--attempt" aria-label="Move feedback">
      <h3>{attempt.san} is not the solution</h3>
      <div className="puzzles-actions">
        <Button disabled={blocked} onClick={clearAttempt}>Try again</Button>
        <Button disabled={blocked || !!replay?.explanation} onClick={() => void explain()}>Explain this move</Button>
      </div>
    </section> : null}
    {replay ? <section className="puzzle-feedback" aria-label={replay.explanation ? 'Move explanation' : 'Solution'}>
      <h3>{replay.explanation ? ({ mistake: 'This move loses ground', alternative: 'This move also works', uncertain: 'No clear verdict' }[replay.explanation.verdict]) : 'Solution'}</h3>
      {replay.explanation ? <p>{replay.explanation.summary}</p> : null}
      <div className="puzzles-actions">
        <Button disabled={replay.ply === 0} onClick={() => setReplay({ ...replay, ply: replay.ply - 1 })}>Previous move</Button>
        <Button disabled={replay.ply === replay.labels.length - 1} onClick={() => setReplay({ ...replay, ply: replay.ply + 1 })}>Next move</Button>
        {!attempt ? <Button onClick={() => setReplay(null)}>Close solution</Button> : null}
      </div>
    </section> : null}
    {terminal || next ? <div className="puzzles-actions">{next}{terminal ? <>
      {run?.state !== 'solved' ? <Button disabled={blocked} onClick={() => void openReview(true)}>Practise again</Button> : null}
      {solutionOpen ? null : <Button disabled={blocked} onClick={() => void openReview(false)}>Review solution</Button>}</> : null}
    </div> : null}
    {loading ? <LoadingLine>Loading…</LoadingLine> : null}
    {error ? <p role="alert">{error}</p> : null}
    {message ? <p role="status">{message}</p> : null}
    {children}
    {active ? <div className="puzzles-actions">
      {hint}
      <Button disabled={blocked} onClick={async () => {
        const completed = await onAbandon();
        if (completed) await openReview(false, completed);
      }}>Show solution</Button>
    </div> : null}
  </BoardWithPanel>;
}
