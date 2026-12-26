import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, ApiRequestError } from '../api/client';
import type { ReviewComparisonRead } from '../api/types';
import { saveExperimentalCoach } from '../experimentalCoach';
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
  return { ...reviewComparison(source_fen), lesson: [
    { kind: 'line', text: 'After Bc4, the opponent gets a knight in the centre (c6).', detail: 'Bc4 Nc6', origin_fen: source_fen, moves: ['f1c4', 'b8c6'], squares: [], premises: [] },
    { kind: 'fact', text: 'Cost: 0.8 pawns.', detail: 'Nf3 +0.5, Bc4 -0.3; 300,000 positions searched for each', origin_fen: source_fen, moves: [], squares: [], premises: [] },
  ] };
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
    expect(coach.getByText('After Bc4, the opponent gets a knight in the centre (c6).')).toBeVisible();
    expect(screen.getByText('The bishop aims at f7.')).toBeVisible();
    // The moves behind the sentence show on the review board.
    fireEvent.click(coach.getAllByRole('button', { name: 'Show on the board' })[0]);
    expect(coach.getByText('Bc4 Nc6')).toBeVisible();
    expect(coach.getByRole('group', { name: 'Example: Evidence: Experimental coach' })).toBeVisible();
  });

  it('leaves the plain lines when it has nothing to add', async () => {
    answers(() => Promise.resolve({ ...lesson, lesson: [] }));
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
    expect(await coach.findByText('Cost: 0.8 pawns.')).toBeVisible();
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
