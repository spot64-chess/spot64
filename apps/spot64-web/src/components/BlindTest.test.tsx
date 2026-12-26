import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { BlindTestApi } from '../api/blindTest';
import { ApiClient } from '../api/client';
import type { BlindTestPart, BlindTestState, LessonSpec, TrainingSessionRead } from '../api/types';
import { DailyTrainingScreen } from './DailyTrainingScreen';

vi.mock('./CoachBoard', () => ({
  CoachBoard: ({ fen, disabled, orientation, onMove }: {
    fen: string; disabled?: boolean; orientation?: string; onMove?: (move: string) => void;
  }) => <button data-testid="board" data-fen={fen} data-orientation={orientation} disabled={disabled} onClick={() => onMove?.('e2e4')}>Play e4</button>,
}));

const WHITE = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const BLACK = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1';
const nothing: BlindTestState = { offer: null, rest: null, test: null };
const part: BlindTestPart = { id: 'test', kind: 'first', part: 1, parts: 5, positions: 2, answered: 0, current: { number: 0, fen: WHITE } };
const running = (values: Partial<BlindTestPart>): BlindTestState => ({ ...nothing, test: { ...part, ...values } });
const lesson: LessonSpec = {
  schema_version: '0.2.0', lesson_id: 'lesson', source: { kind: 'player_game', fen: WHITE },
  diagnosis: { primary: 'tactics.fork', secondary: [], confidence: 0.9, evidence_refs: [] },
  objective: { type: 'find_best_move', instruction: 'Find the winning tactic.' },
  interaction: { input: 'move', maximum_attempts: 3, solution: [], accepted_moves: [] }, hints: [], explanation: null,
  verification: { status: 'unverified', engine: null, engine_binary_digest: null, multipv: null, nodes: null, verified_at: null }, mastery: null,
};
const session = (lessons: LessonSpec[]): TrainingSessionRead => ({
  session_id: 'session', lessons, contexts: {}, move_choices: {}, explanation_outcomes: {}, explanation_sentences: {},
  attempts_used: Object.fromEntries(lessons.map(item => [item.lesson_id, 0])),
});
const button = (name: string) => screen.getByRole('button', { name });
const lessonShown = () => screen.findByTestId('lesson-instruction');

function train(state: BlindTestState, onNavigate = vi.fn()) {
  vi.mocked(BlindTestApi.state).mockResolvedValue(state);
  return render(<DailyTrainingScreen onNavigate={onNavigate} />);
}

beforeEach(() => {
  vi.restoreAllMocks();
  vi.spyOn(BlindTestApi, 'state');
  vi.spyOn(ApiClient, 'getTrainingSession').mockResolvedValue(session([lesson]));
  vi.spyOn(ApiClient, 'getPlayerGames').mockResolvedValue({ items: [], next_cursor: null });
});

