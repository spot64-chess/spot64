import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, ApiRequestError } from '../api/client';
import type { ReviewComparisonRead, SentenceEvidence } from '../api/types';
import { saveCoachTone, saveExperimentalCoach } from '../experimentalCoach';
import { AnalysisScreen } from './AnalysisScreen';
import { makeGameReview, reviewComparison } from './review.test-fixtures';
import { BUSY_RETRY_DELAYS_MS } from './useEngine';

vi.mock('chessground', () => ({ Chessground: () => ({ set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn() }) }));

async function reviewTool(name: string) {
  fireEvent.click(await screen.findByRole('button', { name: 'Review tools' }));
  fireEvent.click(screen.getByRole('menuitem', { name }));
}

const busy = () => new ApiRequestError('Analysis capacity is busy; try again shortly', 503);

function withLesson(source_fen: string): ReviewComparisonRead {
  const line = (text: string, moves: string[], detail: string, premises: SentenceEvidence[] = []): SentenceEvidence =>
    ({ kind: 'line', text, detail, origin_fen: source_fen, moves, squares: [], premises });
  return { ...reviewComparison(source_fen), lesson: {
    headline: line('After Bc4, Black has a knight in the centre on c6.', ['f1c4', 'b8c6'], 'Bc4 Nc6'),
    text: [
      { kind: 'advice', text: 'From there it reaches both sides of the board.', detail: null, origin_fen: null, moves: [], squares: [], premises: [] },
      line('Better: move your knight from g1 to f3.', ['g1f3'], 'Nf3'),
    ],
    also: line('Also good: move your pawn from d2 to d4 or move your pawn from c2 to c4.', ['d2d4'], 'd4', [line('d4', ['d2d4'], 'd4'), line('c4', ['c2c4'], 'c4')]),
    habit: 'Next time: before you move a piece, ask what it was guarding.',
    question: { text: "Can't I take the knight on c6?", answer: "No: Black's pawn on b7 protects it." },
    threat: null,
    chance: { moves: ['g1f3', 'f3e5'], squares: ['e5'] },
  } };
}

