import { act, render, screen, waitFor, fireEvent, within } from '@testing-library/react';
import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest';
import { AnalysisScreen } from './AnalysisScreen';
import { ApiClient, ApiRequestError, EngineUnavailableError } from '../api/client';
import { Chess } from 'chess.js';
import type { PositionAnalysisRead, PositionExplanationRead, SentenceEvidence } from '../api/types';
import { ANALYSIS_STORAGE_KEY, clearStoredAnalysis } from './analysisStorage';
import { BUSY_RETRY_DELAYS_MS } from './useEngine';
import { PLAYBACK_START_MS, PLAYBACK_STEP_MS } from './LinePlayback';

vi.mock('chessground', () => ({
  Chessground: () => ({ set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn(), setPieces: vi.fn() }),
}));

vi.mock('../api/client', async importOriginal => {
  const { ApiRequestError, EngineUnavailableError } = await importOriginal<typeof import('../api/client')>();
  return {
    ApiClient: {
      createGame: vi.fn(),
      createPlaySession: vi.fn(),
      analyzePosition: vi.fn(),
      explainPosition: vi.fn(),
      variantPosition: vi.fn(async () => ({
        variant: 'crazyhouse', fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR[] w KQkq - 0 1', turn: 'white', san: [],
        legal_moves: ['e2e4'], check: false, pockets: { white: {}, black: {} }, remaining_checks: null, outcome: null,
      })),
    },
    ensurePlayerAuthorization: vi.fn(() => Promise.resolve('player-1')),
    getOrCreatePlayerId: vi.fn(() => 'player-1'),
    getStoredPlayerId: vi.fn(() => 'player-1'),
    ApiRequestError,
    EngineUnavailableError,
  };
});

function toolAction(name: string) {
  fireEvent.click(screen.getByRole('button', { name: 'Analysis tools' }));
  fireEvent.click(screen.getByRole('menuitem', { name }));
}


