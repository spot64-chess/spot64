import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Chess } from 'chess.js';
import { PuzzlesScreen } from './PuzzlesScreen';
import { ApiClient, PuzzleConflictError } from '../api/client';
import type { BoardCommand, PuzzleDailyRead, PuzzleMoveExplanationRead, PuzzleOpeningRead, PuzzleRunRead, PuzzleStartRead, Visualization } from '../api/types';
import type * as ClientModule from '../api/client';
import type * as PuzzleImportModule from './PuzzleImport';
import { VisualizationDescriptions } from './BoardVisualizations';

import { reviewLesson } from './review.test-fixtures';
const board = vi.hoisted(() => ({ props: null as null | {
  fen: string; orientation: string; disabled: boolean; resetAfterAttempt: boolean;
  pgn?: string; selectedPly?: number; lastMove?: string; statusLabel?: string; positionLabel?: string;
  visualizations?: Visualization[];
  onMove: (move: string) => void | Promise<void>;
  onSelectedPlyChange?: (ply: number) => void;
} }));
vi.mock('./CoachBoard', () => ({ CoachBoard: (props: NonNullable<typeof board.props> & { testId: string }) => {
  board.props = props;
  const game = new Chess(props.fen);
  if (props.pgn) game.loadPgn(props.pgn);
  const history = game.history({ verbose: true });
  const fen = props.selectedPly === undefined ? game.fen()
    : history[props.selectedPly - 1]?.after ?? history[0]?.before ?? props.fen;
  return <div data-testid={props.testId} data-fen={fen} data-orientation={props.orientation} data-disabled={String(props.disabled)}>
    <VisualizationDescriptions fen={fen} visualizations={props.visualizations ?? []} />
    {props.positionLabel && <p role="status">{props.positionLabel}</p>}
  </div>;
} }));
const puzzleImport = vi.hoisted(() => ({ desktop: false }));
vi.mock('./PuzzleImport', async importOriginal => ({ ...await importOriginal<typeof PuzzleImportModule>(),
  usePuzzleImport: () => puzzleImport.desktop ? { desktop: true, state: { status: 'idle' } } : null,
  PuzzleLibraryControls: () => <button>Get puzzles</button> }));
vi.mock('../api/client', async importOriginal => {
  const actual = await importOriginal<typeof ClientModule>();
  return { ...actual, ApiClient: { ...actual.ApiClient,
    startPuzzleRun: vi.fn(), getPuzzleRun: vi.fn(), submitPuzzleMove: vi.fn(),
    getPuzzleOpening: vi.fn(),
    revealPuzzleHint: vi.fn(), abandonPuzzleRun: vi.fn(),
    getPuzzleModes: vi.fn(), getPuzzleMistakes: vi.fn(), startPuzzleMistake: vi.fn(),
    getPuzzleReview: vi.fn(), explainPuzzleMove: vi.fn(),
  } };
});

// This is the post-setup position (1. e4). No future continuation is sent to the client.
const SETUP = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1';
const REPLY = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2';
const FINISH = 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3';
const streak = { current: 0, best: 0, reset_reason: null };
const daily: PuzzleDailyRead = {
  utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
  overdue_count: 4, total: 10, completed: 0, remaining: 10,
  actual_mix: { due: 4, weak: 5, exploration: 1 }, message: 'Your stable UTC daily set.',
};
function run(overrides: Partial<PuzzleRunRead> = {}): PuzzleRunRead {
  return { run_id: 'run-1', puzzle_id: 'puzzle-1', fen: SETUP, setup: 'e2e4', played_moves: [],
    cursor: 0, revision: 0, wrong_attempts: 0, maximum_wrong_attempts: 3,
    state: 'active', hint_step: 0, hints: [], selection_reason: 'weak', widening: '400', rated: true, daily, mode: 'daily', theme: null, streak, ...overrides };
}
function afterMove(fen: string, move: string): string {
  const game = new Chess(fen);
  game.move(move);
  return game.fen();
}
function deferred<T>() {
  return Promise.withResolvers<T>();
}
async function mount(value = run()) {
  vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'ready', run: value, message: '', daily: value.daily, streak });
  const view = render(<PuzzlesScreen onNavigate={vi.fn()} />);
  await screen.findByTestId('puzzle-board');
  return view;
}
async function move(uci = 'e7e5') {
  await act(async () => { await board.props!.onMove(uci); });
}
function expectBoard(fen: string, disabled = false) {
  expect(screen.getByTestId('puzzle-board')).toHaveAttribute('data-fen', fen);
  expect(board.props?.disabled).toBe(disabled);
}
beforeEach(() => {
  vi.resetAllMocks(); board.props = null; puzzleImport.desktop = false;
  vi.mocked(ApiClient.getPuzzleModes).mockResolvedValue({ themes: ['fork', 'pin'], streak });
});
afterEach(cleanup);

