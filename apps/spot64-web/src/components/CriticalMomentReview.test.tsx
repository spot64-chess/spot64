import { describe, it, expect, vi, afterEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { CriticalMomentReview } from './CriticalMomentReview';
import { ApiClient } from '../api/client';
import type { LessonSpec } from '../api/types';

vi.mock('./CoachBoard', () => ({
  CoachBoard: ({
    disabled,
    onMove,
    orientation,
    visualizations,
  }: {
    disabled?: boolean;
    orientation?: string;
    onMove: (move: string) => void;
    visualizations?: unknown[];
  }) => (
    <button
      data-testid="submit-lesson-move"
      data-visualizations={JSON.stringify(visualizations ?? [])}
      data-orientation={orientation}
      disabled={disabled}
      onClick={() => onMove('e2e4')}
    >
      Submit move
    </button>
  ),
}));

const mockLesson: LessonSpec = {
  schema_version: '0.2.0',
  lesson_id: 'les_1',
  source: { kind: 'player_game', fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1' },
  diagnosis: { primary: 'test', secondary: [], confidence: 1, evidence_refs: [] },
  objective: { type: 'test', instruction: 'Find the best move' },
  interaction: { input: 'move', maximum_attempts: 1, accepted_moves: [], solution: [] },
  hints: [
    { level: 1, kind: 'prompt', text: 'Hint 1', squares: [], visualizations: [] },
    { level: 2, kind: 'prompt', text: 'Hint 2', squares: [], visualizations: [{ command: 'highlight_square', description: 'square', square: 'e4' }] }
  ],
  explanation: { text: "Protect your king. The engine's mating line is: Kc2 Ka2 Qa7#.", claims: [], deterministic_text: null, visualizations: [] },
  verification: { status: 'verified', engine: 'e', engine_binary_digest: 'd', nodes: 1, multipv: 1, verified_at: 'now' },
  mastery: { skill_key: 'key', delta: 0.1 }
};

afterEach(() => {
  vi.restoreAllMocks();
});

describe('CriticalMomentReview', () => {
  it.each([
    ['Find a sound move.', 'Find a better move than 2. Bc4'],
    ['Find a sound move that does not allow mate.', 'Find a better move than 2. Bc4: one that does not allow checkmate'],
    ['Find a move that keeps the best endgame result.', 'Find a better move than 2. Bc4: one that keeps the best endgame result'],
  ])('keeps the condition of the lesson “%s” in a retry', (instruction, task) => {
    render(<CriticalMomentReview lesson={{ ...mockLesson, objective: { ...mockLesson.objective, instruction } }} opportunityId="lesson-1"
      sessionId="session-1" onComplete={vi.fn()} playedMove="2. Bc4" />);
    expect(screen.getByRole('heading', { name: task })).toBeInTheDocument();
  });

  it('says when answers are not checked, and opens with the side to move at the bottom', () => {
    const blackToMove: LessonSpec = { ...mockLesson, source: { ...mockLesson.source, kind: 'player_game',
      fen: 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq e3 0 1' },
      verification: { status: 'unverified' } } as LessonSpec;
    const { rerender } = render(<CriticalMomentReview lesson={blackToMove} opportunityId="o" sessionId="s" />);
    expect(screen.getByTestId('lesson-trust')).toHaveTextContent('The answers are not checked.');
    expect(screen.getByTestId('submit-lesson-move')).toHaveAttribute('data-orientation', 'black');
    const sourceLesson: LessonSpec = { ...mockLesson, verification: { ...mockLesson.verification, status: 'source_verified' } };
    rerender(<CriticalMomentReview lesson={sourceLesson} opportunityId="o" sessionId="s" />);
    expect(screen.getByTestId('lesson-trust')).toHaveTextContent('You can replay this line, but the answers are not checked.');
    rerender(<CriticalMomentReview lesson={mockLesson} opportunityId="o" sessionId="s" />);
    expect(screen.getByTestId('lesson-trust')).toHaveTextContent('Checked by an engine.');
    expect(screen.getByTestId('submit-lesson-move')).toHaveAttribute('data-orientation', 'white');
  });

  it('shows hints in level order with their level and draws the shown level\'s commands', () => {
    const region = { command: 'highlight_region', description: 'Centre', squares: ['d4', 'e4'] };
    const lesson = { ...mockLesson, hints: [
      { level: 2, kind: 'moves', text: 'Play e4.' },
      { level: 1, kind: 'nudge', text: 'Look at the centre.', visualizations: [region] },
    ] } as LessonSpec;
    render(<CriticalMomentReview lesson={lesson} opportunityId="o" sessionId="s" />);
    fireEvent.click(screen.getByRole('button', { name: /^Hint$/ }));
    expect(screen.getByTestId('hint-0')).toHaveTextContent('Look at the centre.');
    expect(screen.queryByTestId('hint-1')).toBeNull();
    expect(JSON.parse(screen.getByTestId('submit-lesson-move').dataset.visualizations!)).toEqual([region]);
    fireEvent.click(screen.getByTestId('request-next-hint'));
    expect(screen.getByTestId('hint-1')).toHaveTextContent('Play e4.');
  });

  it('stops taking moves before it shows the answer and the explanation', async () => {
    const recordAttempt = vi.spyOn(ApiClient, 'recordLessonAttempt');
    const lesson: LessonSpec = { ...mockLesson, interaction: { ...mockLesson.interaction, maximum_attempts: 3 } };
    render(<CriticalMomentReview lesson={lesson} opportunityId="o" sessionId="s" />);
    fireEvent.click(screen.getByRole('button', { name: /^Hint$/ }));
    // Before showing the answer, the board takes moves and the explanation is hidden.
    expect(screen.getByTestId('submit-lesson-move')).toBeEnabled();
    expect(screen.queryByTestId('explanation')).toBeNull();

    fireEvent.click(screen.getByRole('button', { name: 'Show answer' }));
    expect(screen.getByTestId('explanation')).toBeVisible();
    expect(screen.getByTestId('submit-lesson-move')).toBeDisabled();
    expect(screen.queryByRole('button', { name: 'Hint' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId('submit-lesson-move'));
    expect(screen.getByTestId('submit-lesson-move')).toBeDisabled();
    await waitFor(() => expect(recordAttempt).not.toHaveBeenCalled());
  });

  it.each(['0.1.0', '0.2.0'])('reads a %s lesson without an optional explanation', schemaVersion => {
    render(
      <CriticalMomentReview
        lesson={{ ...mockLesson, schema_version: schemaVersion, hints: [], explanation: null }}
        opportunityId="opportunity-1"
        sessionId="study-1"
      />,
    );
    fireEvent.click(screen.getByRole('button', { name: 'Show answer' }));
    expect(screen.getByTestId('explanation')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Play the line' })).not.toBeInTheDocument();
  });
  it('records a rejected game lesson against the supplied study context', async () => {
    const recordAttempt = vi.spyOn(ApiClient, 'recordLessonAttempt').mockResolvedValue({
      id: 'attempt-1',
      success: false,
      grading_status: 'verified',
      profile_update_result: 'applied',
      attempts_used: 1,
      judged_by: 'engine',
      reply_uci: null,
    });
    render(
      <CriticalMomentReview
        lesson={mockLesson}
        opportunityId="opportunity-1"
        sessionId="game-study-1"
      />,
    );

    fireEvent.click(screen.getByTestId('submit-lesson-move'));

    await waitFor(() => {
      expect(recordAttempt).toHaveBeenCalledWith({
        session_id: 'game-study-1',
        lesson_id: 'opportunity-1',
        source_kind: 'persisted_opportunity',
        submitted_move: 'e2e4',
        elapsed_ms: expect.any(Number),
        hints_used: 0,
      });
    });
    expect(screen.getByText(/That is not a better move/)).toHaveTextContent(
      'That is not a better move.',
    );
    expect(screen.getByTestId('explanation')).toHaveTextContent('Protect your king.');
    expect(screen.queryByRole('button', { name: 'Hint' })).not.toBeInTheDocument();
    const submitMove = screen.getByTestId('submit-lesson-move');
    expect(submitMove).toBeDisabled();
    fireEvent.click(submitMove);
    expect(recordAttempt).toHaveBeenCalledTimes(1);
  });

  it.each([true, false])('keeps the ladder inside three attempts (final success: %s)', async (success) => {
    const drawings: LessonSpec['hints'][number]['visualizations'][] = [
      [{ command: 'highlight_square', description: 'Drawing 1', square: 'd5' }],
      [{ command: 'highlight_square', description: 'Drawing 2', square: 'd5' }],
      [{ command: 'draw_arrow', description: 'Drawing 3', origin: 'd5', target: 'c7' }],
    ];
    const lesson: LessonSpec = {
      ...mockLesson,
      interaction: { ...mockLesson.interaction, maximum_attempts: 3 },
      hints: [1, 2, 3].map((level, index) => ({
        level, kind: 'hint', text: `Ladder ${level}`, squares: [], visualizations: drawings[index],
      })),
      explanation: { text: 'Final explanation', claims: [], deterministic_text: null, visualizations: drawings[2] },
    };
    const result = { id: 'attempt', success: false, grading_status: 'verified', profile_update_result: 'applied', attempts_used: 1, judged_by: 'engine' as const, reply_uci: null };
    const record = vi.spyOn(ApiClient, 'recordLessonAttempt')
      .mockResolvedValueOnce(result).mockResolvedValueOnce({ ...result, attempts_used: 2 })
      .mockResolvedValueOnce({ ...result, success, attempts_used: 3 });
    render(<CriticalMomentReview lesson={lesson} opportunityId="opp" sessionId="study" />);
    const submit = screen.getByTestId('submit-lesson-move');
    for (let index = 0; index < 2; index += 1) {
      fireEvent.click(submit);
      await waitFor(() => expect(screen.getByTestId(`hint-${index}`)).toHaveTextContent(`Ladder ${index + 1}`));
      expect(JSON.parse(submit.getAttribute('data-visualizations')!)).toEqual(drawings[index]);
    }
    fireEvent.click(screen.getByTestId('request-next-hint'));
    expect(screen.getByTestId('hint-2')).toHaveTextContent('Ladder 3');
    expect(record).toHaveBeenCalledTimes(2);
    expect(submit).not.toBeDisabled();
    expect(JSON.parse(submit.getAttribute('data-visualizations')!)).toEqual(drawings[2]);
    fireEvent.click(submit);
    await waitFor(() => expect(submit).toBeDisabled());
    expect(record).toHaveBeenLastCalledWith(expect.objectContaining({ hints_used: 3 }));
    expect(await screen.findByTestId('explanation')).toHaveTextContent('Final explanation');
    expect(screen.queryByRole('button', { name: 'Hint' })).not.toBeInTheDocument();
  });

  it('allows hints from the restored position without recording an attempt', () => {
    const record = vi.spyOn(ApiClient, 'recordLessonAttempt');
    render(<CriticalMomentReview lesson={mockLesson} opportunityId="opp" sessionId="study" />);
    fireEvent.click(screen.getByTestId('request-next-hint'));
    expect(screen.getByTestId('hint-0')).toHaveTextContent(mockLesson.hints[0].text);
    expect(record).not.toHaveBeenCalled();
    expect(screen.getByTestId('submit-lesson-move')).not.toBeDisabled();
  });
});