describe('the test in Train', () => {
  it('offers the first test before a lesson, and opens the lesson when it is skipped', async () => {
    const decline = vi.spyOn(BlindTestApi, 'decline').mockResolvedValue(nothing);
    train({ ...nothing, offer: 'first' });
    expect(await screen.findByRole('heading', { name: 'Play some new positions first?' })).toHaveFocus();
    expect(screen.queryByTestId('lesson-instruction')).not.toBeInTheDocument();
    vi.mocked(BlindTestApi.state).mockResolvedValue(nothing);
    fireEvent.click(button('Skip the test'));
    expect(await lessonShown()).toBeVisible();
    expect(decline).toHaveBeenCalledOnce();
  });

  it('does not offer the first test to a player without lessons', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValue(session([]));
    train({ ...nothing, offer: 'first' });
    expect(await screen.findByTestId('no-eligible-lessons')).toBeVisible();
    expect(screen.queryByText('Play some new positions first?')).not.toBeInTheDocument();
  });

  it('plays a part without saying whether a move was right, and ends', async () => {
    vi.spyOn(BlindTestApi, 'start').mockResolvedValue(running({}));
    const answer = vi.spyOn(BlindTestApi, 'answer')
      .mockResolvedValueOnce(running({ answered: 1, current: { number: 1, fen: BLACK } }))
      .mockResolvedValueOnce(running({ answered: 2, current: null }));
    const next = vi.spyOn(BlindTestApi, 'nextPart').mockResolvedValue(running({ part: 2, current: { number: 2, fen: WHITE } }));
    train({ ...nothing, offer: 'first' });
    fireEvent.click(await screen.findByRole('button', { name: 'Start the test' }));
    expect(await screen.findByText('Position 1 of 2')).toBeVisible();
    fireEvent.click(button('Play e4'));
    expect(await screen.findByText('Position 2 of 2')).toBeVisible();
    expect(answer).toHaveBeenCalledWith('test', { number: 0, move: 'e2e4' });
    expect(screen.getByRole('heading', { name: 'It’s your move.' })).toHaveFocus();
    expect(screen.getByTestId('board')).toHaveAttribute('data-orientation', 'black');
    expect(document.body).not.toHaveTextContent(/correct|wrong|good move|missed/i);
    fireEvent.click(button('Play e4'));
    expect(await screen.findByRole('heading', { name: 'Part 1 is done' })).toHaveFocus();
    fireEvent.click(button('Next part'));
    expect(await screen.findByText('Part 2 of up to 5')).toBeVisible();
    expect(next).toHaveBeenCalledWith('test');

    vi.spyOn(BlindTestApi, 'stop').mockResolvedValue(nothing);
    fireEvent.click(screen.getByText('How this works'));
    fireEvent.click(button('Stop the test'));
    expect(await screen.findByRole('heading', { name: 'That was the first test' })).toBeVisible();
    vi.mocked(BlindTestApi.state).mockResolvedValue(nothing);
    fireEvent.click(button('Go to your lessons'));
    expect(await lessonShown()).toBeVisible();
  });

  it('shows the next position when only the reply was lost, and never sends the move twice', async () => {
    const answer = vi.spyOn(BlindTestApi, 'answer').mockRejectedValue(new Error('Lost'));
    train(running({}));
    fireEvent.click(await screen.findByRole('button', { name: 'Play e4' }));
    // The move did not reach Spot64: the same position stays, with a notice.
    expect(await screen.findByRole('alert')).toHaveTextContent('Couldn\'t save your move');
    expect(screen.getByText('Position 1 of 2')).toBeVisible();
    vi.mocked(BlindTestApi.state).mockResolvedValue(running({ answered: 1, current: { number: 1, fen: BLACK } }));
    await waitFor(() => expect(button('Play e4')).toBeEnabled());
    fireEvent.click(button('Play e4'));
    expect(await screen.findByText('Position 2 of 2')).toBeVisible();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(answer).toHaveBeenCalledTimes(2);
  });

  it('proposes a rest, then names the resting ideas beside the lesson and can end it', async () => {
    const rest = { agreed: false, ideas: [{ code: 'fork', name: 'Knight fork' }], until: '2027-01-14T12:00:00Z', lessons_return: null };
    const agreed: BlindTestState = { ...nothing, rest: { ...rest, agreed: true, lessons_return: '2027-01-10T12:00:00Z' } };
    vi.spyOn(BlindTestApi, 'rest').mockResolvedValue(agreed);
    train({ ...nothing, offer: 'rest', rest });
    const proposal = await screen.findByText(/would pause until/);
    expect(proposal).toHaveTextContent(/: Knight fork\.$/);
    expect(proposal.querySelector('time')).toHaveAttribute('datetime', rest.until);
    vi.mocked(BlindTestApi.state).mockResolvedValue(agreed);
    fireEvent.click(button('Rest them'));
    expect(await lessonShown()).toBeVisible();
    fireEvent.click(screen.getByText('Resting ideas'));
    expect([...screen.getByText(/come back earlier/).querySelectorAll('time')].map(day => day.dateTime))
      .toEqual([rest.until, agreed.rest!.lessons_return]);
    const decline = vi.spyOn(BlindTestApi, 'decline').mockResolvedValue(nothing);
    vi.mocked(BlindTestApi.state).mockResolvedValue(nothing);
    fireEvent.click(button('End the rest'));
    await waitFor(() => expect(screen.queryByText('Resting ideas')).not.toBeInTheDocument());
    expect(decline).toHaveBeenCalledOnce();
  });

  it('leads from the second test to its result', async () => {
    vi.spyOn(BlindTestApi, 'answer').mockResolvedValue(nothing);
    const navigate = vi.fn();
    train(running({ kind: 'second', answered: 1 }), navigate);
    fireEvent.click(await screen.findByRole('button', { name: 'Play e4' }));
    fireEvent.click(await screen.findByRole('link', { name: 'See the result' }));
    expect(navigate).toHaveBeenCalledWith('/profile#tests');
  });
});