describe('PuzzlesScreen server-authoritative practice', () => {
  it('points a browser without puzzles to the desktop app, with no command or empty practice controls', async () => {
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null,
      status: 'empty', run: null, message: '', daily, streak,
    });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    expect(await screen.findByRole('link', { name: 'Get the desktop app' })).toHaveAttribute('href', 'https://github.com/spot64-chess/spot64/releases/latest');
    expect(screen.queryByText(/spot64-cli/)).toBeNull();
    expect(screen.queryByRole('region', { name: 'Puzzle workspace' })).not.toBeInTheDocument();
    expect(screen.getByRole('radio', { name: 'Daily' })).toBeChecked();
    expect(screen.queryByRole('button', { name: 'Start daily' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Check for puzzles' })).not.toBeInTheDocument();
  });
  it('keeps mistakes from your games reachable without a puzzle library', async () => {
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'empty', run: null, message: '', daily, streak });
    vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValue({ items: [], offset: 0, limit: 10, has_more: false,
      excluded: { no_review_schedule: 0, retired: 0, untrusted: 0, resting: 0, exhausted: 0 }, skill_names: {} });
    const navigate = vi.fn();
    render(<PuzzlesScreen onNavigate={navigate} />);
    fireEvent.click(await screen.findByRole('radio', { name: 'Your mistakes' }));
    const review = await screen.findByRole('link', { name: 'Review a game' });
    expect(review).toHaveAttribute('href', '/games');
    // The app opens Review in place; the browser does not load the address.
    expect(fireEvent.click(review)).toBe(false);
    expect(navigate).toHaveBeenCalledWith('/games');
    expect(screen.getByRole('radio', { name: 'Your mistakes' })).toBeChecked();
    expect(screen.queryByRole('button', { name: 'More mistakes' })).not.toBeInTheDocument();
    expect(screen.queryByText('Mistakes not shown')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', { name: 'Daily' }));
    expect(screen.getByRole('link', { name: 'Get the desktop app' })).toBeVisible();
  });
  it('keeps Your mistakes reachable in the desktop app without a puzzle library', async () => {
    puzzleImport.desktop = true;
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'empty', run: null, message: '', daily, streak });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    expect(await screen.findByRole('button', { name: 'Get puzzles' })).toBeEnabled();
    expect(screen.getByRole('radio', { name: 'Your mistakes' })).toBeEnabled();
    expect(screen.queryByRole('link', { name: 'Get the desktop app' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Check for puzzles' })).not.toBeInTheDocument();
  });
  it('shows the preview without recording anything, then starts and grades the first move once', async () => {
    const initial = run();
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({
      status: 'ready', run: null, preview: { puzzle_id: initial.puzzle_id, fen: SETUP, setup: initial.setup }, message: '', daily, streak,
    });
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue({ status: 'ready', run: initial, message: '', daily, streak });
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ fen: REPLY, cursor: 2, revision: 1, played_moves: ['e7e5', 'g1f3'] }));
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    await screen.findByTestId('puzzle-board');
    expectBoard(SETUP);
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
    expect(ApiClient.submitPuzzleMove).not.toHaveBeenCalled();
    await move();
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledExactlyOnceWith({ mode: 'daily', expected_puzzle_id: initial.puzzle_id });
    expect(ApiClient.submitPuzzleMove).toHaveBeenCalledExactlyOnceWith(initial.run_id, { expected_cursor: 0, expected_revision: 0, move: 'e7e5' });
    expectBoard(REPLY);
  });
  it('opens on today’s puzzle after a visit to another mode, without starting a run', async () => {
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ status: 'idle', run: null, preview: null, message: '', daily, streak });
    const first = render(<PuzzlesScreen onNavigate={vi.fn()} />);
    const choose = await screen.findByRole('radio', { name: 'Streak' });
    await waitFor(() => expect(choose).toBeEnabled());
    fireEvent.click(choose);
    expect(await screen.findByText(`Streak: ${streak.current} · Best: ${streak.best}`)).toBeVisible();
    first.unmount();
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    expect(await screen.findByRole('radio', { name: 'Daily' })).toBeChecked();
    expect(ApiClient.getPuzzleOpening).toHaveBeenLastCalledWith(true);
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });
  it('leads back to today’s puzzle when the library has no themes', async () => {
    vi.mocked(ApiClient.getPuzzleModes).mockResolvedValue({ themes: [], streak });
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ status: 'idle', run: null, preview: null, message: '', daily, streak });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    const themes = await screen.findByRole('radio', { name: 'Themes' });
    await waitFor(() => expect(themes).toBeEnabled());
    fireEvent.click(themes);
    expect(await screen.findByText('These puzzles have no themes.')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Open today’s puzzle' }));
    await waitFor(() => expect(screen.getByRole('radio', { name: 'Daily' })).toBeChecked());
  });
  it('shows the solution only after giving up the previewed puzzle', async () => {
    const initial = run();
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({
      status: 'ready', run: null, preview: { puzzle_id: initial.puzzle_id, fen: SETUP, setup: initial.setup }, message: '', daily, streak,
    });
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue({ status: 'ready', run: initial, message: '', daily, streak });
    vi.mocked(ApiClient.abandonPuzzleRun).mockResolvedValue(run({ state: 'abandoned', revision: 1 }));
    vi.mocked(ApiClient.getPuzzleReview).mockResolvedValue({
      run_id: initial.run_id, initial_fen: SETUP, solution: ['e7e5', 'g1f3', 'b8c6'],
    });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Show solution' }));
    expect(await screen.findByRole('region', { name: 'Solution' })).toBeVisible();
    expect(ApiClient.abandonPuzzleRun).toHaveBeenCalledExactlyOnceWith(initial.run_id, { expected_cursor: 0, expected_revision: 0 });
    expect(ApiClient.getPuzzleReview).toHaveBeenCalledExactlyOnceWith(initial.run_id);
    expect(ApiClient.submitPuzzleMove).not.toHaveBeenCalled();
  });
  it('shows the error and a retry when the first puzzle fails to load', async () => {
    vi.mocked(ApiClient.getPuzzleOpening).mockRejectedValue(new Error('Puzzle service unavailable'));
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Puzzle service unavailable');
    expect(screen.getByRole('status', { name: 'Puzzle progress' })).toBeEmptyDOMElement();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeEnabled();
  });
  it('still shows the solve streak from the practice modes when the daily set fails to load', async () => {
    vi.mocked(ApiClient.getPuzzleModes).mockResolvedValue({ themes: ['fork'], streak: { current: 0, best: 5, reset_reason: 'hint' } });
    vi.mocked(ApiClient.getPuzzleOpening).mockRejectedValue(new Error('Puzzle service unavailable'));
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Puzzle service unavailable');
    fireEvent.click(screen.getByRole('radio', { name: 'Streak' }));
    expect(await screen.findByText('Streak: 0 · Best: 5')).toBeVisible();
  });
  it('resumes the post-setup position with solver orientation and no leaked future line', async () => {
    await mount();
    expect(ApiClient.getPuzzleOpening).toHaveBeenCalledWith(true);
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
    expectBoard(SETUP);
    expect(board.props?.orientation).toBe('black');
    const workspace = screen.getByRole('region', { name: 'Puzzle workspace' });
    expect(within(workspace).getByTestId('puzzle-board')).toBeVisible();
    expect(within(workspace).getByRole('region', { name: 'Current puzzle' })).toContainElement(screen.getByRole('button', { name: 'Hint' }));
    expect(screen.queryByText(/^(rating gained|mastery improved)/i)).not.toBeInTheDocument();
  });

  it('does not reset the total wrong budget when a correct move advances the turn', async () => {
    await mount(run({ wrong_attempts: 2, revision: 4 }));
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValueOnce(run({
      fen: REPLY, cursor: 2, revision: 5, wrong_attempts: 2, played_moves: ['e7e5', 'g1f3'],
    })).mockResolvedValueOnce(run({
      fen: REPLY, cursor: 2, revision: 6, wrong_attempts: 3, played_moves: ['e7e5', 'g1f3'], state: 'failed',
    }));
    await move();
    expect(screen.getByText('Last try.')).toBeInTheDocument();
    expect(screen.getByRole('status', { name: 'Puzzle progress' }))
      .toHaveTextContent('Black played e7 to e5. White played g1 to f3.');
    await move('a7a6');
    expectBoard(afterMove(REPLY, 'a7a6'), true);
    expect(screen.getByRole('button', { name: 'Practise again' })).toBeEnabled();
    expect(ApiClient.submitPuzzleMove).toHaveBeenLastCalledWith('run-1', {
      expected_cursor: 2, expected_revision: 5, move: 'a7a6',
    });
  });

  it.each(['hint', 'abandon'] as const)('serializes %s requests and reconciles their conflicts without retrying', async action => {
    const pending = deferred<PuzzleRunRead>();
    const method = action === 'hint' ? ApiClient.revealPuzzleHint : ApiClient.abandonPuzzleRun;
    vi.mocked(method).mockReturnValueOnce(pending.promise);
    await mount();
    fireEvent.click(screen.getByText('How this works'));
    const label = action === 'hint' ? 'Hint' : 'Give up';
    fireEvent.click(screen.getByRole('button', { name: label }));
    expectBoard(SETUP, true);
    expect(screen.getByRole('button', { name: 'Hint' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Give up' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: label }));
    expect(method).toHaveBeenCalledTimes(1);
    const current = run({ revision: 9, wrong_attempts: 1 });
    await act(async () => pending.reject(new PuzzleConflictError('Server state changed', current)));
    await waitFor(() => expectBoard(SETUP));
    expect(method).toHaveBeenCalledTimes(1);
    expect(screen.getByRole('alert')).toHaveTextContent('Check the board and try again.');
    expect(ApiClient.submitPuzzleMove).not.toHaveBeenCalled();
  });

  it('renders the automatic opponent reply and uses the returned cursor/revision for the next move', async () => {
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValueOnce(run({ fen: REPLY, cursor: 2, revision: 1, played_moves: ['e7e5', 'g1f3'] }))
      .mockResolvedValueOnce(run({ fen: FINISH, cursor: 3, revision: 2, state: 'solved', played_moves: ['e7e5', 'g1f3', 'b8c6'] }));
    await mount();
    await move();
    expectBoard(REPLY);
    expect(board.props?.orientation).toBe('black');
    await move('b8c6');
    expect(ApiClient.submitPuzzleMove).toHaveBeenNthCalledWith(2, 'run-1', { expected_cursor: 2, expected_revision: 1, move: 'b8c6' });
    expectBoard(FINISH, true);
    expect(board.props?.orientation).toBe('black');
    expect(screen.getByRole('heading', { name: 'Puzzle solved' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Next puzzle' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Review solution' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'Practise again' })).not.toBeInTheDocument();
  });

  it('holds mistaken moves until retry and exhausts the three-attempt scored budget', async () => {
    for (let wrong = 1; wrong <= 3; wrong++) {
      vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValueOnce(run({ wrong_attempts: wrong, revision: wrong, state: wrong === 3 ? 'failed' : 'active' }));
    }
    await mount();
    for (let wrong = 1; wrong <= 3; wrong++) {
      await move('a7a6');
      expect(ApiClient.submitPuzzleMove).toHaveBeenNthCalledWith(wrong, 'run-1', { expected_cursor: 0, expected_revision: wrong - 1, move: 'a7a6' });
      expectBoard(afterMove(SETUP, 'a7a6'), true);
      expect(screen.getByRole('region', { name: 'Move feedback' })).toHaveTextContent('a6');
      if (wrong < 3) {
        expect(screen.queryByText('Last try.') !== null).toBe(wrong === 2);
        fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
        expectBoard(SETUP);
      }
    }
    expect(screen.getByRole('button', { name: 'Practise again' })).toBeEnabled();
    vi.mocked(ApiClient.getPuzzleReview).mockResolvedValue({
      run_id: 'run-1', initial_fen: SETUP, solution: ['e7e5', 'g1f3', 'b8c6'],
    });
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    await waitFor(() => expectBoard(SETUP));
    expect(ApiClient.submitPuzzleMove).toHaveBeenCalledTimes(3);
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue({ status: 'ready', run: run({ run_id: 'run-2' }), message: '', daily, streak });
    fireEvent.click(screen.getByRole('button', { name: 'Next puzzle' }));
    await waitFor(() => expect(ApiClient.startPuzzleRun).toHaveBeenCalledTimes(1));
    await waitFor(() => expectBoard(SETUP));
  });

  it('reveals persisted hints in order, retains earlier hints, and resets hint level on the next turn', async () => {
    const first = { step: 1 as const, text: 'Inspect the central pawns.', visualizations: [] };
    const second = { step: 2 as const, text: 'Consider a pawn advance.', motif: 'center', piece: 'pawn', square: 'e7', targets: ['e5'], visualizations: [] };
    const third = { step: 3 as const, fen: SETUP, candidates: [{ number: 1, move: 'e7e5', san: 'e5', line: ['e7e5', 'g1f3'], reasons: [], fallback: false, visualizations: [] }], visualizations: [] };
    const hints = [first, second, third];
    for (let step = 1; step <= 3; step++) vi.mocked(ApiClient.revealPuzzleHint).mockResolvedValueOnce(run({ hint_step: step, revision: step, hints: hints.slice(0, step) }));
    const view = await mount();
    for (let step = 1; step <= 3; step++) {
      fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
      await waitFor(() => expect(ApiClient.revealPuzzleHint).toHaveBeenNthCalledWith(step, 'run-1', { expected_cursor: 0, expected_revision: step - 1, step }));
      await waitFor(() => expect(screen.getByText(first.text)).toBeInTheDocument());
      await waitFor(() => expect(board.props?.disabled).toBe(false));
    }
    expect(screen.getByText(second.text)).toBeInTheDocument();
    const hintButton = screen.queryByRole('button', { name: 'Hint' });
    if (hintButton) expect(hintButton).toBeDisabled();
    view.unmount();
    await mount(run({ hint_step: 3, revision: 3, hints }));
    expect(screen.getByText(first.text)).toBeInTheDocument();
    expect(screen.getByText(second.text)).toBeInTheDocument();
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ fen: REPLY, cursor: 2, revision: 4, played_moves: ['e7e5', 'g1f3'] }));
    await move();
    expect(screen.queryByText(first.text)).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Hint' })).toBeEnabled();
  });

  it('keeps hint-three source annotations free of engine-quality claims', async () => {
    const visualizations: BoardCommand[] = [{ command: 'draw_arrow', description: 'Source continuation: e5.', origin: 'e7', target: 'e5' }];
    await mount(run({ hint_step: 3, hints: [{
      step: 3, fen: SETUP,
      candidates: [{ number: 1, move: 'e7e5', san: 'e5', line: ['e7e5', 'g1f3'], reasons: [], fallback: false, visualizations }],
      visualizations,
    }] }));
    const annotations = screen.getByRole('list', { name: 'Board annotations' });
    expect(annotations).toHaveTextContent('Source continuation: e5.');
    expect(annotations).not.toHaveTextContent(/best|engine.quality/i);
    expect(screen.getByText('e5 Nf3')).not.toBeVisible();
    fireEvent.click(screen.getByText('Show solution line'));
    expect(screen.getByText('e5 Nf3')).toBeVisible();
    expect(screen.getByText('This is the move from the original game.')).toBeInTheDocument();
    fireEvent.click(screen.getByText('How this works'));
    expect(screen.getByText(/Only Daily puzzles you have not played before count towards your rating/)).toBeVisible();
  });

  it('disables Next puzzle while requesting another run and does not double-start', async () => {
    await mount(run({ state: 'failed', wrong_attempts: 3 }));
    const pending = deferred<PuzzleStartRead>();
    vi.mocked(ApiClient.startPuzzleRun).mockReturnValueOnce(pending.promise);
    fireEvent.click(screen.getByRole('button', { name: 'Next puzzle' }));
    expect(screen.getByRole('button', { name: 'Next puzzle' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Next puzzle' }));
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledTimes(1);
    await act(async () => pending.resolve({ status: 'ready', run: run({ run_id: 'run-2' }), message: '', daily, streak }));
    expectBoard(SETUP);
  });

  it('abandons without reporting a solved puzzle or recording a fabricated success', async () => {
    vi.mocked(ApiClient.abandonPuzzleRun).mockResolvedValue(run({ state: 'abandoned', revision: 1 }));
    await mount();
    fireEvent.click(screen.getByText('How this works'));
    fireEvent.click(screen.getByRole('button', { name: 'Give up' }));
    await screen.findByRole('heading', { name: 'You gave up' });
    expectBoard(SETUP, true);
    expect(ApiClient.abandonPuzzleRun).toHaveBeenCalledWith('run-1', { expected_cursor: 0, expected_revision: 0 });
    expect(screen.getByRole('status', { name: 'Puzzle progress' })).not.toHaveTextContent(/puzzle solved|puzzle failed/i);
    expect(ApiClient.submitPuzzleMove).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Next puzzle' })).toBeEnabled();
  });

  it.each(['conflict', 'refresh'] as const)('clears a held attempt when a %s advances the same run', async source => {
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValueOnce(run({ wrong_attempts: 1, revision: 1 }));
    await mount();
    await move('a7a6');
    expectBoard(afterMove(SETUP, 'a7a6'), true);
    const current = run({ fen: REPLY, cursor: 2, revision: 7, wrong_attempts: 1, played_moves: ['e7e5', 'g1f3'] });
    vi.mocked(ApiClient.revealPuzzleHint).mockRejectedValueOnce(source === 'conflict'
      ? new PuzzleConflictError('Run advanced in another tab', current) : new Error('Connection interrupted'));
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    if (source === 'refresh') {
      vi.mocked(ApiClient.getPuzzleRun).mockResolvedValueOnce(current);
      fireEvent.click(await screen.findByRole('button', { name: 'Retry' }));
    }
    await waitFor(() => expectBoard(REPLY));
    expect(screen.queryByRole('button', { name: 'Explain this move' })).not.toBeInTheDocument();
    expect(ApiClient.explainPuzzleMove).not.toHaveBeenCalled();
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValueOnce({ ...current, fen: FINISH, cursor: 3,
      revision: 8, state: 'solved', played_moves: ['e7e5', 'g1f3', 'b8c6'] });
    await move('b8c6');
    expectBoard(FINISH, true);
    expect(ApiClient.submitPuzzleMove).toHaveBeenLastCalledWith('run-1', { expected_cursor: 2, expected_revision: 7, move: 'b8c6' });
  });

  it('discards an in-flight explanation when the same run advances to another cursor', async () => {
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValueOnce(run({ wrong_attempts: 1, revision: 1 }));
    await mount();
    await move('a7a6');
    const response = deferred<PuzzleMoveExplanationRead>();
    vi.mocked(ApiClient.explainPuzzleMove).mockReturnValueOnce(response.promise);
    fireEvent.click(screen.getByRole('button', { name: 'Explain this move' }));
    const current = run({ fen: REPLY, cursor: 2, revision: 7, wrong_attempts: 1, played_moves: ['e7e5', 'g1f3'] });
    vi.mocked(ApiClient.revealPuzzleHint).mockRejectedValueOnce(new PuzzleConflictError('Run advanced in another tab', current));
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await waitFor(() => expectBoard(REPLY, true));
    await act(async () => response.resolve({
      run: run({ revision: 2, wrong_attempts: 1, hint_step: 3 }), move: 'a7a6', fen_before: SETUP,
      fen_after: afterMove(SETUP, 'a7a6'), verdict: 'alternative', summary: 'Earlier position analysis.',
      reply_line: ['g1f3'], visualizations: [],
    }));
    expectBoard(REPLY);
    expect(screen.queryByRole('button', { name: 'Explain this move' })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Move explanation' })).not.toBeInTheDocument();
    expect(ApiClient.explainPuzzleMove).toHaveBeenCalledTimes(1);
    expect(ApiClient.submitPuzzleMove).toHaveBeenCalledTimes(1);
  });

  it('reconciles a 409 without replaying the mutation', async () => {
    const current = run({ fen: REPLY, cursor: 2, revision: 7, played_moves: ['e7e5', 'g1f3'] });
    vi.mocked(ApiClient.submitPuzzleMove).mockRejectedValueOnce(new PuzzleConflictError('Run changed in another tab', current));
    await mount();
    await move();
    expectBoard(REPLY);
    expect(ApiClient.submitPuzzleMove).toHaveBeenCalledTimes(1);
    vi.mocked(ApiClient.revealPuzzleHint).mockResolvedValue({ ...current, revision: 8, hint_step: 1, hints: [{ step: 1, text: 'Look at development.', visualizations: [] }] });
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await waitFor(() => expect(ApiClient.revealPuzzleHint).toHaveBeenCalledWith('run-1', { expected_cursor: 2, expected_revision: 7, step: 1 }));
  });

  it('blocks duplicate moves and other mutations while pending, then recovers without counting transport failure', async () => {
    const pending = deferred<PuzzleRunRead>();
    vi.mocked(ApiClient.submitPuzzleMove).mockReturnValueOnce(pending.promise);
    await mount();
    let submission!: void | Promise<void>;
    act(() => { submission = board.props!.onMove('e7e5'); });
    expectBoard(SETUP, true);
    expect(screen.getByRole('button', { name: 'Hint' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Show solution' })).toBeDisabled();
    await act(async () => { await board.props!.onMove('a7a6'); });
    expect(ApiClient.submitPuzzleMove).toHaveBeenCalledTimes(1);
    await act(async () => { pending.reject(new Error('Connection interrupted')); await submission; });
    expectBoard(SETUP, true);
    expect(screen.getByRole('alert')).toHaveTextContent(/Connection interrupted|retry|try again/i);
    vi.mocked(ApiClient.getPuzzleRun).mockResolvedValue(run());
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await waitFor(() => expectBoard(SETUP));
    expect(ApiClient.getPuzzleRun).toHaveBeenCalledWith('run-1');
    expect(ApiClient.submitPuzzleMove).toHaveBeenCalledTimes(1);
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ wrong_attempts: 1, revision: 1 }));
    await move('a7a6');
    expect(ApiClient.submitPuzzleMove).toHaveBeenLastCalledWith('run-1', { expected_cursor: 0, expected_revision: 0, move: 'a7a6' });
  });

  it('disables initial loading, exposes retry on start failure, and resumes server state on remount', async () => {
    const pending = deferred<PuzzleOpeningRead>();
    vi.mocked(ApiClient.getPuzzleOpening).mockReturnValueOnce(pending.promise);
    const view = render(<PuzzlesScreen onNavigate={vi.fn()} />);
    expect(screen.queryByTestId('puzzle-board')).not.toBeInTheDocument();
    for (const button of screen.queryAllByRole('button')) expect(button).toBeDisabled();
    await act(async () => pending.reject(new Error('Cannot start puzzle')));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Cannot start puzzle|retry|try again/i);
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'ready', run: run({ fen: REPLY, cursor: 2, revision: 5, wrong_attempts: 1, played_moves: ['e7e5', 'g1f3'] }), message: '', daily, streak });
    fireEvent.click(screen.getByRole('button', { name: /retry|try again/i }));
    await screen.findByTestId('puzzle-board');
    expectBoard(REPLY);
    view.unmount();
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    await screen.findByTestId('puzzle-board');
    expectBoard(REPLY);
    expect(ApiClient.submitPuzzleMove).not.toHaveBeenCalled();
  });

  it.each(['empty', 'exhausted'] as const)('shows a recovery action for an %s library without starting a board', async status => {
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status, run: null, message: `Server says ${status}.`, daily, streak });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    const announcement = screen.getByRole('status', { name: 'Puzzle progress' });
    expect(announcement).toBeEmptyDOMElement();
    const message = status === 'empty' ? 'No puzzles yet.' : 'No new puzzles here.';
    await waitFor(() => expect(announcement).toHaveTextContent(message));
    expect(screen.queryByText(`Server says ${status}.`)).not.toBeInTheDocument();
    expect(within(screen.getByRole('region', { name: 'Puzzle controls' })).getByText(message)).toBeVisible();
    if (status === 'empty') expect(screen.getByRole('link', { name: 'Get the desktop app' })).toBeVisible();
    else expect(screen.getByRole('button', { name: 'Check for puzzles' })).toBeEnabled();
    expect(screen.queryByTestId('puzzle-board')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Puzzle workspace' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Start daily' })).not.toBeInTheDocument();
    expect(ApiClient.submitPuzzleMove).not.toHaveBeenCalled();
  });
  it.each([[1216, '+16'], [1200, '±0']] as const)('shows the rating %i and change %s', async (rating, change) => {
    await mount();
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({
      state: 'solved', revision: 1,
      daily: { ...daily, rating, rated_count: 6, completed: 1, remaining: 9 },
    }));
    await move();
    expect(screen.getByRole('heading', { name: 'Puzzle solved' }).parentElement).toHaveTextContent(`Puzzle rating: ${rating} after 6 puzzles, ${change}`);
  });
  it.each([['daily', 'Not solved'], ['streak', 'Streak over']] as const)('moves focus to the result when the last wrong move ends a %s puzzle', async (mode, heading) => {
    await mount(run({ mode, rated: mode === 'daily', wrong_attempts: 2, streak: { current: 3, best: 10, reset_reason: null } }));
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({
      mode, rated: mode === 'daily', daily: { ...daily, rated_count: 1 }, state: 'failed', wrong_attempts: 3, revision: 1, streak: { current: 0, best: 10, reset_reason: null },
    }));
    await move();
    const result = screen.getByRole('heading', { name: heading }).closest('section');
    expect(result).toHaveFocus();
    expect(result).toHaveTextContent(mode === 'daily' ? 'Puzzle rating: 1200 after 1 puzzle, ±0' : 'Your streak ended at 3.');
  });
  it('says that a hint ended the streak, also when the puzzle is solved', async () => {
    await mount(run({ mode: 'streak', rated: false }));
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({
      mode: 'streak', rated: false, state: 'solved', revision: 1, streak: { current: 0, best: 3, reset_reason: 'hint' },
    }));
    await move();
    expect(screen.getByRole('heading', { name: 'Puzzle solved' }).parentElement).toHaveTextContent('You used a hint, so your streak starts again.');
  });
  it('resumes the server-bound mode and keeps mode choice visible but disabled during play', async () => {
    await mount(run({ mode: 'theme', theme: 'fork', rated: false }));
    expect(screen.getByRole('radio', { name: 'Daily' })).toBeDisabled();
    expect(screen.getByRole('radio', { name: 'Themes' })).toBeChecked();
    expect(screen.getByTestId('puzzle-board')).toBeInTheDocument();
    expect(screen.queryByText(/Puzzle rating:/)).not.toBeInTheDocument();
    expect(ApiClient.getPuzzleOpening).toHaveBeenCalledExactlyOnceWith(true);
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });

  it('offers all modes without starting a rated Daily run when unclosed slots remain', async () => {
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null,
      status: 'idle', run: null, message: 'Choose a practice mode, then Start.', daily, streak,
    });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    const themeRadio = await screen.findByRole('radio', { name: 'Themes' });
    await waitFor(() => expect(themeRadio).toBeEnabled());
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
    expect(screen.getByRole('radio', { name: 'Streak' })).toBeEnabled();
    expect(screen.getByRole('radio', { name: 'Your mistakes' })).toBeEnabled();
    expect(screen.queryByText(/No more puzzles are available/)).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Puzzle workspace' })).not.toBeInTheDocument();
    expect(screen.queryByRole('heading', { name: 'Choose your practice' })).not.toBeInTheDocument();
    fireEvent.click(themeRadio);
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue({
      status: 'ready', run: run({ mode: 'theme', theme: 'fork', rated: false }), message: '', daily, streak,
    });
    fireEvent.click(screen.getByRole('button', { name: 'Start theme' }));
    await screen.findByTestId('puzzle-board');
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledExactlyOnceWith({ mode: 'theme', theme: 'fork' });
  });

  it('starts an explicitly selected metadata theme and renders mode exhaustion', async () => {
    await mount(run({ state: 'solved' }));
    fireEvent.click(screen.getByRole('radio', { name: 'Themes' }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Theme' }), { target: { value: 'pin' } });
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValueOnce({ status: 'exhausted', run: null, message: 'No unseen pin puzzles.', daily, streak });
    fireEvent.click(screen.getByRole('button', { name: 'Start theme' }));
    await waitFor(() => expect(screen.getByRole('status', { name: 'Puzzle progress' })).toHaveTextContent('No new puzzles here.'));
    expect(ApiClient.startPuzzleRun).toHaveBeenLastCalledWith({ mode: 'theme', theme: 'pin' });
    expect(screen.queryByTestId('puzzle-board')).not.toBeInTheDocument();
  });

  it('retries the failed theme start instead of refreshing an older completed daily run', async () => {
    await mount(run({ state: 'solved' }));
    fireEvent.click(screen.getByRole('radio', { name: 'Themes' }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Theme' }), { target: { value: 'pin' } });
    vi.mocked(ApiClient.startPuzzleRun)
      .mockRejectedValueOnce(new Error('Theme request interrupted'))
      .mockResolvedValueOnce({ status: 'ready', run: run({ mode: 'theme', theme: 'pin', rated: false }), message: '', daily, streak });
    fireEvent.click(screen.getByRole('button', { name: 'Start theme' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Theme request interrupted');
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
    await screen.findByTestId('puzzle-board');
    expect(screen.getByTestId('puzzle-board')).toBeInTheDocument();
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledTimes(2);
    expect(ApiClient.startPuzzleRun).toHaveBeenLastCalledWith({ mode: 'theme', theme: 'pin' });
    expect(ApiClient.getPuzzleRun).not.toHaveBeenCalled();
  });

  it('shows authoritative terminal streak progress and why the last streak ended', async () => {
    await mount(run({ mode: 'streak', rated: false, streak: { current: 4, best: 4, reset_reason: null } }));
    vi.mocked(ApiClient.abandonPuzzleRun).mockResolvedValueOnce(run({ mode: 'streak', rated: false, state: 'abandoned',
      streak: { current: 0, best: 4, reset_reason: 'abandoned' } }));
    fireEvent.click(screen.getByText('How this works'));
    fireEvent.click(screen.getByRole('button', { name: 'Give up' }));
    expect(await screen.findByText('Your last streak ended when you gave up a puzzle.')).toBeInTheDocument();
    expect(screen.getByText('Your streak ended at 4.')).toBeInTheDocument();
    expect(screen.getByText('Streak: 0 · Best: 4')).toBeVisible();
    expect(screen.getByRole('radio', { name: 'Your mistakes' })).toBeEnabled();
  });

  it('paginates sparse owned mistake pages and links game and ply without hidden lessons', async () => {
    const excluded = { no_review_schedule: 1, retired: 2, untrusted: 3, resting: 0, exhausted: 4 };
    vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValueOnce({ items: [], excluded, offset: 0, limit: 20, has_more: true, skill_names: {} })
      .mockResolvedValueOnce({ items: [{ lesson_id: 'lesson-1', game_id: 'game-1', ply: 12, provisional: true, due: true, attempts_remaining: 2, diagnosis: 'threat_processing.missed_capture' }],
        excluded, offset: 20, limit: 20, has_more: false, skill_names: { 'threat_processing.missed_capture': 'Missed capture' } });
    await mount(run({ state: 'solved' }));
    fireEvent.click(screen.getByRole('radio', { name: 'Your mistakes' }));
    expect(await screen.findByText(/No mistakes to practise yet/)).toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Puzzle workspace' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'More mistakes' }));
    expect(ApiClient.getPuzzleMistakes).toHaveBeenLastCalledWith(20);
    expect(await screen.findByRole('button', { name: 'Retry move 6' })).toBeEnabled();
    // Each mistake is titled with the server's skill name, not words made from its code.
    expect(screen.getByText('Missed capture (provisional)', { selector: 'strong' })).toBeInTheDocument();
    expect(screen.getByText(/passed Spot64’s accuracy check/)).toBeInTheDocument();
    expect(screen.getAllByRole('link').map(link => link.getAttribute('href'))).toContain('/games/game-1/analysis?ply=12');
    expect(screen.getByRole('button', { name: 'More mistakes' })).toBeDisabled();
  });
  it('says when the missing mistakes only rest before the second test', async () => {
    vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValue({ items: [], excluded: { no_review_schedule: 0, retired: 0, untrusted: 0, resting: 2, exhausted: 0 },
      offset: 0, limit: 20, has_more: false, skill_names: {} });
    await mount(run({ state: 'solved' }));
    fireEvent.click(screen.getByRole('radio', { name: 'Your mistakes' }));
    expect(await screen.findByText(/2 lessons rest until your second test/)).toBeVisible();
    expect(screen.getByRole('link', { name: 'See the resting ideas in Train' })).toHaveAttribute('href', '/training');
    expect(screen.queryByText(/No mistakes to practise yet/)).not.toBeInTheDocument();
  });

  it.each([1, 0, 2])('only offers a retry when a mistake has tries left (%i)', async count => {
    vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValue({ items: [{ lesson_id: 'lesson-1', game_id: 'game-1', ply: 12, provisional: false, due: true, attempts_remaining: count, diagnosis: 'threat_processing.missed_capture' }],
      excluded: { no_review_schedule: 0, retired: 0, untrusted: 0, resting: 0, exhausted: 0 }, offset: 0, limit: 20, has_more: false,
      skill_names: { 'threat_processing.missed_capture': 'Missed capture' } });
    await mount(run({ state: 'solved' }));
    fireEvent.click(screen.getByRole('radio', { name: 'Your mistakes' }));
    const retry = await screen.findByRole('button', { name: 'Retry move 6' });
    if (count === 0) expect(retry).toBeDisabled();
    else expect(retry).toBeEnabled();
    expect(screen.queryByText(/No tries left/) !== null).toBe(count === 0);
  });

  it('opens an owned retry with its server session and lifetime lesson budget', async () => {
    vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValue({
      items: [{ lesson_id: reviewLesson.lesson_id, game_id: 'game-1', ply: 3, provisional: false, due: true, attempts_remaining: 2, diagnosis: 'threat_processing.missed_capture' }],
      excluded: { no_review_schedule: 0, retired: 0, untrusted: 0, resting: 0, exhausted: 0 },
      offset: 0, limit: 20, has_more: false, skill_names: { 'threat_processing.missed_capture': 'Missed capture' },
    });
    vi.mocked(ApiClient.startPuzzleMistake).mockResolvedValue({
      moment: { lesson_id: reviewLesson.lesson_id, lesson: reviewLesson, ply: 3, provisional: false, attempts_used: 1, attempts_remaining: 2,
        explanation_outcome: null, explanation_sentences: [] },
      session_id: 'owned-study', played_move: 'd2d4',
    });
    await mount(run({ state: 'solved' }));
    fireEvent.click(screen.getByRole('radio', { name: 'Your mistakes' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Retry move 2' }));
    expect(await screen.findByTestId('critical-moment-review')).toBeVisible();
    expect(screen.queryByText('Last try.')).not.toBeInTheDocument();
    expect(ApiClient.startPuzzleMistake).toHaveBeenCalledExactlyOnceWith(reviewLesson.lesson_id);
    const panel = screen.getByRole('region', { name: 'Retry move 2' });
    await waitFor(() => expect(panel).toHaveFocus());
    expect(screen.queryByText('You played')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Show answer' }));
    expect(screen.getByTestId('explanation')).toHaveTextContent('You played 1. d4');
    fireEvent.keyDown(panel, { key: 'Escape' });
    expect(screen.getByRole('button', { name: 'Retry move 2' })).toHaveFocus();
    expect(panel).not.toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Retry move 2' }));
    await waitFor(() => expect(panel).toBeVisible());
    await waitFor(() => expect(panel).toHaveFocus());
  });
});

describe('pattern practice routes', () => {
  afterEach(() => window.history.replaceState(null, '', '/puzzles'));

  it('opens Your mistakes from the foundations practice link without starting a puzzle', async () => {
    window.history.replaceState(null, '', '/puzzles?mode=mistakes');
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'ready', run: null, message: '', daily, streak });
    vi.mocked(ApiClient.getPuzzleMistakes).mockResolvedValue({ items: [], excluded: { no_review_schedule: 0, retired: 0, untrusted: 0, resting: 0, exhausted: 0 },
      offset: 0, limit: 20, has_more: false, skill_names: {} });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    await waitFor(() => expect(ApiClient.getPuzzleMistakes).toHaveBeenCalledOnce());
    expect(screen.getByRole('radio', { name: 'Your mistakes' })).toBeChecked();
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });

  it('returns keyboard focus to Your mistakes after closing a pattern-linked retry', async () => {
    window.history.replaceState(null, '', `/puzzles?lesson=${reviewLesson.lesson_id}&game=game-1`);
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'ready', run: null, message: '', daily, streak });
    vi.mocked(ApiClient.startPuzzleMistake).mockResolvedValue({
      moment: { lesson_id: reviewLesson.lesson_id, lesson: reviewLesson, ply: 3, provisional: false, attempts_used: 0, attempts_remaining: 3,
        explanation_outcome: null, explanation_sentences: [] },
      session_id: 'owned-study', played_move: 'd2d4',
    });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    const retry = await screen.findByRole('region', { name: 'Retry move 2' });
    await waitFor(() => expect(retry).toHaveFocus());
    fireEvent.keyDown(retry, { key: 'Escape' });
    expect(screen.getByRole('heading', { name: 'Your mistakes' })).toHaveFocus();
  });

  it('opens an unrelated Daily board without starting its run after related theme practice', async () => {
    window.history.replaceState(null, '', '/puzzles?lesson=spent&game=game-1&fallbackTheme=fork');
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'ready', run: null, message: '', daily, streak });
    vi.mocked(ApiClient.startPuzzleMistake).mockRejectedValue(new Error('Retry budget exhausted'));
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue({
      status: 'ready', run: run({ mode: 'theme', theme: 'fork', rated: false, state: 'solved' }), message: '', daily, streak,
    });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Start theme' }));
    await screen.findByTestId('puzzle-board');
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledExactlyOnceWith({ mode: 'theme', theme: 'fork' });
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({
      status: 'ready', run: null, preview: { puzzle_id: 'daily-2', setup: run().setup, fen: SETUP }, message: '', daily, streak,
    });
    fireEvent.click(screen.getByRole('radio', { name: 'Daily' }));
    await screen.findByTestId('puzzle-board');
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledTimes(1);
  });

  it('offers the unrelated Daily link when the related theme request fails', async () => {
    window.history.replaceState(null, '', '/puzzles?theme=fork');
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'ready', run: null, message: '', daily, streak });
    vi.mocked(ApiClient.startPuzzleRun).mockRejectedValue(new Error('Practice unavailable'));
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Start theme' }));
    expect(await screen.findByRole('button', { name: 'Try Daily puzzles' })).toBeEnabled();
  });

  it('starts the mapped unrated theme through the existing run API', async () => {
    window.history.replaceState(null, '', '/puzzles?theme=fork');
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'ready', run: null, message: '', daily, streak });
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue({ status: 'ready', run: run({ mode: 'theme', theme: 'fork', rated: false }), message: '', daily, streak });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    const start = await screen.findByRole('button', { name: 'Start theme' });
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
    fireEvent.click(start);
    await screen.findByTestId('puzzle-board');
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledExactlyOnceWith({ mode: 'theme', theme: 'fork' });
  });

  it('never replaces an active run with pattern practice', async () => {
    window.history.replaceState(null, '', '/puzzles?theme=fork');
    await mount();
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
    expect(screen.getByRole('radio', { name: 'Themes' })).toBeDisabled();
  });

  it('offers plain Daily without starting it when mapped theme supply is unavailable', async () => {
    window.history.replaceState(null, '', '/puzzles?theme=fork');
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'ready', run: null, message: '', daily, streak });
    vi.mocked(ApiClient.startPuzzleRun).mockResolvedValue({ status: 'ready', run: null, message: 'No related puzzles available.', daily, streak });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Start theme' }));
    expect(await screen.findByRole('button', { name: 'Try Daily puzzles' })).toBeEnabled();
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledTimes(1);
    expect(ApiClient.startPuzzleRun).toHaveBeenCalledWith({ mode: 'theme', theme: 'fork' });
  });
});

