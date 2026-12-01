import { useEffect, useRef, useState, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { Chess } from 'chess.js';
import { ApiClient, PuzzleConflictError } from '../api/client';
import type { PuzzleMoveExplanationRead, PuzzleReviewRead, PuzzleRunRead, Visualization } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { Button, Panel } from './Primitives';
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
  length: number;
  explanation?: PuzzleMoveExplanationRead;
}
interface Practice { fen: string; cursor: number; complete: boolean; last: string }
/** The puzzle rating and streak when the round began, to show what the result changed. */
export interface RoundBaseline { rating: number; streak: number }

function outcome(run: PuzzleRunRead, baseline: RoundBaseline | null): string {
  if (run.mode === 'streak') {
    if (run.state === 'failed') return !baseline ? 'Your streak has ended.' : baseline.streak > 0 ? `Your streak ended at ${baseline.streak}.` : 'No puzzles were solved in this streak.';
    // Unhinted solves add one, so a solved round that leaves the streak at 0 used a hint.
    return run.streak.current === 0 ? 'You used a hint, so your streak starts again from 0.' : `Streak: ${run.streak.current}.`;
  }
  if (!run.rated) return 'Practice: your puzzle rating did not change.';
  const rating = Math.round(run.daily.rating);
  if (!baseline) return `Puzzle rating: ${rating}.`;
  const before = Math.round(baseline.rating);
  const change = rating - before;
  return `Puzzle rating ${before} → ${rating} (${change > 0 ? '+' : change < 0 ? '−' : '±'}${Math.abs(change)}).`;
}

function replayLine(fen: string, moves: string[]): Replay {
  const game = new Chess(fen);
  for (const move of moves) game.move(move);
  return { fen, pgn: game.pgn(), ply: 0, length: moves.length };
}

