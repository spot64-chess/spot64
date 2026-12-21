import { act, render, screen, waitFor, fireEvent } from '@testing-library/react';
import { vi, describe, beforeEach, afterEach, it, expect } from 'vitest';
import { DailyTrainingScreen } from './DailyTrainingScreen';
import { ApiClient, LessonAttemptLimitError } from '../api/client';
import type * as ApiModule from '../api/client';
import type { LessonAttemptRead, LessonSpec, TrainingSessionRead } from '../api/types';

vi.mock('../api/client', async importOriginal => ({
  ...(await importOriginal<typeof ApiModule>()),
  ApiClient: {
    getTrainingSession: vi.fn(),
    recordLessonAttempt: vi.fn(),
  }
}));

vi.mock('./CoachBoard', () => ({
  CoachBoard: ({
    fen,
    disabled,
    onMove,
    visualizations,
    orientation,
    lastMove,
    statusLabel,
  }: {
    fen: string;
    disabled: boolean;
    onMove: (move: string) => void;
    visualizations?: unknown[];
    orientation?: 'white' | 'black';
    lastMove?: string;
    statusLabel?: string;
  }) => (
    <button
      data-testid="submit-daily-move"
      data-fen={fen}
      data-last-move={lastMove ?? ''}
      data-status={statusLabel ?? ''}
      data-visualizations={JSON.stringify(visualizations ?? [])}
      data-orientation={orientation ?? 'white'}
      disabled={disabled}
      onClick={() => onMove('e2e4')}
    >
      Submit move
    </button>
  ),
}));

const emptyExplanationEvidence: Pick<TrainingSessionRead, 'explanation_sentences' | 'explanation_outcomes'> = {
  explanation_sentences: {},
  explanation_outcomes: {},
};

const explanation = (
  text: string,
  overrides: Partial<NonNullable<LessonSpec['explanation']>> = {},
): NonNullable<LessonSpec['explanation']> => ({
  text, deterministic_text: null, claims: [], visualizations: [], ...overrides,
});

const lessonHint = (level: number, kind: string, text: string): LessonSpec['hints'][number] => ({
  level, kind, text, squares: [], visualizations: [],
});

const mockLesson: LessonSpec = {
  schema_version: '0.2.0',
  lesson_id: 'lesson-1',
  source: {
    kind: 'player_game',
    fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
  },
  diagnosis: {
    primary: 'tactics.fork',
    secondary: [],
    confidence: 0.9,
    evidence_refs: []
  },
  objective: {
    type: 'find_best_move',
    instruction: 'Find the winning tactic.'
  },
  interaction: { input: 'move', maximum_attempts: 3, solution: [], accepted_moves: [] },
  hints: [],
  explanation: null,
  verification: {
    status: 'unverified', engine: null, engine_binary_digest: null, multipv: null, nodes: null, verified_at: null,
  },
  mastery: null,
};