describe('interactive puzzle review', () => {
  it('allows unlimited terminal retries without submitting another graded move', async () => {
    await mount(run({ state: 'failed', wrong_attempts: 3, revision: 3 }));
    vi.mocked(ApiClient.getPuzzleReview).mockResolvedValue({
      run_id: 'run-1', initial_fen: SETUP, solution: ['e7e5', 'g1f3', 'b8c6'],
    });
    fireEvent.click(screen.getByRole('button', { name: 'Practise again' }));
    await waitFor(() => expectBoard(SETUP));
    for (let retry = 0; retry < 4; retry++) {
      await move('a7a6');
      expectBoard(afterMove(SETUP, 'a7a6'), true);
      fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
      expectBoard(SETUP);
    }
    await move('e7e5');
    expectBoard(REPLY);
    await move('b8c6');
    expectBoard(FINISH, true);
    expect(screen.getByRole('heading', { name: 'Solved in practice' })).toBeVisible();
    expect(ApiClient.submitPuzzleMove).not.toHaveBeenCalled();
    expect(ApiClient.startPuzzleRun).not.toHaveBeenCalled();
  });

  it('discloses assistance and replays the legal reply without calling a good alternative bad', async () => {
    await mount();
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ wrong_attempts: 1, revision: 1 }));
    await move('a7a6');
    const attempted = afterMove(SETUP, 'a7a6');
    const rules = screen.getByText('How this works');
    const assistance = screen.getByText('A hint, an explanation, three wrong moves or giving up lowers your rating or ends your streak.');
    expect(assistance).not.toBeVisible();
    fireEvent.click(rules);
    expect(assistance).toBeVisible();
    const visualizations: BoardCommand[] = [{ command: 'draw_arrow', origin: 'g1', target: 'f3', description: 'Opponent reply: Nf3.' }];
    vi.mocked(ApiClient.explainPuzzleMove).mockResolvedValue({
      run: run({ wrong_attempts: 1, revision: 2, hint_step: 3 }), move: 'a7a6',
      fen_before: SETUP, fen_after: attempted, verdict: 'alternative',
      summary: 'The search does not establish a mistake.', reply_line: ['g1f3'],
      visualizations,
    });
    fireEvent.click(screen.getByRole('button', { name: 'Explain this move' }));
    expect(await screen.findByRole('heading', { name: 'This move also works' })).toBeVisible();
    expectBoard(attempted, true);
    expect(screen.getByRole('list', { name: 'Board annotations' })).toHaveTextContent('Opponent reply');
    const replayBoard = within(screen.getByTestId('puzzle-board'));
    expect(replayBoard.getByRole('status')).toHaveTextContent('1... a6.');
    act(() => board.props!.onSelectedPlyChange!(2));
    expectBoard(afterMove(attempted, 'g1f3'), true);
    expect(replayBoard.getByRole('status')).toHaveTextContent('2. Nf3.');
    expect(screen.queryByRole('list', { name: 'Board annotations' })).not.toBeInTheDocument();
    act(() => board.props!.onSelectedPlyChange!(0));
    expect(replayBoard.getByRole('status')).toHaveTextContent('Start of the puzzle.');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expectBoard(SETUP);
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ fen: REPLY, cursor: 2, revision: 3, played_moves: ['e7e5', 'g1f3'] }));
    await move();
    expect(ApiClient.submitPuzzleMove).toHaveBeenLastCalledWith('run-1', { expected_cursor: 0, expected_revision: 2, move: 'e7e5' });
  });

  it('discards an explanation that finishes after the user starts the next puzzle', async () => {
    const ended = run({ state: 'failed', wrong_attempts: 3, revision: 3 });
    await mount(ended);
    vi.mocked(ApiClient.getPuzzleReview).mockResolvedValue({
      run_id: 'run-1', initial_fen: SETUP, solution: ['e7e5', 'g1f3', 'b8c6'],
    });
    fireEvent.click(screen.getByRole('button', { name: 'Practise again' }));
    await waitFor(() => expectBoard(SETUP));
    await move('a7a6');
    const response = deferred<PuzzleMoveExplanationRead>();
    vi.mocked(ApiClient.explainPuzzleMove).mockReturnValue(response.promise);
    fireEvent.click(screen.getByRole('button', { name: 'Explain this move' }));
    const next = deferred<PuzzleStartRead>();
    vi.mocked(ApiClient.startPuzzleRun).mockReturnValue(next.promise);
    fireEvent.click(screen.getByRole('button', { name: 'Next puzzle' }));
    await act(async () => {
      // Settle both requests before React unmounts the previous round.
      next.resolve({ status: 'ready', run: run({ run_id: 'run-2' }), message: '', daily, streak });
      await next.promise;
      response.resolve({
        run: ended, move: 'a7a6', fen_before: SETUP, fen_after: afterMove(SETUP, 'a7a6'),
        verdict: 'alternative', summary: 'Old explanation.', reply_line: ['g1f3'], visualizations: [],
      });
    });
    expect(screen.queryByText('Old explanation.')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Move feedback' })).not.toBeInTheDocument();
    expectBoard(SETUP);
  });

  it('marks and names the opponent’s last move: the setup move, then each reply', async () => {
    await mount();
    expect(board.props?.lastMove).toBe('e2e4');
    expect(screen.getByText('White moved the pawn from e2 to e4.')).toBeInTheDocument();
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ fen: REPLY, cursor: 2, revision: 1, played_moves: ['e7e5', 'g1f3'] }));
    await move();
    expect(board.props?.lastMove).toBe('g1f3');
    expect(screen.getByText('White moved the knight from g1 to f3.')).toBeInTheDocument();
  });

  it('brings a wrong move’s feedback into view and describes the board as showing that move', async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    await mount();
    expect(scroll).not.toHaveBeenCalled();
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ wrong_attempts: 1, revision: 1 }));
    await move('a7a6');
    expect(scroll).toHaveBeenCalledWith({ block: 'nearest' });
    expect(scroll.mock.contexts.at(-1)).toBe(screen.getByRole('region', { name: 'Move feedback' }));
    expect(board.props?.statusLabel).toBe('Your move a6 is shown.');
    expect(board.props?.lastMove).toBe('a7a6');
  });

  it('returns the board to the puzzle when a hint is asked for after a wrong move', async () => {
    await mount();
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ wrong_attempts: 1, revision: 1 }));
    await move('a7a6');
    expectBoard(afterMove(SETUP, 'a7a6'), true);
    const hint = { step: 1 as const, text: 'Inspect the central pawns.', visualizations: [{ command: 'highlight_square' as const, square: 'e7', description: 'Consider your pawn.' }] };
    vi.mocked(ApiClient.revealPuzzleHint).mockResolvedValue(run({ wrong_attempts: 1, revision: 2, hint_step: 1, hints: [hint] }));
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await waitFor(() => expectBoard(SETUP));
    expect(screen.queryByRole('region', { name: 'Move feedback' })).not.toBeInTheDocument();
    expect(board.props?.visualizations).toEqual(hint.visualizations);
    expect(board.props?.statusLabel).toBeUndefined();
  });

  it('hides Review solution while the solution is open', async () => {
    await mount(run({ state: 'failed', wrong_attempts: 3, revision: 3 }));
    expect(screen.getByRole('heading', { name: 'Not solved' })).toBeVisible();
    vi.mocked(ApiClient.getPuzzleReview).mockResolvedValue({ run_id: 'run-1', initial_fen: SETUP, solution: ['e7e5', 'g1f3', 'b8c6'] });
    fireEvent.click(screen.getByRole('button', { name: 'Review solution' }));
    expect(await screen.findByRole('heading', { name: 'Solution' })).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Review solution' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Close solution' }));
    expect(screen.getByRole('button', { name: 'Review solution' })).toBeEnabled();
  });

  it('ends a Solve streak with its length and offers a new streak', async () => {
    await mount(run({ mode: 'streak', rated: false, wrong_attempts: 2, streak: { current: 3, best: 3, reset_reason: null } }));
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ mode: 'streak', rated: false, wrong_attempts: 3, revision: 1, state: 'failed',
      streak: { current: 0, best: 3, reset_reason: 'failed' } }));
    await move('a7a6');
    const result = screen.getByRole('heading', { name: 'Streak over' }).parentElement;
    expect(result).toHaveTextContent('Your streak ended at 3.');
    expect(result).toHaveFocus();
    expect(screen.getByRole('region', { name: 'Move feedback' })).toBeVisible();
    expect(screen.getByRole('button', { name: 'Start a new streak' })).toBeEnabled();
    expect(screen.queryByRole('button', { name: 'Next puzzle' })).not.toBeInTheDocument();
  });

  it('counts a clean streak solve even when an earlier streak ended on a hint', async () => {
    await mount(run({ mode: 'streak', rated: false, streak: { current: 0, best: 2, reset_reason: 'hint' } }));
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ mode: 'streak', rated: false, revision: 1, state: 'solved',
      streak: { current: 1, best: 2, reset_reason: 'hint' } }));
    await move();
    expect(screen.getByText('Streak: 1 · Best: 2')).toBeVisible();
  });

  it('does not warn about a changed position after a hint replaced the wrong move', async () => {
    await mount();
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValueOnce(run({ wrong_attempts: 1, revision: 1 }))
      .mockResolvedValueOnce(run({ fen: FINISH, cursor: 3, revision: 3, wrong_attempts: 1, hint_step: 1, state: 'solved', played_moves: ['e7e5', 'g1f3', 'b8c6'] }));
    await move('a7a6');
    vi.mocked(ApiClient.revealPuzzleHint).mockResolvedValue(run({ wrong_attempts: 1, revision: 2, hint_step: 1,
      hints: [{ step: 1, text: 'Inspect the central pawns.', visualizations: [] }] }));
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await waitFor(() => expectBoard(SETUP));
    await move('e7e5');
    expect(screen.getByRole('heading', { name: 'Puzzle solved' })).toBeVisible();
    expect(screen.queryByText(/The puzzle position changed/)).not.toBeInTheDocument();
  });

  it('keeps the third wrong move on the board after an earlier hint, although the finished run reports no hint step', async () => {
    const hint = { step: 1 as const, text: 'Inspect the central pawns.', visualizations: [] };
    await mount(run({ wrong_attempts: 2, revision: 4, hint_step: 1, hints: [hint] }));
    vi.mocked(ApiClient.submitPuzzleMove).mockResolvedValue(run({ wrong_attempts: 3, revision: 5, hint_step: 0, hints: [], state: 'failed' }));
    await move('a7a6');
    expectBoard(afterMove(SETUP, 'a7a6'), true);
    expect(screen.getByRole('region', { name: 'Move feedback' })).toHaveTextContent('a6 is not the solution');
    expect(screen.getByRole('button', { name: 'Explain this move' })).toBeEnabled();
    expect(screen.getByRole('heading', { name: 'Not solved' })).toBeVisible();
  });

  it('marks the opponent’s promotion and shows whose move it is', async () => {
    await mount(run({ fen: '4Q3/8/8/8/8/8/8/k6K b - - 0 1', setup: 'e7e8q' }));
    expect(board.props?.lastMove).toBe('e7e8q');
    expect(screen.getByText('White promoted a pawn to a queen on e8.')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Black to move' })).toBeVisible();
  });
});

describe('theme choice', () => {
  it('lists themes by readable name in groups, keeping the theme key as the value', async () => {
    vi.mocked(ApiClient.getPuzzleModes).mockResolvedValue({ themes: ['fork', 'mateIn2', 'newMotif', 'endgame'], streak });
    vi.mocked(ApiClient.getPuzzleOpening).mockResolvedValue({ preview: null, status: 'idle', run: null, message: '', daily, streak });
    render(<PuzzlesScreen onNavigate={vi.fn()} />);
    fireEvent.click(await screen.findByRole('radio', { name: 'Themes' }));
    const select = screen.getByRole('combobox', { name: 'Theme' });
    expect([...select.querySelectorAll('optgroup')].map(group => group.label)).toEqual(['Tactics', 'Checkmates', 'Game phase', 'Other']);
    expect(within(select).getByRole('option', { name: 'Mate in 2' })).toHaveValue('mateIn2');
    expect(within(select).getByRole('option', { name: 'New motif' })).toHaveValue('newMotif');
  });
});