export function PuzzleRound({ run, baseline, pending, needsRefresh, next, onMove, onRunChange, children }: {
  run: PuzzleRunRead;
  baseline: RoundBaseline | null;
  pending: boolean;
  needsRefresh: boolean;
  next: ReactNode;
  onMove: (move: string) => Promise<PuzzleRunRead | undefined>;
  onRunChange: (run: PuzzleRunRead) => void;
  children: ReactNode;
}) {
  const [storedAttempt, setAttempt] = useState<Attempt | null>(null);
  const [review, setReview] = useState<PuzzleReviewRead | null>(null);
  const [practice, setPractice] = useState<Practice | null>(null);
  const [storedReplay, setReplay] = useState<Replay | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const alive = useRef(true);
  const working = useRef(false);
  const frame = useRef<HTMLDivElement>(null);
  const feedback = useRef<HTMLElement>(null);
  const latestCursor = useRef(run.cursor);
  latestCursor.current = run.cursor;
  // A hint asked for after the move hides it; a finished run reports no hint step, so only an active run compares.
  const hintedSince = (held: Attempt) => run.state === 'active' && held.hintStep !== run.hint_step && !storedReplay?.explanation;
  const attempt = storedAttempt?.runCursor === run.cursor && !hintedSince(storedAttempt) ? storedAttempt : null;
  const replay = storedAttempt && !attempt ? null : storedReplay;
  useEffect(() => {
    alive.current = true;
    return () => { alive.current = false; };
  }, []);
  useEffect(() => {
    if (!storedAttempt) return;
    if (storedAttempt.runCursor === run.cursor) {
      // A hint returned the board to the puzzle; drop the hidden move so it cannot resurface later.
      if (!attempt) { setAttempt(null); setReplay(null); }
      return;
    }
    setAttempt(null); setReplay(null); setError('');
    setMessage('The puzzle position changed. Choose a move from the latest position.');
  }, [storedAttempt, attempt, run.cursor]);
  // On the phone the panel is under the board: bring a move's feedback or the result into view.
  const feedbackKey = attempt ? `attempt:${attempt.move}` : run.state === 'solved' || run.state === 'failed' ? run.state : '';
  const shownFeedback = useRef(feedbackKey);
  useEffect(() => {
    if (feedbackKey && feedbackKey !== shownFeedback.current) feedback.current?.scrollIntoView?.({ block: 'nearest' });
    shownFeedback.current = feedbackKey;
  }, [feedbackKey]);

  const active = run.state === 'active';
  const terminal = run.state === 'solved' || run.state === 'failed';
  const solverBlack = (run.fen.split(' ')[1] === 'b') !== (run.played_moves.length % 2 === 1);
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
    const before = practice?.fen ?? run.fen;
    const game = new Chess(before);
    const played = game.move(move);
    const candidate: Attempt = { move, runCursor: run.cursor, hintStep: run.hint_step, before, after: game.fen(), san: played.san,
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
      setMessage(complete ? 'Solved in practice. Your recorded result is unchanged.' : 'Correct. Keep going.');
      return;
    }
    if (!active) return;
    working.current = true;
    try {
      const next = await onMove(move);
      if (!alive.current || !next || latestCursor.current !== candidate.runCursor) return;
      if (next.wrong_attempts > run.wrong_attempts) {
        // Commit the held position before CoachBoard restores its controlled FEN.
        flushSync(() => setAttempt({ ...candidate, hintStep: next.hint_step }));
      }
    } finally { working.current = false; }
  };

  const openReview = async (retry: boolean) => {
    if (!terminal || working.current || blocked) return;
    working.current = true; setLoading(true); setError('');
    try {
      const result = review ?? await ApiClient.getPuzzleReview(run.run_id);
      if (!alive.current) return;
      const line = replayLine(result.initial_fen, result.solution);
      setReview(result); setAttempt(null);
      if (retry) {
        setReplay(null);
        setPractice({ fen: result.initial_fen, cursor: 0, complete: false, last: run.setup });
        setMessage('');
      } else {
        setPractice(null); setReplay(line); setMessage('');
      }
    } catch (failure) {
      if (alive.current) setError(failure instanceof Error ? failure.message : 'Could not load the solution.');
    } finally {
      working.current = false;
      if (alive.current) setLoading(false);
    }
  };

  const explain = async () => {
    if (!attempt || attempt.runCursor !== latestCursor.current || working.current || blocked) return;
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
      setError(failure instanceof Error ? failure.message : 'Could not analyze this move.');
    } finally {
      working.current = false;
      if (alive.current) setLoading(false);
    }
  };

  const showingAttempt = !!attempt && (!replay || replay.ply === 1);
  const annotations: Visualization[] | undefined = showingAttempt ? [
    { command: 'highlight_square', squares: [attempt.move.slice(0, 2), attempt.move.slice(2, 4)], description: `Your move: ${attempt.san}` },
    ...(replay?.explanation?.visualizations.filter(item => item.command !== 'animate_line') ?? []),
  ] : replay || practice ? undefined : run.hints.at(-1)?.visualizations;
  const solutionOpen = !!replay && !replay.explanation;

  return <div ref={frame} className={`board-workspace puzzle-round${showingAttempt ? ' puzzle-round--attempt' : ''}`} role="region" aria-label="Puzzle workspace">
    <div className="board-workspace__board">
      <CoachBoard flippable fen={replay?.fen ?? attempt?.after ?? practice?.fen ?? run.fen}
        pgn={replay?.pgn} selectedPly={replay?.ply}
        onSelectedPlyChange={replay ? ply => setReplay({ ...replay, ply }) : undefined}
        orientation={solverBlack ? 'black' : 'white'}
        lastMove={attempt?.move ?? practice?.last ?? run.played_moves.at(-1) ?? run.setup}
        statusLabel={showingAttempt && !replay ? `Your move ${attempt.san} is shown.` : undefined}
        positionLabel={replay ? replay.ply === 0 ? 'Start position.' : `Move ${replay.ply} of ${replay.length}.` : undefined}
        disabled={blocked || !!attempt || !!replay || (practice ? practice.complete : !active)}
        resetAfterAttempt showMoves={!!replay} testId="puzzle-board" onMove={play} visualizations={annotations} />
    </div>
    <Panel className="board-workspace__side working-controls" aria-label="Current puzzle">
      {run.state === 'solved' ? <section ref={attempt ? undefined : feedback} className="puzzle-result puzzle-result--solved felt on-wood" role="status">
        <span className="puzzle-result__mark" aria-hidden="true">✓</span>
        <div><h2>Puzzle solved</h2><p>{outcome(run, baseline)}</p></div>
      </section> : run.state === 'failed' ? <section ref={attempt ? undefined : feedback} className="puzzle-result" role="status">
        <h2>{run.mode === 'streak' ? 'Streak over' : 'Not solved'}</h2><p>{outcome(run, baseline)}</p>
        <p>See the solution, or practise it again. Practising does not change your result.</p>
      </section> : null}
      {practice ? <section className="puzzle-feedback" aria-label="Practice">
        <h3>{practice.complete ? 'Solved in practice' : 'Practice'}</h3>
        <p>Try as often as you like. Your rating and streak will not change.</p>
      </section> : null}
      {attempt ? <section ref={feedback} className="puzzle-feedback puzzle-feedback--attempt" aria-label="Move feedback">
        <h3>{attempt.san} is not the solution</h3>
        <p>Your move stays on the board so you can see it. It may still be a good move; it is not the one from the game.</p>
        <div className="puzzles-actions">
          <Button disabled={blocked} onClick={clearAttempt}>Try again</Button>
          <Button disabled={blocked || !!replay?.explanation} onClick={() => void explain()}>Explain this move</Button>
        </div>
        {active ? <p>Explaining the move counts as using a hint.</p> : null}
      </section> : null}
      {replay ? <section className="puzzle-feedback" aria-label={replay.explanation ? 'Move explanation' : 'Solution'}>
        <h3>{replay.explanation ? ({ mistake: 'This move loses ground', alternative: 'This move also works', uncertain: 'No clear verdict' }[replay.explanation.verdict]) : 'Solution'}</h3>
        {replay.explanation ? <p>{replay.explanation.summary}</p> : null}
        <p>Move {replay.ply} of {replay.length}. {replay.ply === 0 ? 'Start position.' : replay.explanation ? replay.ply === 1 ? 'Your move.' : 'The engine’s reply line.' : 'The solution, move by move.'}</p>
        <div className="puzzles-actions">
          <Button disabled={replay.ply === 0} onClick={() => setReplay({ ...replay, ply: replay.ply - 1 })}>Previous move</Button>
          <Button disabled={replay.ply === replay.length} onClick={() => setReplay({ ...replay, ply: replay.ply + 1 })}>Next move</Button>
          {!attempt ? <Button onClick={() => setReplay(null)}>Close solution</Button> : null}
        </div>
      </section> : null}
      {terminal || next ? <div className="puzzles-actions">{next}{terminal ? <>
        <Button disabled={blocked} onClick={() => void openReview(true)}>Practise again</Button>
        {solutionOpen ? null : <Button disabled={blocked} onClick={() => void openReview(false)}>Review solution</Button>}</> : null}
      </div> : null}
      {loading ? <p role="status">Loading…</p> : null}
      {error ? <p role="alert">{error}</p> : null}
      {message ? <p role="status">{message}</p> : null}
      {children}
    </Panel>
  </div>;
}