describe('DailyTrainingScreen', () => {
  beforeEach(() => {
    const mockSession = [
      mockLesson,
      {
        ...mockLesson,
        lesson_id: 'lesson-2',
        objective: { type: 'find_best_move', instruction: 'Find the next move.' }
      }
    ];
    vi.spyOn(ApiClient, 'getTrainingSession').mockResolvedValue({
      ...emptyExplanationEvidence,
      session_id: 'session-1',
      contexts: {}, move_choices: {},
      attempts_used: { 'lesson-1': 0, 'lesson-2': 0 },
      lessons: mockSession,
    });
  });

  afterEach(() => {
    // Reset implementations too, so an unused one-off response cannot leak into the next test.
    vi.resetAllMocks();
  });

  it.each([
    [true, 'Correct. The endgame tables show this keeps the best result.'],
    [false, 'The endgame tables show another move keeps a better result.'],
  ])('explains exact grades when success is %s', async (success, wording) => {
    vi.spyOn(ApiClient, 'recordLessonAttempt').mockResolvedValue({
      id: 'exact-attempt', attempts_used: 1, success, grading_status: 'verified',
      profile_update_result: 'applied', judged_by: 'exact', reply_uci: null,
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByTestId('submit-daily-move'));
    expect(await screen.findByTestId('lesson-feedback')).toHaveTextContent(wording);
  });

  it('shows loading indicator initially', () => {
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    expect(screen.getByTestId('loading-indicator')).toBeInTheDocument();
  });

  it('shows evidence only after the answer and restores the learner’s position and result', async () => {
    const text = 'd4 claims the centre.';
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      session_id: 'session-1', contexts: {}, move_choices: {}, attempts_used: { 'lesson-1': 0, 'lesson-2': 0 },
      lessons: [{ ...mockLesson, explanation: explanation(text) }, { ...mockLesson, lesson_id: 'lesson-2' }],
      explanation_sentences: { 'lesson-1': [{
        text, kind: 'line', detail: 'd4', origin_fen: mockLesson.source.fen, moves: ['d2d4'], squares: [], premises: [],
      }] },
      explanation_outcomes: { 'lesson-1': { kind: 'not_attempted', model: null, reason: null } },
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'evidence-attempt', success: true, attempts_used: 1,
      grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    const board = await screen.findByTestId('submit-daily-move');
    expect(screen.queryByRole('button', { name: 'Show evidence' })).not.toBeInTheDocument();
    fireEvent.click(board);
    const show = await screen.findByRole('button', { name: 'Show evidence' });
    const answer = board.getAttribute('data-fen');
    expect(board).toHaveAttribute('data-last-move', 'e2e4');

    show.focus();
    fireEvent.click(show);
    expect(show).toHaveFocus();
    expect(board).toHaveAttribute('data-fen', mockLesson.source.fen);
    fireEvent.click(screen.getByRole('button', { name: 'Next move' }));
    expect(board).toHaveAttribute('data-last-move', 'd2d4');
    expect(board).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'Return to lesson' }));
    expect(show).toHaveFocus();
    expect(board).toHaveAttribute('data-fen', answer);
    expect(board).toHaveAttribute('data-last-move', 'e2e4');
    expect(screen.getByTestId('lesson-feedback')).toHaveTextContent('Correct.');
    expect(screen.getByText('1 of 3 tries used')).toBeVisible();
    expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);

    fireEvent.click(show);
    fireEvent.click(screen.getByTestId('next-lesson-button'));
    expect(screen.queryByRole('group', { name: 'Example: Lesson evidence' })).not.toBeInTheDocument();
    expect(screen.getByRole('status', { name: 'Lesson progress' })).toHaveTextContent('Lesson 2 of 2');
    expect(screen.getByTestId('submit-daily-move')).toHaveAttribute('data-fen', mockLesson.source.fen);
  });

  it('renders lesson and advances progress', async () => {
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);

    // Wait for the lesson to load
    await waitFor(() => {
      expect(screen.getByTestId('lesson-instruction')).toBeInTheDocument();
    });

    // We start at index 0, total 2
    expect(screen.getByText('Find the winning tactic.')).toBeInTheDocument();
    expect(screen.getByRole('status', { name: 'Lesson progress' })).toHaveTextContent('Lesson 1 of 2');

    // Click next
    fireEvent.click(screen.getByTestId('next-lesson-button'));

    // Now at index 1
    expect(screen.getByText('Find the next move.')).toBeInTheDocument();
    expect(screen.getByRole('status', { name: 'Lesson progress' })).toHaveTextContent('Lesson 2 of 2');
    expect(screen.getByRole('heading', { name: 'Train' })).toHaveFocus();
    
    // Click next again to finish
    fireEvent.click(screen.getByTestId('next-lesson-button'));
    expect(screen.getByRole('heading', { name: 'Train' })).toHaveFocus();

    expect(screen.getByTestId('session-complete')).toBeInTheDocument();
  });

  it('orients each lesson to its solver, including Black', async () => {
    vi.spyOn(ApiClient, 'getTrainingSession').mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'orientation-session',
      contexts: {}, move_choices: {},
      attempts_used: { 'lesson-1': 0, 'white-lesson': 0 },
      lessons: [
        { ...mockLesson, source: { ...mockLesson.source, fen: mockLesson.source.fen.replace(' w ', ' b ') } },
        { ...mockLesson, lesson_id: 'white-lesson' },
      ],
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    expect(await screen.findByTestId('submit-daily-move')).toHaveAttribute('data-orientation', 'black');
    fireEvent.click(screen.getByTestId('next-lesson-button'));
    expect(screen.getByTestId('submit-daily-move')).toHaveAttribute('data-orientation', 'white');
  });

  it('shows an explicit no-eligible-lessons state', async () => {
    vi.spyOn(ApiClient, 'getTrainingSession').mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'session-empty',
      contexts: {}, move_choices: {},
      attempts_used: {},
      lessons: [],
    });

    render(<DailyTrainingScreen onNavigate={vi.fn()} />);

    expect(await screen.findByTestId('no-eligible-lessons')).toHaveTextContent(
      'Spot64 makes lessons from the mistakes in your reviewed games.'
    );
  });

  it('records a catalog transfer lesson as a transfer measurement', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'transfer-session',
      contexts: {}, move_choices: {},
      attempts_used: { 'aab0f1be-b070-4c0c-bfe2-49d8cdb68bef': 0 },
      lessons: [{
        ...mockLesson,
        lesson_id: 'aab0f1be-b070-4c0c-bfe2-49d8cdb68bef',
        verification: {
          ...mockLesson.verification,
          engine: 'transfer_catalog',
        },
      }],
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'transfer-attempt',
      attempts_used: 1,
      success: true,
      grading_status: 'verified',
      profile_update_result: 'not_applicable', judged_by: null, reply_uci: null,
    });

    render(<DailyTrainingScreen onNavigate={vi.fn()} />);

    fireEvent.click(await screen.findByTestId('submit-daily-move'));

    await waitFor(() => {
      expect(ApiClient.recordLessonAttempt).toHaveBeenCalledWith(
        expect.objectContaining({ source_kind: 'transfer_measurement' }),
      );
    });
  });
  it('says a catalog transfer lesson is not checked by an engine', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'transfer-trust-session',
      contexts: {}, move_choices: {},
      attempts_used: { 'transfer-lesson': 0 },
      lessons: [{
        ...mockLesson,
        lesson_id: 'transfer-lesson',
        // The server sends catalog transfer lessons like this: no engine checked them.
        verification: { ...mockLesson.verification, status: 'unverified', engine: 'transfer_catalog' },
      }],
    });

    render(<DailyTrainingScreen onNavigate={vi.fn()} />);

    const trust = await screen.findByTestId('lesson-trust');
    expect(trust).toHaveAttribute('data-status', 'unverified');
    expect(trust).toHaveTextContent('Not checked. These answers are not verified.');
    expect(trust).not.toHaveTextContent('Checked by an engine.');
  });

  it('reveals hints only after a rejected attempt and records their use', async () => {
    const hintedLesson: LessonSpec = {
      ...mockLesson,
      interaction: {
        input: 'click',
        maximum_attempts: 3,
        solution: [], accepted_moves: [],
      },
      hints: [lessonHint(1, 'prompt', 'Control the centre.')],
    };
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'session-hinted',
      contexts: {}, move_choices: {},
      attempts_used: { 'lesson-1': 0 },
      lessons: [hintedLesson],
    });
    vi.mocked(ApiClient.recordLessonAttempt)
      .mockResolvedValueOnce({
        id: 'attempt-1',
        attempts_used: 1,
        success: false,
        grading_status: 'verified',
        profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
      })
      .mockResolvedValueOnce({
        id: 'attempt-2',
        attempts_used: 2,
        success: false,
        grading_status: 'verified',
        profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
      });

    render(<DailyTrainingScreen onNavigate={vi.fn()} />);

    expect(await screen.findByTestId('lesson-instruction')).toBeInTheDocument();
    expect(screen.queryByTestId('lesson-hint')).not.toBeInTheDocument();
    const submitMove = screen.getByTestId('submit-daily-move');
    fireEvent.click(submitMove);
    await waitFor(() => expect(screen.getByTestId('lesson-hint')).toHaveTextContent('Control the centre.'));
    expect(ApiClient.recordLessonAttempt).toHaveBeenLastCalledWith(
      expect.objectContaining({ hints_used: 0 }),
    );
    expect(submitMove).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    fireEvent.click(submitMove);
    await waitFor(() => expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(2));
    expect(ApiClient.recordLessonAttempt).toHaveBeenLastCalledWith(
      expect.objectContaining({ hints_used: 1 }),
    );
    expect(screen.getByTestId('lesson-feedback')).toHaveTextContent('is not one of the good moves here.');
  });

  it('disables a lesson after its maximum recorded attempts', async () => {
    const limitedLesson: LessonSpec = {
      ...mockLesson,
      interaction: {
        input: 'click',
        maximum_attempts: 1,
        solution: [], accepted_moves: [],
      },
    };
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'session-limited',
      contexts: {}, move_choices: {},
      attempts_used: { 'lesson-1': 0 },
      lessons: [limitedLesson],
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'attempt-1',
      attempts_used: 1,
      success: false,
      grading_status: 'verified',
      profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);

    const submitMove = await screen.findByTestId('submit-daily-move');
    fireEvent.click(submitMove);

    await waitFor(() => {
      expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);
    });
    expect(submitMove).toBeDisabled();
    expect(screen.getByTestId('lesson-feedback')).toHaveTextContent(
      'is not one of the good moves here.',
    );
    fireEvent.click(submitMove);
    expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);
  });

  it('shows Correct for a non-best accepted move and sends it for server grading', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'session-sound',
      contexts: {}, move_choices: {},
      attempts_used: { 'lesson-1': 0 },
      lessons: [{
        ...mockLesson,
        interaction: {
          input: 'move',
          maximum_attempts: 3,
          solution: [], accepted_moves: [
            { san: 'd4', lan: 'd2d4', reason: 'Best engine evaluation' },
            { san: 'e4', lan: 'e2e4', reason: 'Within soundness tolerance' },
          ],
        },
      }],
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'attempt-sound',
      attempts_used: 1,
      success: true,
      grading_status: 'verified',
      profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
    });

    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    const submitMove = await screen.findByTestId('submit-daily-move');
    fireEvent.click(submitMove);

    expect(await screen.findByTestId('lesson-feedback')).toHaveTextContent('Correct.');
    expect(ApiClient.recordLessonAttempt).toHaveBeenCalledWith(expect.objectContaining({
      session_id: 'session-sound',
      source_kind: 'persisted_opportunity',
      submitted_move: 'e2e4',
    }));
    expect(submitMove).toBeDisabled();
  });

  it.each([true, false])('draws all three hints and the final explanation (last success: %s)', async (success) => {
    const visualizations: LessonSpec['hints'][number]['visualizations'][] = [
      [{ command: 'highlight_square', description: 'Step 1', square: 'e2' }],
      [{ command: 'highlight_square', description: 'Step 2', square: 'e2' }],
      [{ command: 'draw_arrow', description: 'Step 3', origin: 'e2', target: 'e4' }],
    ];
    const lesson: LessonSpec = {
      ...mockLesson,
      interaction: { input: 'move', maximum_attempts: 3, solution: [], accepted_moves: [] },
      hints: visualizations.map((drawings, index) => ({
        ...lessonHint(index + 1, 'hint', `Hint ${index + 1}`), visualizations: drawings,
      })),
      explanation: explanation('Final explanation', { visualizations: visualizations[2] }),
    };
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'ladder-session', lessons: [lesson],
      contexts: {}, move_choices: {},
      attempts_used: { 'lesson-1': 0 },
    });
    const result: LessonAttemptRead = { id: 'attempt', attempts_used: 1, success: false, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null };
    vi.mocked(ApiClient.recordLessonAttempt)
      .mockResolvedValueOnce(result).mockResolvedValueOnce({ ...result, attempts_used: 2 })
      .mockResolvedValueOnce({ ...result, attempts_used: 3, success });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    const submit = await screen.findByTestId('submit-daily-move');
    for (let index = 0; index < 2; index += 1) {
      fireEvent.click(submit);
      await waitFor(() => expect(screen.getByTestId('lesson-hint')).toHaveTextContent(`Hint ${index + 1}`));
      expect(JSON.parse(submit.getAttribute('data-visualizations')!)).toEqual([
        { command: 'highlight_square', squares: ['e2', 'e4'], description: 'Your move: e4' },
      ]);
      fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
      expect(JSON.parse(submit.getAttribute('data-visualizations')!)).toEqual(visualizations[index]);
    }
    fireEvent.click(screen.getByTestId('request-hint-button'));
    expect(screen.getByTestId('lesson-hint')).toHaveTextContent('Hint 3');
    expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(2);
    expect(JSON.parse(submit.getAttribute('data-visualizations')!)).toEqual(visualizations[2]);
    expect(submit).not.toBeDisabled();
    fireEvent.click(submit);
    await screen.findByTestId('lesson-explanation');
    expect(ApiClient.recordLessonAttempt).toHaveBeenLastCalledWith(expect.objectContaining({ hints_used: 3 }));
    expect(submit).toBeDisabled();
    expect(screen.getByTestId('lesson-explanation')).toHaveTextContent('Final explanation');
    if (success) {
      // A solved lesson shows the move on the board first; the explanation's marks are one click away.
      expect(JSON.parse(submit.getAttribute('data-visualizations')!)).toEqual([]);
      fireEvent.click(screen.getByRole('button', { name: 'Show the engine’s idea' }));
    }
    expect(JSON.parse(submit.getAttribute('data-visualizations')!)).toEqual(visualizations[2]);
  });

  it('shows each lesson\'s trust label and its hints by level', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      contexts: {}, move_choices: {},
      attempts_used: { 'lesson-1': 0, 'imported': 0 },
      session_id: 'levels', lessons: [{
        ...mockLesson, verification: { ...mockLesson.verification, status: 'verified', engine: 'stockfish' },
        hints: [lessonHint(3, 'moves', 'Play e4.'), lessonHint(1, 'nudge', 'Look at the centre.')],
      }, { ...mockLesson, lesson_id: 'imported', verification: { ...mockLesson.verification, status: 'source_verified' } }],
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    const hint = await screen.findByTestId('request-hint-button');
    expect(screen.getByTestId('lesson-trust')).toHaveTextContent('Checked by an engine.');
    fireEvent.click(hint);
    expect(screen.getByTestId('lesson-hint')).toHaveTextContent('Hint 1: Look at the centre.');
    fireEvent.click(hint);
    expect(screen.getByTestId('lesson-hint')).toHaveTextContent('Hint 3: Play e4.');
    fireEvent.click(screen.getByTestId('next-lesson-button'));
    expect(screen.getByTestId('lesson-trust')).toHaveTextContent('Line from the source. Only its legality is checked; no engine judged it.');
  });

  it('lets a player request the entire ladder before attempting a move', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      contexts: {}, move_choices: {},
      attempts_used: { 'lesson-1': 0 },
      session_id: 'manual-ladder', lessons: [{
        ...mockLesson,
        interaction: { input: 'move', maximum_attempts: 3, solution: [], accepted_moves: [] },
        hints: [1, 2, 3].map(level => lessonHint(level, 'hint', `Manual ${level}`)),
      }],
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    const hint = await screen.findByTestId('request-hint-button');
    for (let level = 1; level <= 3; level += 1) fireEvent.click(hint);
    expect(screen.getByTestId('lesson-hint')).toHaveTextContent('Manual 3');
    expect(hint).toBeDisabled();
    expect(ApiClient.recordLessonAttempt).not.toHaveBeenCalled();
    expect(screen.getByTestId('submit-daily-move')).not.toBeDisabled();
  });
  it('keeps the game move hidden until a drill is answered, and a wrong answer ends the drill with labels', async () => {
    const lesson: LessonSpec = {
      ...mockLesson,
      interaction: { input: 'move', maximum_attempts: 3, solution: [], accepted_moves: [{ san: 'e4', lan: null, reason: null }] },
    };
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValue({
      ...emptyExplanationEvidence,
      session_id: 'choice-session',
      lessons: [lesson],
      attempts_used: { [lesson.lesson_id]: 0 },
      contexts: { [lesson.lesson_id]: { game_id: 'game-1', ply: 1, played_san: 'd4', opponent: 'Sparring Bot' } },
      move_choices: {
        [lesson.lesson_id]: [{ uci: 'd2d4', san: 'd4' }, { uci: 'e2e4', san: 'e4' }],
      },
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'wrong-choice', attempts_used: 1, success: false,
      grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    await screen.findByRole('heading', { name: 'Train' });
    fireEvent.click(screen.getByRole('button', { name: 'Safe or blunder' }));
    await screen.findByText('One of these is the move you played. Choose the good one.');
    expect(screen.getByTestId('lesson-context')).toHaveTextContent('From your game against Sparring Bot, move 1.');
    expect(screen.getByTestId('lesson-context')).not.toHaveTextContent('d4');
    expect(screen.queryByRole('link', { name: 'Open the game' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'd4' })).toBeInTheDocument();
    expect(screen.getByTestId('submit-daily-move')).toBeDisabled();

    fireEvent.click(screen.getByRole('button', { name: 'd4' }));
    expect(await screen.findByTestId('lesson-feedback')).toHaveTextContent('d4 is the move from your game.');
    expect(screen.getByRole('button', { name: /^d4\W+Your game move$/ })).toBeDisabled();
    expect(screen.getByRole('button', { name: /^e4\W+The good move$/ })).toBeDisabled();
    expect(screen.getByTestId('lesson-context')).toHaveTextContent('You played 1. d4.');
    expect(screen.getByTestId('lesson-explanation')).toBeInTheDocument();
    expect(screen.queryByTestId('lesson-hint')).not.toBeInTheDocument();
    expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);
  });

  it('does not replace the chosen drill mode with a late previous session', async () => {
    const first = Promise.withResolvers<TrainingSessionRead>();
    vi.mocked(ApiClient.getTrainingSession)
      .mockReturnValueOnce(first.promise)
      .mockResolvedValueOnce({ ...emptyExplanationEvidence, session_id: 'empty-drill', lessons: [], contexts: {}, move_choices: {}, attempts_used: {} });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Safe or blunder' }));
    await screen.findByRole('heading', { name: 'No safe-or-blunder drills yet' });
    await act(async () => {
      first.resolve({ ...emptyExplanationEvidence, session_id: 'late-review', lessons: [mockLesson], contexts: {}, move_choices: {}, attempts_used: { 'lesson-1': 0 } });
    });
    expect(screen.getByRole('heading', { name: 'No safe-or-blunder drills yet' })).toBeInTheDocument();
    expect(screen.queryByTestId('lesson-board')).not.toBeInTheDocument();
  });

  it('does not make a lesson playable when the server omits its usage count', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'missing-usage', lessons: [mockLesson], contexts: {}, move_choices: {}, attempts_used: {},
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);

    expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't load your training.");
    expect(screen.queryByTestId('submit-daily-move')).not.toBeInTheDocument();
    expect(ApiClient.recordLessonAttempt).not.toHaveBeenCalled();
  });

  it.each(['review', 'safe_or_blunder'] as const)(
    'finishes the last wrong attempt after two prior attempts and preserves exhaustion across modes (%s)',
    async mode => {
      const lesson: LessonSpec = {
        ...mockLesson,
        explanation: explanation('The central pawn move is sound.', {
          claims: [{ text: 'The central pawn move is sound.', evidence_ref: 'line-1', disclosure_level: 1, certainty: 'observed', line: ['e2e4', 'e7e5', 'g1f3'] }],
        }),
      };
      const session: TrainingSessionRead = {
        ...emptyExplanationEvidence,
        session_id: 'last-attempt-session',
        lessons: [lesson],
        attempts_used: { [lesson.lesson_id]: 2 },
        contexts: {}, move_choices: {
          [lesson.lesson_id]: [{ uci: 'd2d4', san: 'd4' }, { uci: 'e2e4', san: 'e4' }],
        },
      };
      vi.mocked(ApiClient.getTrainingSession).mockResolvedValue(session);
      vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
        id: 'last-wrong-attempt', attempts_used: 3, success: false,
        grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
      });
      render(<DailyTrainingScreen onNavigate={vi.fn()} />);
      await screen.findByRole('heading', { name: 'Train' });
      if (mode === 'safe_or_blunder') {
        fireEvent.click(screen.getByRole('button', { name: 'Safe or blunder' }));
        await screen.findByText('One of these is the move you played. Choose the good one.');
      }
      const submit = mode === 'review'
        ? screen.getByTestId('submit-daily-move')
        : screen.getByRole('button', { name: 'd4' });
      expect(submit).toBeEnabled();
      fireEvent.click(submit);

      expect(await screen.findByTestId('lesson-explanation')).toHaveTextContent('The central pawn move is sound.');
      expect(screen.getByText('Evidence unavailable')).toBeVisible();
      expect(screen.queryByRole('button', { name: 'Show evidence' })).not.toBeInTheDocument();
      expect(screen.getByTestId('lesson-feedback')).toHaveTextContent(
        mode === 'review' ? 'is not one of the good moves here.' : 'd4 is the move from your game.',
      );
      expect(submit).toBeDisabled();
      if (mode === 'safe_or_blunder') expect(screen.getByRole('button', { name: 'e4' })).toBeDisabled();
      fireEvent.click(submit);
      expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);

      vi.mocked(ApiClient.getTrainingSession).mockResolvedValue({
        ...session, session_id: 'continued-session', attempts_used: { [lesson.lesson_id]: 3 },
      });
      fireEvent.click(screen.getByRole('button', { name: mode === 'review' ? 'Safe or blunder' : 'Find a move' }));
      await screen.findByText(mode === 'review' ? 'One of these is the move you played. Choose the good one.' : 'Find the winning tactic.');
      expect(screen.getByTestId('lesson-explanation')).toHaveTextContent('The central pawn move is sound.');
      expect(screen.queryByTestId('lesson-feedback')).not.toBeInTheDocument();
      expect(screen.getByTestId('submit-daily-move')).toBeDisabled();
      if (mode === 'review') {
        expect(screen.getByRole('button', { name: 'd4' })).toBeDisabled();
        expect(screen.getByRole('button', { name: 'e4' })).toBeDisabled();
      }
      expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);
    },
  );

  it('preserves the next lesson’s existing exhausted budget when advancing', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'per-lesson-usage',
      lessons: [
        mockLesson,
        {
          ...mockLesson, lesson_id: 'already-used',
          objective: { type: 'find_best_move', instruction: 'Review the already-used lesson.' },
          explanation: explanation('This lesson already used its three attempts.'),
        },
      ],
      attempts_used: { [mockLesson.lesson_id]: 0, 'already-used': 3 },
      contexts: {}, move_choices: {},
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    expect(await screen.findByTestId('submit-daily-move')).toBeEnabled();
    fireEvent.click(screen.getByTestId('next-lesson-button'));

    expect(screen.getByTestId('lesson-instruction')).toHaveTextContent('Review the already-used lesson.');
    expect(screen.getByTestId('submit-daily-move')).toBeDisabled();
    expect(screen.getByTestId('lesson-explanation')).toHaveTextContent('This lesson already used its three attempts.');
    expect(ApiClient.recordLessonAttempt).not.toHaveBeenCalled();
  });

  it('uses the successful POST count when other attempts consumed the remaining budget', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'concurrent-usage', lessons: [mockLesson],
      attempts_used: { [mockLesson.lesson_id]: 0 }, contexts: {}, move_choices: {},
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'third-server-attempt', attempts_used: 3, success: false,
      grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByTestId('submit-daily-move'));

    await screen.findByTestId('lesson-explanation');
    expect(screen.getByTestId('submit-daily-move')).toBeDisabled();
    expect(screen.getByTestId('lesson-feedback')).toHaveTextContent('is not one of the good moves here.');
    fireEvent.click(screen.getByTestId('submit-daily-move'));
    expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);
  });

  it.each(['review', 'safe_or_blunder'] as const)(
    'reveals the explanation and locks choices after an authoritative server limit conflict (%s)',
    async mode => {
      const lesson: LessonSpec = {
        ...mockLesson,
        explanation: explanation('The server has exhausted this lesson.'),
      };
      vi.mocked(ApiClient.getTrainingSession).mockResolvedValue({
        ...emptyExplanationEvidence,
        session_id: 'limit-conflict-session', lessons: [lesson],
        attempts_used: { [lesson.lesson_id]: 2 },
        contexts: {}, move_choices: {
          [lesson.lesson_id]: [{ uci: 'd2d4', san: 'd4' }, { uci: 'e2e4', san: 'e4' }],
        },
      });
      vi.mocked(ApiClient.recordLessonAttempt).mockRejectedValueOnce(new LessonAttemptLimitError(4));
      render(<DailyTrainingScreen onNavigate={vi.fn()} />);
      await screen.findByRole('heading', { name: 'Train' });
      if (mode === 'safe_or_blunder') {
        fireEvent.click(screen.getByRole('button', { name: 'Safe or blunder' }));
        await screen.findByText('One of these is the move you played. Choose the good one.');
      }
      const submit = mode === 'review'
        ? screen.getByTestId('submit-daily-move')
        : screen.getByRole('button', { name: 'd4' });
      fireEvent.click(submit);

      expect(await screen.findByTestId('lesson-explanation')).toHaveTextContent('The server has exhausted this lesson.');
      expect(screen.getByTestId('lesson-feedback')).toHaveTextContent(
        'All 4 tries are used. Read the explanation before you go on.',
      );
      expect(submit).toBeDisabled();
      expect(screen.queryByTestId('request-hint-button')).not.toBeInTheDocument();
      expect(screen.getByTestId('next-lesson-button')).toBeEnabled();
      if (mode === 'safe_or_blunder') expect(screen.getByRole('button', { name: 'e4' })).toBeDisabled();
      fireEvent.click(submit);
      expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);
      // The server recorded nothing: tries used elsewhere (another tab) are not this session's miss.
      fireEvent.click(screen.getByTestId('next-lesson-button'));
      expect(screen.getByTestId('session-complete')).toHaveTextContent('1 lesson had no tries left.');
      expect(screen.getByTestId('session-complete')).not.toHaveTextContent('missed');
    },
  );

  it.each([
    { mode: 'review', outcome: 'success' },
    { mode: 'safe_or_blunder', outcome: 'success' },
    { mode: 'safe_or_blunder', outcome: 'failure' },
    { mode: 'safe_or_blunder', outcome: 'error' },
  ] as const)(
    'prevents advancing during a pending $mode submission and keeps its $outcome out of the next lesson',
    async ({ mode, outcome }) => {
      const pending = Promise.withResolvers<LessonAttemptRead>();
      const firstLesson: LessonSpec = {
        ...mockLesson,
        hints: [lessonHint(1, 'hint', 'Only the first lesson hint.')],
        explanation: explanation('Only the first lesson explanation.'),
      };
      const secondLesson: LessonSpec = {
        ...mockLesson, lesson_id: 'second-lesson',
        objective: { type: 'find_best_move', instruction: 'Second lesson remains independent.' },
      };
      vi.mocked(ApiClient.getTrainingSession).mockResolvedValue({
        ...emptyExplanationEvidence,
        session_id: 'pending-session', lessons: [firstLesson, secondLesson],
        attempts_used: { [firstLesson.lesson_id]: 0, [secondLesson.lesson_id]: 2 },
        contexts: {}, move_choices: {
          [firstLesson.lesson_id]: [{ uci: 'd2d4', san: 'd4' }, { uci: 'e2e4', san: 'e4' }],
          [secondLesson.lesson_id]: [{ uci: 'b1c3', san: 'Nc3' }, { uci: 'g1f3', san: 'Nf3' }],
        },
      });
      vi.mocked(ApiClient.recordLessonAttempt).mockReturnValueOnce(pending.promise);
      render(<DailyTrainingScreen onNavigate={vi.fn()} />);
      await screen.findByRole('heading', { name: 'Train' });
      if (mode === 'safe_or_blunder') {
        fireEvent.click(screen.getByRole('button', { name: 'Safe or blunder' }));
        await screen.findByText('One of these is the move you played. Choose the good one.');
      }
      const submit = mode === 'review'
        ? screen.getByTestId('submit-daily-move')
        : screen.getByRole('button', { name: 'd4' });
      const next = screen.getByTestId('next-lesson-button');
      act(() => {
        fireEvent.click(submit);
        fireEvent.click(next);
      });

      expect(screen.getByRole('status', { name: 'Lesson progress' })).toHaveTextContent('Lesson 1 of 2');
      expect(next).toBeDisabled();
      expect(submit).toBeDisabled();
      fireEvent.click(next);
      expect(screen.getByRole('status', { name: 'Lesson progress' })).toHaveTextContent('Lesson 1 of 2');
      expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);

      await act(async () => {
        if (outcome === 'error') pending.reject(new Error('Attempt transport failed'));
        else pending.resolve({
          id: 'first-lesson-attempt', attempts_used: 3, success: outcome === 'success',
          grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
        });
      });
      expect(screen.getByTestId('lesson-feedback')).toHaveTextContent(
        outcome === 'success' ? 'Correct' : outcome === 'failure' ? 'd4 is the move from your game.' : "Couldn't save this try.",
      );
      // A finished lesson offers its next step beside the feedback, in place of Skip.
      const after = screen.getByTestId('next-lesson-button');
      expect(after).toHaveTextContent(outcome === 'error' ? 'Skip this lesson' : 'Next lesson');
      expect(after).toBeEnabled();
      fireEvent.click(after);

      expect(screen.getByRole('status', { name: 'Lesson progress' })).toHaveTextContent('Lesson 2 of 2');
      expect(screen.queryByTestId('lesson-feedback')).not.toBeInTheDocument();
      expect(screen.queryByTestId('lesson-hint')).not.toBeInTheDocument();
      expect(screen.queryByTestId('lesson-explanation')).not.toBeInTheDocument();
      if (mode === 'review') {
        expect(screen.getByTestId('lesson-instruction')).toHaveTextContent('Second lesson remains independent.');
        expect(screen.getByTestId('submit-daily-move')).toBeEnabled();
      } else {
        expect(screen.getByRole('button', { name: 'Nc3' })).toBeEnabled();
        expect(screen.getByRole('button', { name: 'Nf3' })).toBeEnabled();
      }
      expect(ApiClient.recordLessonAttempt).toHaveBeenCalledTimes(1);
    },
  );

  it('says which game and move a lesson comes from, with a link to that move', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'context-session', lessons: [mockLesson], move_choices: {},
      attempts_used: { 'lesson-1': 0 },
      contexts: { 'lesson-1': { game_id: 'game-7', ply: 27, played_san: 'b5', opponent: 'Sparring Bot' } },
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    expect(await screen.findByTestId('lesson-context')).toHaveTextContent('From your game against Sparring Bot, move 14. You played 14. b5.');
    expect(screen.getByRole('link', { name: 'Open the game' })).toHaveAttribute('href', '/games/game-7/analysis?ply=27');
    expect(screen.getByTestId('lesson-instruction')).toHaveTextContent('Find a better move than b5.');
  });

  it('keeps a wrong move on the board until Try again and brings the feedback into view', async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'held-session', lessons: [mockLesson], move_choices: {}, contexts: {}, attempts_used: { 'lesson-1': 0 },
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'wrong', attempts_used: 1, success: false, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    const board = await screen.findByTestId('submit-daily-move');
    fireEvent.click(board);
    expect(await screen.findByTestId('lesson-feedback')).toHaveTextContent('e4 is not one of the good moves here.');
    expect(board).toHaveAttribute('data-fen', 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1');
    expect(board).toHaveAttribute('data-last-move', 'e2e4');
    expect(board).toHaveAttribute('data-status', 'Your move e4 is shown.');
    expect(board).toBeDisabled();
    // The scroll runs in an effect after the feedback is drawn, so wait for it.
    await waitFor(() => expect(scroll).toHaveBeenCalledWith({ block: 'nearest' }));
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(board).toHaveAttribute('data-fen', mockLesson.source.fen);
    expect(board).toBeEnabled();
    expect(screen.queryByTestId('lesson-feedback')).not.toBeInTheDocument();
  });

  it('plays an accepted move and the engine reply on the board', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'reply-session', lessons: [mockLesson], move_choices: {}, contexts: {}, attempts_used: { 'lesson-1': 0 },
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'right', attempts_used: 1, success: true, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: 'e7e5',
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    const board = await screen.findByTestId('submit-daily-move');
    fireEvent.click(board);
    expect(await screen.findByTestId('lesson-feedback')).toHaveTextContent('Correct.');
    expect(board).toHaveAttribute('data-fen', 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2');
    expect(board).toHaveAttribute('data-last-move', 'e7e5');
    expect(board).toHaveAttribute('data-status', 'You played e4. The best reply is e5.');
    fireEvent.click(screen.getByRole('button', { name: 'Show the engine’s idea' }));
    expect(board).toHaveAttribute('data-fen', mockLesson.source.fen);
    expect(screen.getByRole('button', { name: 'Show your move' })).toBeInTheDocument();
  });

  it('keeps the last wrong move one click away after the explanation opens', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'last-try', lessons: [mockLesson], move_choices: {}, contexts: {}, attempts_used: { 'lesson-1': 2 },
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'last', attempts_used: 3, success: false, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    const board = await screen.findByTestId('submit-daily-move');
    fireEvent.click(board);
    expect(await screen.findByTestId('lesson-feedback')).toHaveTextContent('That was your last try');
    expect(board).toHaveAttribute('data-fen', mockLesson.source.fen);
    fireEvent.click(screen.getByRole('button', { name: 'Show your move' }));
    expect(board).toHaveAttribute('data-fen', 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1');
    expect(board).toHaveAttribute('data-last-move', 'e2e4');
    expect(board).toHaveAttribute('data-status', 'Your move e4 is shown.');
    expect(screen.getByRole('button', { name: 'Show the engine’s idea' })).toBeInTheDocument();
  });

  it('does not count a lesson that arrived with no tries left as missed', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'spent', lessons: [mockLesson], move_choices: {}, contexts: {}, attempts_used: { 'lesson-1': 3 },
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Finish session' }));
    expect(screen.getByTestId('session-complete')).toHaveTextContent('1 lesson had no tries left.');
    expect(screen.getByTestId('session-complete')).not.toHaveTextContent('missed');
  });

  it('gives a replayed game move a plain task when its game cannot be named', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValueOnce({
      ...emptyExplanationEvidence,
      session_id: 'legacy', move_choices: {}, contexts: {}, attempts_used: { 'lesson-1': 0 },
      lessons: [{ ...mockLesson, objective: { type: 'exact_replay', instruction: 'Find a sound move.' } }],
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    expect(await screen.findByTestId('lesson-instruction')).toHaveTextContent('Find a good move.');
  });

  it('counts solved, missed and skipped lessons at the end and offers another session', async () => {
    const lessons = ['solved', 'missed', 'skipped'].map(lesson_id => ({ ...mockLesson, lesson_id }));
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValue({
      ...emptyExplanationEvidence,
      session_id: 'summary-session', lessons, move_choices: {}, contexts: {},
      attempts_used: { solved: 0, missed: 2, skipped: 0 },
    });
    vi.mocked(ApiClient.recordLessonAttempt)
      .mockResolvedValueOnce({ id: 'a', attempts_used: 1, success: true, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null })
      .mockResolvedValueOnce({ id: 'b', attempts_used: 3, success: false, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByTestId('submit-daily-move'));
    fireEvent.click(await screen.findByRole('button', { name: 'Next lesson' }));
    fireEvent.click(screen.getByTestId('submit-daily-move'));
    fireEvent.click(await screen.findByRole('button', { name: 'Next lesson' }));
    expect(screen.getByText('A skipped lesson comes back in a later session.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Skip this lesson' }));
    expect(screen.getByTestId('session-complete')).toHaveTextContent('You solved 1, missed 1 and skipped 1 of 3 lessons.');
    expect(screen.getByRole('link', { name: 'Puzzles' })).toHaveAttribute('href', '/puzzles');
    fireEvent.click(screen.getByRole('button', { name: 'Start another session' }));
    expect(await screen.findByTestId('lesson-instruction')).toBeInTheDocument();
    expect(ApiClient.getTrainingSession).toHaveBeenCalledTimes(2);
  });

  it('names your game move and the good move after a drill is answered', async () => {
    vi.mocked(ApiClient.getTrainingSession).mockResolvedValue({
      ...emptyExplanationEvidence,
      session_id: 'drill-labels', lessons: [mockLesson], attempts_used: { 'lesson-1': 0 },
      move_choices: { 'lesson-1': [{ uci: 'd2d4', san: 'd4' }, { uci: 'e2e4', san: 'e4' }] },
      contexts: { 'lesson-1': { game_id: 'game-1', ply: 1, played_san: 'd4', opponent: 'Sparring Bot' } },
    });
    vi.mocked(ApiClient.recordLessonAttempt).mockResolvedValueOnce({
      id: 'drill', attempts_used: 1, success: true, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: null,
    });
    render(<DailyTrainingScreen onNavigate={vi.fn()} />);
    await screen.findByTestId('lesson-instruction');
    fireEvent.click(screen.getByRole('button', { name: 'Safe or blunder' }));
    fireEvent.click(await screen.findByRole('button', { name: 'e4' }));
    expect(await screen.findByRole('button', { name: /^e4\W+The good move$/ })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: /^d4\W+Your game move$/ })).toHaveAttribute('aria-pressed', 'false');
    expect(screen.queryByTestId('request-hint-button')).not.toBeInTheDocument();
  });
});