describe('the experimental coach in a game review', () => {
  const review = makeGameReview();
  const standard = reviewComparison(review.moves[2].source_fen);
  const lesson = withLesson(review.moves[2].source_fen);
  /** Only the new coach's requests carry options. */
  const answers = (coach: () => Promise<ReviewComparisonRead | null>) =>
    vi.spyOn(ApiClient, 'explainReviewMove').mockImplementation((_game, _ply, options) => options ? coach() : Promise.resolve(standard));

  beforeEach(() => {
    vi.spyOn(ApiClient, 'getGameReview').mockResolvedValue(review);
    vi.spyOn(ApiClient, 'getGameAnalysisStatus').mockResolvedValue({ status: 'completed' });
    localStorage.setItem('spot64_player_id', 'player-1');
    localStorage.setItem('spot64_player_token:player-1', 'secret');
    saveExperimentalCoach(true);
  });
  afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); saveExperimentalCoach(false); localStorage.clear(); });

  it('stays away while the switch is off', async () => {
    saveExperimentalCoach(false);
    const explain = answers(() => Promise.resolve(lesson));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    expect(await screen.findByRole('group', { name: 'You played' })).toBeVisible();
    expect(screen.queryByRole('region', { name: 'Experimental coach' })).not.toBeInTheDocument();
    expect(explain).toHaveBeenCalledExactlyOnceWith('game-1', 3);
  });

  it('shows the moves at once and its lesson beside them when it is ready', async () => {
    let answer!: (read: ReviewComparisonRead) => void;
    answers(() => new Promise(resolve => { answer = resolve; }));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    const coach = within(await screen.findByRole('region', { name: 'Experimental coach' }));
    expect(await screen.findByRole('group', { name: 'You played' })).toBeVisible();
    expect(coach.getByRole('status')).toHaveTextContent('Looking for the reason…');

    await act(async () => answer(lesson));
    expect(coach.getByText('After Bc4, Black has a knight in the centre on c6.')).toBeVisible();
    expect(screen.getByText('The bishop aims at f7.')).toBeVisible();
    // The board shows the better move at once, from before the player's move.
    const drawn = within(screen.getByRole('list', { name: 'Board annotations' }));
    expect(drawn.getByText('1. Better move (g1 to f3)')).toBeInTheDocument();
    expect(drawn.getByText('2. What comes next (f3 to e5)')).toBeInTheDocument();
    expect(drawn.getByText(/The attack/)).toHaveTextContent('e5');
    expect(screen.getByRole('button', { name: 'Before your move' })).toHaveAttribute('aria-pressed', 'true');
    // The moves behind the sentence show on the review board.
    fireEvent.click(coach.getAllByRole('button', { name: 'Show on the board' })[0]);
    expect(coach.getByText('Bc4 Nc6')).toBeVisible();
    expect(coach.getByRole('group', { name: 'Example: Evidence: Experimental coach' })).toBeVisible();
    // The reason, the better move and the habit show at once; the answer to the question on demand.
    expect(coach.getByText('From there it reaches both sides of the board.')).toBeVisible();
    expect(coach.getByText('Better: move your knight from g1 to f3.')).toBeVisible();
    expect(coach.getByText('Next time: before you move a piece, ask what it was guarding.')).toBeVisible();
    expect(coach.getByText("No: Black's pawn on b7 protects it.")).not.toBeVisible();
    fireEvent.click(coach.getByText("Can't I take the knight on c6?"));
    expect(coach.getByText("No: Black's pawn on b7 protects it.")).toBeVisible();
    // Every other move that it offers plays on the board.
    fireEvent.click(coach.getAllByRole('button', { name: 'Show on the board' }).at(-1)!);
    fireEvent.click(coach.getByRole('button', { name: 'c4' }));
    expect(coach.getByRole('button', { name: 'c4' })).toHaveAttribute('aria-pressed', 'true');
  });

  it('shows what the opponent can do on the board after the move', async () => {
    const threat = { moves: ['b8c6', 'c6d4'], squares: ['d4'] };
    answers(() => Promise.resolve({ ...lesson, lesson: { ...lesson.lesson!, threat } }));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    const drawn = within(await screen.findByRole('list', { name: 'Board annotations' }));
    expect(drawn.getByText('1. What your opponent can do (b8 to c6)')).toBeInTheDocument();
    expect(drawn.getByText('2. What comes next (c6 to d4)')).toBeInTheDocument();
    expect(drawn.getByText(/What it goes for/)).toHaveTextContent('d4');
    expect(drawn.queryByText(/Better move/)).not.toBeInTheDocument();
    expect(screen.getByText(/After your move\./)).toBeInTheDocument();
    // The better move is one click away.
    const coach = within(screen.getByRole('region', { name: 'Experimental coach' }));
    fireEvent.click(coach.getAllByRole('button', { name: 'Show on the board' }).at(-1)!);
    expect(screen.queryByText('1. What your opponent can do (b8 to c6)')).not.toBeInTheDocument();
  });

  it('keeps the arrow keys on the game while only the better move shows', async () => {
    answers(() => Promise.resolve(lesson));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    expect(await screen.findByText('1. Better move (g1 to f3)')).toBeInTheDocument();
    fireEvent.keyDown(document.body, { key: 'ArrowLeft' });
    expect(screen.queryByRole('region', { name: 'Experimental coach' })).not.toBeInTheDocument();
    expect(screen.queryByText('1. Better move (g1 to f3)')).not.toBeInTheDocument();
  });

  it('keeps the better move on the board when the explanation is asked for again', async () => {
    answers(() => Promise.resolve(lesson));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    expect(await screen.findByText('1. Better move (g1 to f3)')).toBeInTheDocument();
    await reviewTool('Explain my move');
    expect(screen.getByText('1. Better move (g1 to f3)')).toBeInTheDocument();
  });

  it('leaves the board alone when the player already looks at a line', async () => {
    let answer!: (read: ReviewComparisonRead) => void;
    answers(() => new Promise(resolve => { answer = resolve; }));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    await screen.findByRole('group', { name: 'You played' });
    fireEvent.click(screen.getByRole('button', { name: 'Before your move' }));
    await act(async () => answer(lesson));
    expect(screen.queryByText(/Better move \(g1 to f3\)/)).not.toBeInTheDocument();
  });

  it('asks for the lesson in the tone the player chose', async () => {
    saveCoachTone('drama');
    const explain = answers(() => Promise.resolve(lesson));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    await screen.findByText('After Bc4, Black has a knight in the centre on c6.');
    expect(explain.mock.calls.find(call => call[2])![2]).toMatchObject({ coach: 'experimental', tone: 'drama' });
    saveCoachTone('serious');
  });

  it('leaves the plain lines when it has nothing to add', async () => {
    answers(() => Promise.resolve({ ...lesson, lesson: null }));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    expect(await screen.findByRole('group', { name: 'You played' })).toBeVisible();
    expect(screen.queryByRole('region', { name: 'Experimental coach' })).not.toBeInTheDocument();
  });

  it('asks a busy engine again, then says so and lets the player try once more', async () => {
    const replies = [busy(), busy(), busy(), busy()];
    const explain = answers(() => replies.length ? Promise.reject(replies.shift()!) : Promise.resolve(lesson));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await reviewTool('Explain my move');
    const coach = within(await screen.findByRole('region', { name: 'Experimental coach' }));
    for (const delay of BUSY_RETRY_DELAYS_MS) await act(() => vi.advanceTimersByTimeAsync(delay));
    const again = await coach.findByRole('button', { name: 'Try again' });
    expect(explain.mock.calls.filter(call => call[2])).toHaveLength(1 + BUSY_RETRY_DELAYS_MS.length);
    fireEvent.click(again);
    expect(await coach.findByText('After Bc4, Black has a knight in the centre on c6.')).toBeVisible();
  });

  it('says at once that the computer is too slow, without asking again by itself', async () => {
    const explain = answers(() => Promise.reject(new ApiRequestError('This computer needs too long to search for this lesson', 504)));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    const coach = within(await screen.findByRole('region', { name: 'Experimental coach' }));
    expect(await coach.findByText(/The search took too long on this computer/)).toBeVisible();
    expect(explain.mock.calls.filter(call => call[2])).toHaveLength(1);
  });

  it('stops asking when the player closes the explanation', async () => {
    const explain = answers(() => Promise.reject(busy()));
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    vi.useFakeTimers({ shouldAdvanceTime: true });
    await reviewTool('Explain my move');
    await screen.findByRole('region', { name: 'Experimental coach' });
    const signal = explain.mock.calls.find(call => call[2])![2]!.signal;
    fireEvent.click(screen.getByRole('button', { name: 'Close' }));
    expect(signal.aborted).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(10_000));
    expect(explain.mock.calls.filter(call => call[2])).toHaveLength(1);
  });
});