describe('AnalysisScreen', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sessionStorage.clear();
    localStorage.clear();
    vi.mocked(ApiClient.analyzePosition).mockReset();
    vi.mocked(ApiClient.analyzePosition).mockImplementation(async ({ fen }) => {
      const move = new Chess(fen).moves({ verbose: true })[0];
      return { fen, variant: 'chess' as const, lines: move ? [{ depth: 12, score_cp: 20, mate: null, moves: [{ uci: `${move.from}${move.to}${move.promotion ?? ''}`, san: move.san }] }] : [] };
    });
  });
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });

  it('opens a variant board only on request and keeps the standard moves for the way back', async () => {
    render(<AnalysisScreen />);
    fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: 'e4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    await waitFor(() => expect(screen.getByLabelText('Move (UCI or SAN)')).toHaveValue(''));
    toolAction('Choose variant');
    const picker = screen.getByLabelText('Variant');
    picker.focus();
    fireEvent.change(picker, { target: { value: 'crazyhouse' } });
    // Browsing the options changes nothing until the board is opened.
    expect(screen.queryByTestId('variant-analysis-board')).toBeNull();
    expect(ApiClient.variantPosition).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Open Crazyhouse board' }));
    // The button disables itself; focus goes to the board opened.
    expect(screen.getByRole('heading', { name: 'Crazyhouse board' })).toHaveFocus();
    expect(await screen.findByTestId('variant-position-status')).toHaveTextContent('White to move.');
    expect(screen.getByTestId('standard-analysis')).not.toBeVisible();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    toolAction('Choose variant');
    fireEvent.change(screen.getByLabelText('Variant'), { target: { value: 'chess' } });
    fireEvent.click(screen.getByRole('button', { name: 'Open Standard board' }));
    expect(screen.queryByTestId('variant-analysis-board')).toBeNull();
    expect(screen.getByTestId('standard-analysis')).toBeVisible();
    expect(screen.getByRole('heading', { name: 'Analysis board' })).toHaveFocus();
    expect(within(screen.getByTestId('standard-analysis')).getAllByRole('button', { name: /e4/ }).length).toBeGreaterThan(0);
  });

  it('preserves prior branches and exported PGN when the backend rejects a parseable illegal FEN', async () => {
    render(<AnalysisScreen />);
    const enter = async (move: string) => {
      fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: move } });
      fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
      await waitFor(() => expect(screen.getByLabelText('Move (UCI or SAN)')).toHaveValue(''));
    };
    await enter('e4'); await enter('e5');
    fireEvent.click(screen.getByRole('button', { name: 'First' }));
    await enter('d4');
    await screen.findByLabelText('Line 1 evaluation +0.20');
    const illegal = 'rnbqkbnr/pppppppp/8/8/8/P7/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
    expect(new Chess(illegal).fen()).toBe(illegal);
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new ApiRequestError('Invalid chess position', 422));
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: illegal } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Invalid FEN');
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    const variations = within(screen.getByRole('list', { name: 'Retained variations' }));
    expect(variations.getByRole('button', { name: '1... e5' })).toBeInTheDocument();
    expect(variations.getByRole('button', { name: 'Variation: 1. d4' })).toHaveAttribute('aria-current', 'step');
    expect(screen.getByText('d4: White pawn')).toBeInTheDocument();
    let exported: Blob | undefined;
    vi.stubGlobal('URL', {
      createObjectURL: vi.fn((blob: Blob) => { exported = blob; return 'blob:analysis'; }),
      revokeObjectURL: vi.fn(),
    });
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => undefined);
    toolAction('Download game (PGN)');
    const file = Promise.withResolvers<string>();
    const reader = new FileReader();
    reader.onload = () => file.resolve(String(reader.result));
    reader.onerror = () => file.reject(reader.error);
    reader.readAsText(exported!);
    const pgn = await file.promise;
    expect(pgn).toContain('1. e4 (1. d4) 1... e5 *');
    expect(pgn).not.toContain(illegal);
  });

  it('ignores a successful pending FEN load after the user makes a move in the existing tree', async () => {
    render(<AnalysisScreen />);
    await screen.findByLabelText('Line 1 evaluation +0.20');
    const pending = Promise.withResolvers<PositionAnalysisRead>();
    vi.mocked(ApiClient.analyzePosition).mockReturnValueOnce(pending.promise);
    const candidate = '7k/4P3/8/8/8/8/8/K7 w - - 0 1';
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: candidate } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    await waitFor(() => expect(ApiClient.analyzePosition).toHaveBeenLastCalledWith({ player_id: 'player-1', fen: candidate }));
    expect(screen.getByText('e2: White pawn')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Make move' })).toBeEnabled();
    fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: 'e4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    const position = new Chess(); position.move('e4');
    await screen.findByText('e4: White pawn');
    await act(async () => pending.resolve({ variant: 'chess', fen: candidate, lines: [{
      depth: 12, score_cp: 950, mate: null, moves: [{ uci: 'e7e8q', san: 'e8=Q+' }],
    }] }));
    toolAction('Load position');
    expect(screen.getByLabelText('FEN')).toHaveValue(position.fen());
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    expect(screen.getByText('e4: White pawn')).toBeInTheDocument();
    expect(screen.queryByLabelText('Line 1 evaluation +9.50')).not.toBeInTheDocument();
  });

  it('loads a server-validated FEN while the engine is busy and asks the engine again by itself', async () => {
    render(<AnalysisScreen />);
    await screen.findByLabelText('Line 1 evaluation +0.20');
    const candidate = '7k/4P3/8/8/8/8/8/K7 w - - 0 1';
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new ApiRequestError('Engine busy', 503));
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: candidate } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    await waitFor(() => expect(screen.getByText('e7: White pawn')).toBeInTheDocument());
    expect(await screen.findByLabelText('Line 1 evaluation +0.20')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
    expect(ApiClient.analyzePosition).toHaveBeenLastCalledWith({ player_id: 'player-1', fen: new Chess(candidate).fen() });
  });

  it('reports at once when a loaded FEN meets an engine that cannot analyse', async () => {
    render(<AnalysisScreen />);
    await screen.findByLabelText('Line 1 evaluation +0.20');
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new EngineUnavailableError('Failed to analyse position: unavailable under the active engine profile.'));
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: '7k/4P3/8/8/8/8/8/K7 w - - 0 1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('unavailable under the active engine profile');
    expect(alert).not.toHaveTextContent('busy');
  });

  it.each([
    new ApiRequestError('Player authorization required', 401),
    new Error('Network unavailable'),
  ])('keeps the existing tree if a candidate FEN cannot be validated: %s', async failure => {
    render(<AnalysisScreen />);
    await screen.findByLabelText('Line 1 evaluation +0.20');
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(failure);
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: '7k/4P3/8/8/8/8/8/K7 w - - 0 1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    expect(await screen.findByRole('alert')).toHaveTextContent(failure.message);
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    expect(screen.getByText('e2: White pawn')).toBeInTheDocument();
    expect(screen.getByRole('list', { name: 'Retained variations' })).toHaveTextContent('Initial position');
    expect(screen.queryByText('e7: White pawn')).not.toBeInTheDocument();
  });

  it('plays the entire legal prefix through a clicked PV move and refreshes the selected position', async () => {
    const initial = new Chess().fen();
    vi.mocked(ApiClient.analyzePosition).mockResolvedValueOnce({ variant: 'chess', fen: initial, lines: [{
      depth: 12, score_cp: 34, mate: null,
      moves: [{ uci: 'e2e4', san: 'e4' }, { uci: 'e7e5', san: 'e5' }, { uci: 'g1f3', san: 'Nf3' }],
    }, { depth: 12, score_cp: null, mate: -4, moves: [{ uci: 'd2d4', san: 'd4' }] }] });
    render(<AnalysisScreen />);
    expect(await screen.findByLabelText('Line 1 evaluation +0.34')).toBeInTheDocument();
    expect(screen.getByLabelText('Line 2 evaluation −M4')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Play line 1 to 1... e5' }));
    const position = new Chess();
    position.move('e4'); position.move('e5');
    await waitFor(() => expect(ApiClient.analyzePosition).toHaveBeenLastCalledWith({ player_id: 'player-1', fen: position.fen() }));
    toolAction('Load position');
    expect(screen.getByLabelText('FEN')).toHaveValue(position.fen());
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    const variations = within(screen.getByRole('list', { name: 'Retained variations' }));
    expect(variations.getByRole('button', { name: '1. e4' })).toBeInTheDocument();
    expect(variations.getByRole('button', { name: '1... e5' })).toHaveAttribute('aria-current', 'step');
    expect(variations.queryByRole('button', { name: /Nf3/ })).not.toBeInTheDocument();
  });

  it('retains and selects sibling lines, reuses a child move and only replaces the tree on valid FEN load', async () => {
    render(<AnalysisScreen />);
    const enter = async (san: string) => {
      fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: san } });
      fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
      await waitFor(() => expect(screen.getByLabelText('Move (UCI or SAN)')).toHaveValue(''));
    };
    await enter('e4');
    await enter('e5');
    fireEvent.click(screen.getByRole('button', { name: 'First' }));
    await enter('d4');
    await enter('d5');
    const variations = within(screen.getByRole('list', { name: 'Retained variations' }));
    expect(variations.getByRole('button', { name: '1... e5' })).toBeInTheDocument();
    expect(variations.getByRole('button', { name: 'Variation: 1... d5' })).toHaveAttribute('aria-current', 'step');
    fireEvent.click(variations.getByRole('button', { name: '1. e4' }));
    expect(screen.getByText('e4: White pawn')).toBeInTheDocument();
    await enter('e5');
    expect(variations.getAllByRole('button', { name: '1... e5' })).toHaveLength(1);
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: 'not a FEN' } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    expect(variations.getByRole('button', { name: 'Variation: 1. d4' })).toBeInTheDocument();
    expect(variations.getByRole('button', { name: '1... e5' })).toHaveAttribute('aria-current', 'step');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: new Chess().fen() } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    await waitFor(() => expect(variations.getAllByRole('button')).toHaveLength(1));
    expect(screen.getByText('New position. White to move.')).toBeInTheDocument();
  });

  it('ignores stale results even after returning to the same FEN (ABA)', async () => {
    const firstA = Promise.withResolvers<PositionAnalysisRead>();
    const positionB = Promise.withResolvers<PositionAnalysisRead>();
    const secondA = Promise.withResolvers<PositionAnalysisRead>();
    vi.mocked(ApiClient.analyzePosition)
      .mockReturnValueOnce(firstA.promise)
      .mockReturnValueOnce(positionB.promise)
      .mockReturnValueOnce(secondA.promise);
    render(<AnalysisScreen />);
    await waitFor(() => expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: 'e4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    await waitFor(() => expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(2));
    const blackFen = vi.mocked(ApiClient.analyzePosition).mock.calls[1][0].fen;
    fireEvent.click(screen.getByRole('button', { name: 'First' }));
    await waitFor(() => expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(3));
    await act(async () => secondA.resolve({ variant: 'chess', fen: new Chess().fen(), lines: [{
      depth: 12, score_cp: 55, mate: null, moves: [{ uci: 'e2e4', san: 'e4' }],
    }] }));
    expect(screen.getByLabelText('Line 1 evaluation +0.55')).toBeInTheDocument();
    await act(async () => {
      firstA.resolve({ variant: 'chess', fen: new Chess().fen(), lines: [{
        depth: 12, score_cp: 111, mate: null, moves: [{ uci: 'd2d4', san: 'd4' }],
      }] });
      positionB.resolve({ variant: 'chess', fen: blackFen, lines: [{
        depth: 12, score_cp: null, mate: -5, moves: [{ uci: 'e7e5', san: 'e5' }],
      }] });
    });
    expect(screen.getByLabelText('Line 1 evaluation +0.55')).toBeInTheDocument();
    expect(screen.queryByLabelText('Line 1 evaluation +1.11')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Line 1 evaluation −M5')).not.toBeInTheDocument();
  });

  it('keeps the board usable and asks a busy engine again by itself', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new ApiRequestError('All search slots are occupied. Retry shortly.', 503));
      render(<AnalysisScreen />);
      expect(await screen.findByText('Analysing this position…')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Make move' })).toBeEnabled();
      expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
      await act(() => vi.advanceTimersByTimeAsync(BUSY_RETRY_DELAYS_MS[0]));
      expect(await screen.findByLabelText('Line 1 evaluation +0.20')).toBeInTheDocument();
      expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(2);
    } finally { vi.useRealTimers(); }
  });

  it('offers Retry only once the engine stays busy', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const busy = new ApiRequestError('All search slots are occupied. Retry shortly.', 503);
      for (let index = 0; index <= BUSY_RETRY_DELAYS_MS.length; index++) vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(busy);
      render(<AnalysisScreen />);
      await waitFor(() => expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(1));
      for (const delay of BUSY_RETRY_DELAYS_MS) await act(() => vi.advanceTimersByTimeAsync(delay));
      expect(await screen.findByRole('alert')).toHaveTextContent("The engine is still busy or unavailable. Couldn't analyse this position. Try again in a moment.");
      expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(BUSY_RETRY_DELAYS_MS.length + 1);
      fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
      expect(await screen.findByLabelText('Line 1 evaluation +0.20')).toBeInTheDocument();
    } finally { vi.useRealTimers(); }
  });

  it('does not ask again when the engine cannot analyse at all', async () => {
    vi.mocked(ApiClient.analyzePosition).mockRejectedValueOnce(new EngineUnavailableError('Failed to analyse position: This feature is unavailable under the active engine profile.'));
    render(<AnalysisScreen />);
    expect(await screen.findByRole('alert')).toHaveTextContent('unavailable under the active engine profile');
    expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(1);
  });

  it('omits Retry for a line limit on both the initial board and a loaded FEN', async () => {
    vi.mocked(ApiClient.analyzePosition).mockRejectedValue(new EngineUnavailableError(
      'Engine line limit', { kind: 'line_limit', requested: 4, maximum: 2 }));
    render(<AnalysisScreen />);
    expect(await screen.findByRole('alert')).toHaveTextContent('This engine supports up to 2');
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: '7k/4P3/8/8/8/8/8/K7 w - - 0 1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    await screen.findByText('e7: White pawn');
    expect(screen.getByRole('alert')).toHaveTextContent('This engine supports up to 2');
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull();
  });

  it('discards a stale failure after selecting a newer position', async () => {
    const pending = Promise.withResolvers<PositionAnalysisRead>();
    vi.mocked(ApiClient.analyzePosition).mockReturnValueOnce(pending.promise);
    render(<AnalysisScreen />);
    await waitFor(() => expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(1));
    fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: 'd4' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    expect(await screen.findByLabelText('Line 1 evaluation +0.20')).toBeInTheDocument();
    await act(async () => pending.reject(new ApiRequestError('Old search busy', 503)));
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
    expect(screen.getByLabelText('Line 1 evaluation +0.20')).toBeInTheDocument();
  });

  it('explains terminal positions without fabricating engine lines', async () => {
    render(<AnalysisScreen />);
    const fen = '7k/6Q1/5K2/8/8/8/8/8 b - - 0 42';
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: fen } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    expect(await screen.findByText('Checkmate. White wins.')).toBeInTheDocument();
    expect(screen.getByRole('img', { name: 'Evaluation 1-0, 100% for White' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Play line/ })).not.toBeInTheDocument();
  });

  it('requests authenticated analysis without a gameId', async () => {
    render(<AnalysisScreen />);
    expect(screen.getByText('Analysis board')).toBeInTheDocument();
    expect(await screen.findByLabelText('Line 1 evaluation +0.20')).toBeInTheDocument();
    expect(ApiClient.analyzePosition).toHaveBeenCalledWith({ player_id: 'player-1', fen: new Chess().fen() });
  });
  it('allows setting arbitrary FEN positions without repeating the accepted evaluation', async () => {
    render(<AnalysisScreen />);

    toolAction('Load position');
    const fenInput = screen.getByPlaceholderText('Paste FEN here');
    const loadBtn = screen.getByText('Load FEN');
    const testFen = 'rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq c6 0 2';

    fireEvent.change(fenInput, { target: { value: testFen } });
    fireEvent.click(loadBtn);

    await screen.findByText('New position. White to move.');
    toolAction('Load position');
    expect(screen.getByLabelText('FEN')).toHaveValue(new Chess(testFen).fen());
    expect(vi.mocked(ApiClient.analyzePosition).mock.calls.filter(([data]) => data.fen === new Chess(testFen).fen())).toHaveLength(1);
    expect(screen.queryByText('Invalid FEN')).not.toBeInTheDocument();
  });

  it('uses the shared accessible board for UCI and SAN without losing the authoritative FEN', async () => {
    render(<AnalysisScreen />);
    expect(screen.getByText('Read board position')).toBeInTheDocument();
    expect(screen.getByText('e2: White pawn')).toBeInTheDocument();
    const entry = screen.getByLabelText('Move (UCI or SAN)');
    fireEvent.change(entry, { target: { value: ' E2E4 ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    toolAction('Load position');
    expect(screen.getByLabelText('FEN')).toHaveValue('rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1');
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    fireEvent.click(screen.getByRole('button', { name: 'Type a move' }));
    const submit = screen.getByRole('button', { name: 'Make move' });
    await waitFor(() => expect(submit).toBeEnabled());
    fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: 'e5' } });
    fireEvent.click(submit);
    await waitFor(() => expect(openMove()).toHaveAccessibleName('1... e5'));
    expect(screen.getByText('e4: White pawn')).toBeInTheDocument();
    expect(screen.getByText('e5: Black pawn')).toBeInTheDocument();
  });

  it('loads a promotion position without implicitly promoting a keyboard move', async () => {
    render(<AnalysisScreen />);
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: '7k/4P3/8/8/8/8/8/K7 w - - 0 1' } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    await screen.findByText('New position. White to move.');
    fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: 'e7e8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
    expect(screen.getByRole('group', { name: 'Choose promotion piece' })).toBeInTheDocument();
    expect(screen.getByText('e7: White pawn')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Promote to rook' }));
    await waitFor(() => expect(screen.getByText('e8: White rook')).toBeInTheDocument());
    expect(screen.queryByText('e8: White knight')).not.toBeInTheDocument();
  });

  it('announces an invalid FEN and restores focus to its labelled field', () => {
    render(<AnalysisScreen />);
    toolAction('Load position');
    fireEvent.change(screen.getByLabelText('FEN'), { target: { value: 'not a position' } });
    fireEvent.click(screen.getByRole('button', { name: 'Load FEN' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Invalid FEN');
    expect(screen.getByLabelText('FEN')).toHaveFocus();
    expect(screen.getByText('e2: White pawn')).toBeInTheDocument();
  });

  it('copies the current FEN to the clipboard', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText },
    });

    render(<AnalysisScreen />);
    toolAction('Copy position (FEN)');

    expect(writeText).toHaveBeenCalledWith(
      'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
    );
    expect(await screen.findByText('Position copied.')).toBeInTheDocument();
  });

  it('starts a play session from the analysed position', async () => {
    const onPlayFromHere = vi.fn();
    const playSession = { id: 'session-1', player_id: 'player-1', game_id: 'game-1',
    opponent_config: { provider: 'stockfish', bot_level: '1' }, status: 'active', coach_mode: false, assistance_modes: [],
    player_color: 'white' as const, clock: null, clock_config: null, opponent_move: null, pgn: '', result: null, sparring: null };
    vi.mocked(ApiClient.createGame).mockResolvedValue({ variant: 'chess',
      id: 'game-1',
      pgn: '',
      white: 'White',
      black: 'Black',
      result: '*',
    });
    vi.mocked(ApiClient.createPlaySession).mockResolvedValue(playSession);

    render(<AnalysisScreen onPlayFromHere={onPlayFromHere} />);
    toolAction('Play from here');

    await waitFor(() => {
      expect(ApiClient.createPlaySession).toHaveBeenCalledWith(
        expect.objectContaining({ game_id: 'game-1', opponent_config: { provider: 'stockfish', bot_level: '1' } })
      );
    });
    expect(onPlayFromHere).toHaveBeenCalledWith(
      playSession,
      'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1'
    );
  });

  const enterMoves = async (...moves: string[]) => {
    for (const move of moves) {
      fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: move } });
      fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
      await waitFor(() => expect(screen.getByLabelText('Move (UCI or SAN)')).toHaveValue(''));
    }
  };
  const openMove = () => within(screen.getByRole('list', { name: 'Retained variations' })).getAllByRole('button')
    .find(button => button.getAttribute('aria-current') === 'step')!;
  const press = (key: string, target: Element = document.body) => fireEvent.keyDown(target, { key });

  it('steps through moves and variations with the keys, and leaves the keys of a field alone', async () => {
    render(<AnalysisScreen />);
    await enterMoves('e4', 'e5');
    press('Home');
    expect(openMove()).toHaveTextContent('Initial position');
    await enterMoves('d4', 'd5');
    press('ArrowUp');
    expect(openMove()).toHaveAccessibleName('1. e4');
    press('ArrowDown');
    expect(openMove()).toHaveAccessibleName('Variation: 1. d4');
    press('ArrowRight');
    expect(openMove()).toHaveAccessibleName('Variation: 1... d5');
    press('ArrowLeft');
    press('End');
    expect(openMove()).toHaveAccessibleName('Variation: 1... d5');
    toolAction('Load position');
    press('Home', screen.getByLabelText('FEN'));
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    press('ArrowLeft', screen.getByLabelText('Comment on this move'));
    expect(openMove()).toHaveAccessibleName('Variation: 1... d5');
    fireEvent.click(screen.getByRole('button', { name: 'Promote' }));
    expect(openMove()).toHaveAccessibleName('1... d5');
    fireEvent.click(screen.getByRole('button', { name: 'Delete' }));
    expect(openMove()).toHaveAccessibleName('1. d4');
  });

  it('writes a symbol and a comment into the sheet without a new search', async () => {
    render(<AnalysisScreen />);
    await enterMoves('e4');
    await screen.findByLabelText('Line 1 evaluation +0.20');
    const searches = vi.mocked(ApiClient.analyzePosition).mock.calls.length;
    fireEvent.click(screen.getByRole('button', { name: 'Good move' }));
    fireEvent.change(screen.getByLabelText('Comment on this move'), { target: { value: 'Takes the centre.' } });
    expect(openMove()).toHaveAccessibleName('1. e4!');
    expect(screen.getByRole('list', { name: 'Retained variations' })).toHaveTextContent('Takes the centre.');
    await act(() => new Promise(resolve => setTimeout(resolve, 250)));
    expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(searches);
  });

  it('plays a line out on hover and returns to the position', async () => {
    vi.mocked(ApiClient.analyzePosition).mockResolvedValueOnce({ variant: 'chess', fen: new Chess().fen(), lines: [{
      depth: 12, score_cp: 34, mate: null, moves: [{ uci: 'e2e4', san: 'e4' }, { uci: 'e7e5', san: 'e5' }],
    }] });
    render(<AnalysisScreen />);
    const move = await screen.findByRole('button', { name: 'Play line 1 to 1... e5' });
    fireEvent.mouseEnter(move);
    expect(screen.getByText('e5: Black pawn')).toBeInTheDocument();
    expect(screen.getByText(/Line preview/)).toBeInTheDocument();
    fireEvent.mouseLeave(screen.getByTestId('multipv-lines').querySelector('ol')!);
    expect(screen.getByText('e2: White pawn')).toBeInTheDocument();
    expect(openMove()).toHaveTextContent('Initial position');
  });

  it('searches only where a burst of steps ends, and stops while the engine is off', async () => {
    render(<AnalysisScreen />);
    await enterMoves('e4', 'e5', 'Nf3');
    await screen.findByLabelText('Line 1 evaluation +0.20');
    const searches = vi.mocked(ApiClient.analyzePosition).mock.calls.length;
    press('ArrowLeft'); press('ArrowLeft'); press('ArrowLeft');
    await screen.findByLabelText('Line 1 evaluation +0.20');
    expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(searches + 1);
    fireEvent.click(screen.getByRole('switch', { name: 'Engine' }));
    press('ArrowRight');
    await act(() => new Promise(resolve => setTimeout(resolve, 250)));
    expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(searches + 1);
  });

  it('opens a move from its point on the evaluation graph', async () => {
    render(<AnalysisScreen />);
    await screen.findByLabelText('Line 1 evaluation +0.20');
    await enterMoves('e4');
    await screen.findByLabelText('Line 1 evaluation +0.20');
    await enterMoves('e5');
    toolAction('Show win graph');
    fireEvent.click(await screen.findByTestId('analysis-graph-ply-1'));
    expect(openMove()).toHaveAccessibleName('1. e4');
  });

  it('says under the board where the analysis is and who is better, in plain words', async () => {
    vi.mocked(ApiClient.analyzePosition).mockImplementation(async ({ fen }) => ({ fen, variant: 'chess', lines: [{
      depth: 12, score_cp: new Chess(fen).turn() === 'b' ? 180 : 20, mate: null, moves: [{ uci: 'a7a6', san: 'a6' }],
    }] }));
    render(<AnalysisScreen />);
    const status = within(screen.getByTestId('standard-analysis')).getAllByRole('status').find(item => item.textContent?.includes('to move'))!;
    await waitFor(() => expect(status).toHaveTextContent('Start position. White to move. The position is about equal (+0.20).'));
    await enterMoves('e4');
    await waitFor(() => expect(status).toHaveTextContent('After 1. e4. Black to move. White is better (+1.80).'));
    expect(status).not.toHaveTextContent('Review position');
  });

  it('keeps the analysis for the tab after leaving the page, and forgets it when told to', async () => {
    const first = render(<AnalysisScreen />);
    await enterMoves('e4', 'e5');
    fireEvent.click(screen.getByRole('button', { name: 'Good move' }));
    first.unmount();
    const second = render(<AnalysisScreen />);
    expect(openMove()).toHaveAccessibleName('1... e5!');
    expect(within(screen.getByRole('list', { name: 'Retained variations' })).getByRole('button', { name: '1. e4' })).toBeInTheDocument();
    second.unmount();
    clearStoredAnalysis();
    render(<AnalysisScreen />);
    expect(openMove()).toHaveTextContent('Initial position');
  });

  it('drops a stored analysis whose moves do not replay', () => {
    sessionStorage.setItem(ANALYSIS_STORAGE_KEY, JSON.stringify({
      version: 1, player: 'player-1', fen: new Chess().fen(), moves: [{ parent: 0, uci: 'e2e5' }], selected: 1,
    }));
    render(<AnalysisScreen />);
    expect(openMove()).toHaveTextContent('Initial position');
    expect(sessionStorage.getItem(ANALYSIS_STORAGE_KEY)).not.toContain('e2e5');
  });

  it('makes each engine line one Tab stop that the arrow keys move along', async () => {
    vi.mocked(ApiClient.analyzePosition).mockResolvedValueOnce({ variant: 'chess', fen: new Chess().fen(), lines: [{
      depth: 12, score_cp: 34, mate: null, moves: [{ uci: 'e2e4', san: 'e4' }, { uci: 'e7e5', san: 'e5' }, { uci: 'g1f3', san: 'Nf3' }],
    }] });
    render(<AnalysisScreen />);
    const first = await screen.findByRole('button', { name: 'Play line 1 to 1. e4' });
    const line = screen.getByRole('group', { name: 'Engine line 1' });
    expect(within(line).getAllByRole('button').map(button => button.tabIndex)).toEqual([0, -1, -1]);
    first.focus();
    fireEvent.keyDown(first, { key: 'ArrowRight' });
    const second = screen.getByRole('button', { name: 'Play line 1 to 1... e5' });
    expect(second).toHaveFocus();
    expect(within(line).getAllByRole('button').map(button => button.tabIndex)).toEqual([-1, 0, -1]);
    fireEvent.keyDown(second, { key: 'End' });
    expect(screen.getByRole('button', { name: 'Play line 1 to 2. Nf3' })).toHaveFocus();
    // The keys moved along the line, not through the game.
    expect(openMove()).toHaveTextContent('Initial position');
  });

  it('folds the annotation tools and remembers when the player opens them', async () => {
    const first = render(<AnalysisScreen />);
    const annotate = () => screen.getByText('Annotate').closest('details')!;
    expect(annotate()).not.toHaveAttribute('open');
    fireEvent.click(screen.getByText('Annotate'));
    await waitFor(() => expect(annotate()).toHaveAttribute('open'));
    first.unmount();
    render(<AnalysisScreen />);
    expect(annotate()).toHaveAttribute('open');
  });

  it('shows the win-probability graph only once two positions have a score', async () => {
    render(<AnalysisScreen />);
    await screen.findByLabelText('Line 1 evaluation +0.20');
    fireEvent.click(screen.getByRole('button', { name: 'Analysis tools' }));
    expect(screen.getByRole('menuitem', { name: 'Show win graph' })).toHaveAttribute('aria-disabled', 'true');
    fireEvent.keyDown(screen.getByRole('menu'), { key: 'Escape' });
    await enterMoves('e4');
    await screen.findByLabelText('Line 1 evaluation +0.20');
    expect(screen.queryByTestId('analysis-graph-ply-0')).not.toBeInTheDocument();
    toolAction('Show win graph');
    expect(await screen.findByTestId('analysis-graph-ply-0')).toBeInTheDocument();
  });

  describe('Explain lines', () => {
    const startFen = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
    const lines: PositionExplanationRead['lines'] = [
      { line_id: 'line-1', rank: 1, score_cp: 41, mate: null, depth: 14, seldepth: 24,
        moves: [{ uci: 'e2e4', san: 'e4' }, { uci: 'e7e5', san: 'e5' }] },
      { line_id: 'line-2', rank: 2, score_cp: 30, mate: null, depth: 13, seldepth: 20,
        moves: [{ uci: 'd2d4', san: 'd4' }, { uci: 'g8f6', san: 'Nf6' }] },
    ];
    const material = { white: 39, black: 39, learner_advantage: 0 };
    const evaluation = (centipawns: number) => ({ status: 'centipawns', source: 'analysis_board_pass', centipawns } as const);
    const explained: PositionExplanationRead = {
      fen: startFen,
      source: 'template',
      fallback_reason: null,
      text: '1.e4 places the pawn in the centre. After 1.d4, Nf6 develops the knight.',
      lines,
      outcome: { kind: 'not_attempted', model: null, reason: null },
      claims: [
        { text: '1.e4 places the pawn in the centre.', evidence_ref: 'line-1', line_id: 'line-1', moves: ['e2e4'],
          sentences: [{ text: '1.e4 places the pawn in the centre.', kind: 'line', detail: 'e4', origin_fen: startFen, moves: ['e2e4'], squares: [], premises: [] }] },
        { text: 'After 1.d4, Nf6 develops the knight.', evidence_ref: 'line-2', line_id: 'line-2', moves: ['d2d4', 'g8f6'],
          sentences: [{ text: 'After 1.d4, Nf6 develops the knight.', kind: 'line', detail: 'd4 Nf6', origin_fen: startFen, moves: ['d2d4', 'g8f6'], squares: [], premises: [] }] },
      ],
      facts: {
        schema_version: 'board-lines-facts/1',
        position: { fen: startFen, side_to_move: 'white', material, evaluation: evaluation(41) },
        lines: lines.map(({ line_id, rank, depth, seldepth, score_cp, moves }) => ({
          line_id, rank, depth, seldepth, wdl: null,
          evaluation: score_cp === null ? { status: 'unknown' } : evaluation(score_cp),
          difference_from_best_cp: rank === 1 || score_cp === null ? null : 41 - score_cp,
          evaluation_change: null, factors: null,
          uci: moves.map(({ uci }) => uci),
          moves: moves.map((move, index) => ({
            ...move, ply: index + 1, mover: index === 0 ? 'learner' : 'opponent',
            side: index === 0 ? 'white' : 'black', piece: move.san === 'Nf6' ? 'knight' : 'pawn',
            check: false, checkmate: false, captures: null, castling: null, promotion: null,
            new_threats: [], evaluation_after: { status: 'unknown' }, material_after: material,
          })),
          outcome: { checks_by_opponent: 0, checks_by_side_to_move: 0, ends_in_checkmate: false,
            ends_in_stalemate: false, first_move_threats: [], material_at_end: material, material_change: 0 },
        })),
      },
    };
    const cited = () => Array.from(document.querySelectorAll('[data-cited="true"]')).map(node => node.textContent);

    it('shows the explanation next to the lines and highlights the moves each claim cites', async () => {
      vi.mocked(ApiClient.explainPosition).mockResolvedValue(explained);
      render(<AnalysisScreen />);
      fireEvent.click(await screen.findByRole('button', { name: 'Explain lines' }));
      const claims = within(await screen.findByRole('list', { name: 'Explanation claims' }));
      expect(ApiClient.explainPosition).toHaveBeenCalledWith({ player_id: 'player-1', fen: startFen }, expect.any(AbortSignal));
      // The board shows exactly the explained lines.
      expect(screen.getByLabelText('Line 2 evaluation +0.30')).toBeInTheDocument();
      expect(cited()).toEqual([]);

      const comparison = claims.getByRole('button', { name: 'Line 2 · d4: Preview line' });
      fireEvent.mouseEnter(comparison);
      expect(cited()).toEqual(['d4', 'Nf6']);
      fireEvent.mouseLeave(comparison);
      expect(cited()).toEqual([]);

      const opening = claims.getByRole('button', { name: 'Line 1 · e4: Preview line' });
      fireEvent.click(opening);
      expect(opening).toHaveAttribute('aria-pressed', 'true');
      expect(cited()).toEqual(['e4']);
      // A layout shift or another hovered claim cannot replace a selected citation.
      fireEvent.mouseEnter(comparison);
      expect(cited()).toEqual(['e4']);
      fireEvent.mouseLeave(comparison);
      expect(cited()).toEqual(['e4']);
      fireEvent.click(opening);
      expect(cited()).toEqual([]);
    });

    it('keeps the explanation wording and pins only a server-linked sentence until dismissed or the position changes', async () => {
      const sentences: SentenceEvidence[] = [
        explained.claims[1].sentences[0],
        { text: 'After 1.d4, e5 wins a pawn.', kind: 'unavailable', detail: null, origin_fen: null, moves: [], squares: [], premises: [] },
        { text: 'There are four knights at the start.', kind: 'fact', detail: 'Two knights on each side.', origin_fen: startFen, moves: [],
          squares: ['b1', 'g1', 'b8', 'g8'], premises: [] },
        { text: 'Look at the position after the move.', kind: 'advice', detail: null, origin_fen: null, moves: [], squares: [], premises: [] },
      ];
      const text = sentences.map(sentence => sentence.text).join(' ');
      vi.mocked(ApiClient.explainPosition).mockResolvedValue({
        ...explained, text: `${explained.claims[0].text} ${text}`,
        claims: [explained.claims[0], { ...explained.claims[1], text, sentences }],
      });
      render(<AnalysisScreen />);
      fireEvent.click(await screen.findByRole('button', { name: 'Explain lines' }));
      const claims = await screen.findByRole('list', { name: 'Explanation claims' });
      const row = within(claims).getAllByRole('listitem')[1];
      expect([...row.querySelectorAll('.sentence-evidence__text')].map(node => node.textContent).join(' ')).toBe(text);
      expect(within(row).getByText('Two knights on each side.')).toBeVisible();

      const requests = vi.mocked(ApiClient.analyzePosition).mock.calls.length;
      // The line sentence first; the fact sentence has its own button.
      const [disclosure, fact] = within(row).getAllByRole('button', { name: 'Show on the board' });
      expect(fact).toHaveAttribute('aria-expanded', 'false');
      vi.useFakeTimers();
      try {
        disclosure.focus();
        fireEvent.click(disclosure);
        act(() => { vi.advanceTimersByTime(PLAYBACK_START_MS + PLAYBACK_STEP_MS); });
        expect(within(row).getByRole('group', { name: 'Example: Evidence for line 2' }))
          .toHaveTextContent('Start of the example. Move 0 of 2.');
      } finally { vi.useRealTimers(); }
      expect(disclosure).toHaveFocus();
      expect(disclosure).toHaveAttribute('aria-expanded', 'true');
      expect(document.getElementById(disclosure.getAttribute('aria-controls')!)).toHaveTextContent('d4 Nf6');
      const clip = within(row).getByRole('group', { name: 'Example: Evidence for line 2' });
      fireEvent.click(within(clip).getByRole('button', { name: 'Next move' }));
      expect(clip).toHaveTextContent('Move 1 of 2: d4.');
      expect(screen.getByText('d4: White pawn')).toBeInTheDocument();
      expect(cited()).toEqual(['d4', 'Nf6']);
      expect(openMove()).toHaveTextContent('Initial position');

      fireEvent.click(disclosure);
      expect(disclosure).toHaveAttribute('aria-expanded', 'false');
      expect(screen.getByText('d2: White pawn')).toBeInTheDocument();
      expect(ApiClient.analyzePosition).toHaveBeenCalledTimes(requests);
      expect(ApiClient.explainPosition).toHaveBeenCalledTimes(1);

      fireEvent.click(disclosure);
      fireEvent.click(within(row).getByRole('button', { name: 'Play example' }));
      fireEvent.click(screen.getByRole('button', { name: 'Play line 1 to 1. e4' }));
      expect(screen.queryByRole('group', { name: 'Example: Evidence for line 2' })).not.toBeInTheDocument();
      expect(openMove()).toHaveAccessibleName('1. e4');
    });

    it.each([
      ['narrator', /Written by your local model/],
      ['mixed', /Some lines are written by your local model/],
    ] as const)('labels %s wording', async (source, label) => {
      vi.mocked(ApiClient.explainPosition).mockResolvedValue({ ...explained, source });
      render(<AnalysisScreen />);
      fireEvent.click(await screen.findByRole('button', { name: 'Explain lines' }));
      expect(await screen.findByText(label)).toBeInTheDocument();
    });

    it('reports a failed explanation without discarding the engine lines', async () => {
      vi.mocked(ApiClient.explainPosition).mockRejectedValue(
        new ApiRequestError('Failed to explain engine lines: Analysis capacity is busy; try again shortly', 503),
      );
      render(<AnalysisScreen />);
      fireEvent.click(await screen.findByRole('button', { name: 'Explain lines' }));
      expect(await screen.findByRole('alert')).toHaveTextContent('Analysis capacity is busy');
      expect(screen.getByLabelText('Line 1 evaluation +0.20')).toBeInTheDocument();
      expect(screen.getByRole('button', { name: 'Explain lines' })).toBeEnabled();
    });

    it('drops an explanation that arrives after the position changed', async () => {
      const pending = Promise.withResolvers<PositionExplanationRead>();
      vi.mocked(ApiClient.explainPosition).mockReturnValue(pending.promise);
      render(<AnalysisScreen />);
      fireEvent.click(await screen.findByRole('button', { name: 'Explain lines' }));
      fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: 'e4' } });
      fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
      await act(async () => { pending.resolve(explained); await pending.promise; });
      await screen.findByRole('button', { name: 'Explain lines' });
      expect(screen.queryByRole('list', { name: 'Explanation claims' })).not.toBeInTheDocument();
    });

    it('aborts the running explanation when the position changes and shows nothing for it', async () => {
      let signal: AbortSignal | undefined;
      vi.mocked(ApiClient.explainPosition).mockImplementation((_data, requestSignal) => {
        signal = requestSignal;
        return new Promise((_resolve, reject) => {
          requestSignal?.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')));
        });
      });
      render(<AnalysisScreen />);
      fireEvent.click(await screen.findByRole('button', { name: 'Explain lines' }));
      await waitFor(() => expect(signal).toBeDefined());
      expect(signal?.aborted).toBe(false);
      fireEvent.change(screen.getByLabelText('Move (UCI or SAN)'), { target: { value: 'e4' } });
      fireEvent.click(screen.getByRole('button', { name: 'Make move' }));
      expect(signal?.aborted).toBe(true);
      await screen.findByRole('button', { name: 'Explain lines' });
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
      expect(screen.queryByText('Explaining the engine lines…')).not.toBeInTheDocument();
      expect(screen.queryByRole('list', { name: 'Explanation claims' })).not.toBeInTheDocument();
    });

    it('aborts the running explanation when the board unmounts', async () => {
      let signal: AbortSignal | undefined;
      vi.mocked(ApiClient.explainPosition).mockImplementation((_data, requestSignal) => {
        signal = requestSignal;
        return new Promise(() => {});
      });
      const { unmount } = render(<AnalysisScreen />);
      fireEvent.click(await screen.findByRole('button', { name: 'Explain lines' }));
      await waitFor(() => expect(signal).toBeDefined());
      unmount();
      expect(signal?.aborted).toBe(true);
    });
  });
});
