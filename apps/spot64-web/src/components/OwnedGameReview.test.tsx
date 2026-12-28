import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import type { Key } from 'chessground/types';
import { Chess } from 'chess.js';
import { AnalysisScreen } from './AnalysisScreen';
import { ApiClient, ApiRequestError } from '../api/client';
import { makeGameReview, reviewComparison, reviewLesson } from './review.test-fixtures';
import type { AnalysisJobRead, AnalysisProgress, GameReviewRead, PlaySessionRead, SparringAttemptRead } from '../api/types';

const boards = vi.hoisted(() => new Map<string, { set: Mock; after?: (from: Key, to: Key) => void }>());
vi.mock('chessground', () => ({ Chessground: (element: Element,
  config: { movable?: { events?: { after?: (from: Key, to: Key) => void } } }) => {
  const board = { set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn(), after: config.movable?.events?.after };
  boards.set(element.getAttribute('data-testid') ?? '', board);
  return board;
} }));

async function reviewTool(name: string) {
  fireEvent.click(await screen.findByRole('button', { name: 'Review tools' }));
  fireEvent.click(screen.getByRole('menuitem', { name }));
}
const mistakes = () => screen.getByRole('region', { name: 'Your mistakes' });
const boardStatus = () => document.querySelector('.owned-game-review .coach-board__foot [role="status"]');
function playSession(overrides: Partial<PlaySessionRead> = {}): PlaySessionRead {
  return {
    id: 'play-1', player_id: 'player-1', game_id: 'new-game', player_color: 'white',
    opponent_config: { provider: 'stockfish', bot_level: '1' }, status: 'active', coach_mode: false,
    assistance_modes: [], clock: null, clock_config: null, opponent_move: null, pgn: '', result: '*', sparring: null,
    ...overrides,
  };
}

function conversionAttempt(overrides: Partial<SparringAttemptRead> = {}): SparringAttemptRead {
  return {
    id: 'attempt-1', play_session_id: 'conversion-1', source_game_id: 'game-1',
    source_review_id: 'review-1', source_position_id: 'position-1', source_analysis_id: 'analysis-1',
    source_ply: 3, source_fen: makeGameReview().moves[2].fen, player_color: 'black', seed: 'server-seed',
    completed_at: null, result: null, outcome: null, verification_status: 'verified', next_review_at: null,
    ...overrides,
  };
}

beforeEach(() => {
  boards.clear();
  localStorage.setItem('spot64_player_id', 'player-1');
  localStorage.setItem('spot64_player_token:player-1', 'secret');
  vi.spyOn(ApiClient, 'getGameReview').mockResolvedValue(makeGameReview());
  vi.spyOn(ApiClient, 'getGameAnalysisStatus').mockResolvedValue({ status: 'completed' });
  vi.spyOn(ApiClient, 'backfillGameReview').mockResolvedValue(makeGameReview({ key_moments: [], session_id: null }));
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); vi.unstubAllGlobals(); localStorage.clear(); });

function liveStream() {
  let controller!: ReadableStreamDefaultController<Uint8Array>;
  return {
    response: new Response(new ReadableStream<Uint8Array>({ start: stream => { controller = stream; } }),
      { headers: { 'Content-Type': 'application/x-ndjson' } }),
    push(status: string, progress?: AnalysisJobRead['progress']) {
      const job: AnalysisJobRead = { id: 'job-1', game_id: 'game-1', status, progress };
      controller.enqueue(new TextEncoder().encode(`${JSON.stringify(job)}\n`));
    },
    close: () => controller.close(),
  };
}

const partialReview: AnalysisProgress = {
  moves_total: 6, moves: [{ ply: 1, band: 'blunder', white_probability: 0.27 }],
  initial_white_probability: 0.5, share: 0.1,
};

describe('owned move-by-move review', () => {
  it.each([
    {
      band: 'sound', before: 'win', after: 'draw', verdict: 'win_to_draw',
      label: 'Exact: winning → drawn',
      difference: "The endgame tables show this move gave away the win; the engine's estimate rated it sound.",
    },
    {
      band: 'inaccuracy', before: 'win', after: 'draw', verdict: 'win_to_draw',
      label: 'Exact: winning → drawn',
      difference: "The endgame tables show this move gave away the win; the engine's estimate rated it only an inaccuracy.",
    },
    {
      band: 'inaccuracy', before: 'win', after: 'win', verdict: 'kept',
      label: 'Exact: still winning',
      difference: null,
    },
    {
      band: 'mistake', before: 'win', after: 'draw', verdict: 'win_to_draw',
      label: 'Exact: winning → drawn',
      difference: null,
    },
    {
      band: 'blunder', before: 'win', after: 'win', verdict: 'kept',
      label: 'Exact: still winning',
      difference: "The endgame tables show this move kept the result; the engine's estimate rated it a blunder.",
    },
    {
      band: 'unscored', before: 'win', after: 'win_but_claimable_draw', verdict: 'win_to_draw',
      label: 'Exact: winning → winning, but drawn if the fifty-move rule is claimed',
      difference: null,
    },
  ] as const)('shows the exact $verdict verdict alongside a $band estimate', async ({ band, before, after, verdict, label, difference }) => {
    const review = makeGameReview();
    const move = review.moves[0];
    move.band = band;
    move.exact = {
      before: { outcome: before, plies_to_zeroing: 23 },
      after: { outcome: after, plies_to_zeroing: after === 'draw' ? null : 28 },
      verdict,
      source: 'tables',
    };
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    render(<AnalysisScreen gameId="game-1" initialPly={1} />);
    const exact = await screen.findByText(label);
    expect(exact).toBeVisible();
    expect(screen.getByTestId('review-move-1')).toHaveAttribute('data-band', band);
    if (difference) {
      const sentence = screen.getByText(difference);
      expect(sentence).toBeVisible();
      expect(exact.compareDocumentPosition(sentence)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    } else {
      expect(screen.queryByText(/The endgame tables show this move/)).not.toBeInTheDocument();
    }
    fireEvent.click(screen.getByTestId('review-move-2'));
    expect(screen.queryByText(label)).not.toBeInTheDocument();
    expect(screen.queryByText(/The endgame tables show this move/)).not.toBeInTheDocument();
  });

  it('looks a six-piece move up online only when asked', async () => {
    const review = makeGameReview();
    const move = review.moves[0];
    move.source_fen = '4k3/r7/P7/8/8/8/p7/R3K3 w - - 0 1';
    move.fen = '4k3/r7/P7/8/8/8/R7/4K3 b - - 0 1';
    move.band = 'sound';
    move.exact = null;
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    const lookUp = vi.spyOn(ApiClient, 'lookUpExactMoveOnline').mockResolvedValue({
      before: { outcome: 'win', plies_to_zeroing: 19 },
      after: { outcome: 'draw', plies_to_zeroing: null },
      verdict: 'win_to_draw',
      source: 'online',
    });
    render(<AnalysisScreen gameId="game-1" initialPly={1} />);
    const button = await screen.findByRole('button', { name: 'Send this move’s positions to look up the result online' });
    expect(lookUp).not.toHaveBeenCalled();
    fireEvent.click(button);
    expect(await screen.findByText('Exact (online): winning → drawn')).toBeVisible();
    expect(lookUp).toHaveBeenCalledExactlyOnceWith('game-1', 1);
    expect(screen.getByText("The endgame tables show this move gave away the win; the engine's estimate rated it sound.")).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Send this move’s positions to look up the result online' })).not.toBeInTheDocument();
    // A full board is never offered for lookup.
    fireEvent.click(screen.getByTestId('review-move-2'));
    expect(screen.queryByRole('button', { name: 'Send this move’s positions to look up the result online' })).not.toBeInTheDocument();
  });

  it.each([
    [502, 'exact_online_failed', "Couldn't look up the exact result online. The online endgame tables did not answer. Try again later."],
    [422, 'exact_online_not_covered', "Couldn't look up the exact result online. The online tables have no exact result for this move."],
    [422, 'exact_online_near_fifty_move_limit', "Couldn't look up the exact result online. The result depends on the fifty-move rule by a single move, so it is not shown."],
    [422, 'exact_online_near_seventy_five_move_limit', "Couldn't look up the exact result online. The result depends on the seventy-five-move rule by a single move, so it is not shown."],
  ])('shows why an online lookup gave no result (%i %s)', async (status, code, words) => {
    const review = makeGameReview();
    const move = review.moves[0];
    move.source_fen = '4k3/r7/P7/8/8/8/p7/R3K3 w - - 0 1';
    move.fen = '4k3/r7/P7/8/8/8/R7/4K3 b - - 0 1';
    move.exact = null;
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    vi.spyOn(ApiClient, 'lookUpExactMoveOnline').mockRejectedValue(new ApiRequestError('lookup refused', status, code));
    render(<AnalysisScreen gameId="game-1" initialPly={1} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Send this move’s positions to look up the result online' }));
    expect(await screen.findByText(words)).toBeVisible();
    expect(screen.queryByText(/^Exact/)).not.toBeInTheDocument();
    // The player may try again; nothing is retried without a click.
    expect(screen.getByRole('button', { name: 'Send this move’s positions to look up the result online' })).toBeEnabled();
  });

  it('replays only the chosen sentence from before the move and restores the selected game ply', async () => {
    const review = makeGameReview();
    const move = review.moves[2];
    const explanation = reviewComparison(move.source_fen);
    const explain = vi.spyOn(ApiClient, 'explainReviewMove').mockResolvedValue(explanation);
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Explain my move');
    const played = within(await screen.findByRole('group', { name: 'You played' }));
    const preferred = within(screen.getByRole('group', { name: 'Better move' }));

    fireEvent.click(played.getByRole('button', { name: 'Show on the board' }));
    expect(played.getByText('Bc4 attacks f7.')).toBeVisible();
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: move.source_fen }));

    const opener = preferred.getByRole('button', { name: 'Show on the board' });
    fireEvent.click(opener);
    expect(played.queryByText('Bc4 attacks f7.')).not.toBeInTheDocument();
    const clip = within(preferred.getByRole('group', { name: 'Example: Evidence: Better move' }));
    expect(clip.getByRole('status')).toHaveTextContent('Move 0 of 1');
    fireEvent.click(clip.getByRole('button', { name: 'Next move' }));
    const expected = new Chess(move.source_fen).move('Nf3').after;
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: expected }));
    expect(clip.getByRole('button', { name: 'Next move' })).toBeDisabled();
    fireEvent.click(clip.getByRole('button', { name: 'Return to game' }));
    expect(opener).toHaveFocus();
    expect(boardStatus()).toHaveTextContent('2. Bc4');
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: move.fen }));

    fireEvent.click(opener);
    fireEvent.click(screen.getByTestId('review-move-4'));
    expect(screen.queryByRole('button', { name: 'Hide on the board' })).not.toBeInTheDocument();
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: review.moves[3].fen }));
    expect(explain).toHaveBeenCalledExactlyOnceWith('game-1', 3);
  });

  it('copies and starts play from the displayed board while explaining 10...Qxf2+', async () => {
    const fen = 'rnb1k2r/pp3ppp/8/3pP3/1b1P3q/8/P1P1KQPP/R1B2BNR b kq - 4 10';
    const chess = new Chess(fen);
    const capture = chess.move('Qxf2+');
    const recapture = chess.move('Kxf2');
    const review = makeGameReview({ initial_fen: fen, owner_color: 'black', key_moments: [] });
    review.moves = [capture, recapture].map((move, i) => ({
      ...review.moves[i], fen: move.after, source_fen: move.before, san: move.san, move_uci: move.lan,
      mover: move.color === 'b' ? 'black' : 'white', is_owner_move: move.color === 'b',
    }));
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    const line = { rank: 1, line_id: 'line-1', score_cp: 10, mate: null, depth: 1, seldepth: 1,
      moves: [{ san: recapture.san, uci: recapture.lan }] };
    vi.spyOn(ApiClient, 'analyzePosition').mockResolvedValue({ variant: 'chess', fen: capture.after, lines: [line] });
    vi.spyOn(ApiClient, 'explainPosition').mockResolvedValue({
      fen: capture.after, source: 'template', fallback_reason: null, text: 'White takes back.', lines: [line],
      facts: {
        schema_version: 'board-lines-facts/1',
        position: { fen: capture.after, side_to_move: 'white', material: { white: 25, black: 34, learner_advantage: -9 },
          evaluation: { status: 'centipawns', source: 'analysis_board_pass', centipawns: 10 } },
        lines: [{
          line_id: line.line_id, rank: line.rank, depth: line.depth, seldepth: line.seldepth, uci: [recapture.lan],
          evaluation: { status: 'centipawns', source: 'analysis_board_pass', centipawns: 10 },
          difference_from_best_cp: 0, evaluation_change: null, factors: null, wdl: null,
          moves: [{ uci: recapture.lan, san: recapture.san, ply: 1, piece: 'king', mover: 'learner', side: 'white',
            captures: { piece: 'queen', colour: 'black', square: 'f2' }, castling: null, promotion: null,
            check: false, checkmate: false, new_threats: [], evaluation_after: { status: 'unknown' },
            material_after: { white: 25, black: 25, learner_advantage: 0 } }],
          outcome: { checks_by_opponent: 0, checks_by_side_to_move: 0, ends_in_checkmate: false, ends_in_stalemate: false,
            first_move_threats: [], material_at_end: { white: 25, black: 25, learner_advantage: 0 }, material_change: 9 },
        }],
      },
      claims: [{ line_id: line.line_id, evidence_ref: line.line_id, moves: [recapture.lan], text: 'White takes back.',
        sentences: [{ kind: 'line', text: 'White takes back.', detail: recapture.san, origin_fen: capture.after, moves: [recapture.lan], squares: [], premises: [] }] }],
      outcome: { kind: 'not_attempted', model: null, reason: null },
    });
    const explain = vi.spyOn(ApiClient, 'explainReviewMove').mockResolvedValue({
      lesson: null, lesson_threat: null, review_id: 'review-1', source_fen: fen,
      played: { analysis_id: 'after', explanation: 'White takes back.', moves: [
        { uci: capture.lan, san: capture.san }, { uci: recapture.lan, san: recapture.san },
      ], outcome: { kind: 'not_attempted', model: null, reason: null },
        sentences: [{ kind: 'line', text: 'White takes back.', detail: recapture.san, origin_fen: fen, moves: [capture.lan, recapture.lan], squares: [], premises: [] }] },
      preferred: { analysis_id: 'before', explanation: 'Black gives check.', moves: [{ uci: 'h4e4', san: 'Qe4+' }],
        outcome: { kind: 'not_attempted', model: null, reason: null },
        sentences: [{ kind: 'line', text: 'Black gives check.', detail: 'Qe4+', origin_fen: fen, moves: ['h4e4'], squares: [], premises: [] }] },
    });
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
    const createGame = vi.spyOn(ApiClient, 'createGame').mockResolvedValue({ id: 'new-game', variant: 'chess', pgn: '', result: '*', white: 'White', black: 'Black' });
    const session = playSession();
    vi.spyOn(ApiClient, 'createPlaySession').mockResolvedValue(session);
    const onPlay = vi.fn();
    render(<AnalysisScreen gameId="game-1" onPlayFromHere={onPlay} />);
    fireEvent.click(await screen.findByTestId('review-move-1'));
    expect(explain).not.toHaveBeenCalled();
    await reviewTool('Explain my move');
    const played = await screen.findByRole('group', { name: 'You played' });
    const preferred = screen.getByRole('group', { name: 'Better move' });
    expect(within(played).getByText('White takes back.')).toBeVisible();
    expect(played.querySelector('details')!.open).toBe(false);
    expect(preferred.querySelector('details')!.open).toBe(false);
    fireEvent.click(within(played).getByText('Show moves on the board'));
    fireEvent.click(within(preferred).getByText('Show moves on the board'));
    fireEvent.click(screen.getByRole('switch', { name: 'Engine' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Explain lines' }));
    const claim = await screen.findByRole('button', { name: /^Line 1 · Kxf2/ });
    fireEvent.click(claim);
    expect(claim).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByTestId('review-move-1'));
    expect(claim).toHaveAttribute('aria-pressed', 'false');
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: capture.after }));
    fireEvent.click(claim);
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: recapture.after }));
    // A line explanation has its own example: it starts from the position the line explains.
    const claimExample = screen.getByRole('group', { name: 'Example: Line 1 · Kxf2' });
    expect(within(claimExample).getByRole('button', { name: 'Previous move' })).toBeDisabled();
    expect(claimExample).toHaveTextContent('1-move example.');
    fireEvent.click(within(claimExample).getByRole('button', { name: 'Next move' }));
    expect(claimExample).toHaveTextContent('Move 1 of 1: Kxf2.');
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: recapture.after }));
    fireEvent.click(within(preferred).getByRole('button', { name: 'Show 10… Qe4+' }));
    expect(claim).toHaveAttribute('aria-pressed', 'false');
    for (const [name, expectedFen, side, label] of [
      ['Before your move', fen, 'black', 'Before your move'],
      ['Show 11. Kxf2', recapture.after, 'black', 'Preview after 11. Kxf2'],
      ['Show 10… Qe4+', new Chess(fen).move('Qe4+').after, 'white', 'Preview after 10... Qe4+'],
      ['Return to game', capture.after, 'white', '10... Qxf2+'],
    ]) {
      fireEvent.click(await screen.findByRole('button', { name }));
      expect(boardStatus()).toHaveTextContent(label);
      expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: expectedFen }));
      await reviewTool('Copy position (FEN)');
      expect(writeText).toHaveBeenLastCalledWith(expectedFen);
      await reviewTool('Play from here');
      await waitFor(() => expect(onPlay).toHaveBeenLastCalledWith(session, expectedFen));
      expect(createGame).toHaveBeenLastCalledWith(expect.objectContaining({
        owner_color: side, pgn: `[FEN "${expectedFen}"]\n[SetUp "1"]\n\n`,
      }));
    }
    // The example beside "You played" steps through the line and gives the game position back.
    const example = within(played).getByRole('group', { name: 'Example: You played' });
    fireEvent.click(within(example).getByRole('button', { name: 'Next move' }));
    fireEvent.click(within(example).getByRole('button', { name: 'Next move' }));
    expect(example).toHaveTextContent('Move 2 of 2: Kxf2.');
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: recapture.after }));
    fireEvent.click(within(example).getByRole('button', { name: 'Replay' }));
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen }));
    fireEvent.click(within(example).getByRole('button', { name: 'Pause' }));
    fireEvent.click(screen.getByRole('button', { name: 'Return to game' }));
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: capture.after }));
    expect(example).toHaveTextContent('2-move example.');
    fireEvent.click(screen.getByTestId('review-move-2'));
    expect(screen.queryByRole('region', { name: 'Move explanation' })).not.toBeInTheDocument();
    expect(explain).toHaveBeenCalledExactlyOnceWith('game-1', 1);
  });

  it('confirms the actual game title and deletes exactly once before returning to history', async () => {
    const { promise, resolve } = Promise.withResolvers<{ deleted_game_ids: string[]; deleted_session_ids: string[] }>();
    vi.spyOn(ApiClient, 'getGame').mockResolvedValue({
      id: 'game-1', white: 'player-1', black: 'Ada', result: '1-0', variant: 'chess', pgn: '',
    });
    const deleteGame = vi.spyOn(ApiClient, 'deleteGame').mockReturnValue(promise);
    const onGameDeleted = vi.fn();
    render(<AnalysisScreen gameId="game-1" onGameDeleted={onGameDeleted} />);
    await reviewTool('Delete game');
    const dialog = await screen.findByRole('dialog', { name: 'Delete game?' });
    expect(dialog).toHaveAccessibleDescription('You (White) vs Ada');
    expect(deleteGame).not.toHaveBeenCalled();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(deleteGame).not.toHaveBeenCalled();
    await reviewTool('Delete game');
    const confirmation = await screen.findByRole('dialog');
    fireEvent.click(within(confirmation).getByRole('button', { name: 'Permanently delete' }));
    expect(within(confirmation).getByRole('button', { name: 'Deleting…' })).toBeDisabled();
    expect(within(confirmation).getByRole('button', { name: 'Cancel' })).toBeDisabled();
    expect(within(confirmation).getByRole('button', { name: 'Close dialog' })).toBeDisabled();
    fireEvent(confirmation, new Event('cancel', { cancelable: true }));
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(onGameDeleted).not.toHaveBeenCalled();
    expect(deleteGame).toHaveBeenCalledExactlyOnceWith('game-1');
    await act(async () => resolve({ deleted_game_ids: ['game-1'], deleted_session_ids: [] }));
    expect(onGameDeleted).toHaveBeenCalledExactlyOnceWith(['game-1']);
    expect(screen.getByText('Game deleted.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Review tools' })).not.toBeInTheDocument();
  });

  it('keeps the owned game review visible when deletion is refused', async () => {
    vi.spyOn(ApiClient, 'getGame').mockResolvedValue({
      id: 'game-1', white: 'Alice', black: 'Bob', result: '1-0', variant: 'chess', pgn: '',
    });
    const deletion = vi.spyOn(ApiClient, 'deleteGame').mockRejectedValue(new Error('Game deletion was refused.'));
    const onGameDeleted = vi.fn();
    render(<AnalysisScreen gameId="game-1" onGameDeleted={onGameDeleted} />);
    await reviewTool('Delete game');
    const dialog = await screen.findByRole('dialog');
    fireEvent.click(within(dialog).getByRole('button', { name: 'Permanently delete' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Game deletion was refused.');
    expect(onGameDeleted).not.toHaveBeenCalled();
    expect(deletion).toHaveBeenCalledOnce();
    fireEvent.click(within(dialog).getByRole('button', { name: 'Cancel' }));
    expect(screen.getByTestId('review-board')).toBeInTheDocument();
    await reviewTool('Delete game');
    expect(await screen.findByRole('button', { name: 'Permanently delete' })).toBeEnabled();
  });

  it.each([0, 3])('starts conversion at selected ply %s without supplying FEN or the selected mover colour', async ply => {
    const review = makeGameReview({ owner_color: 'black', initial_sparring_eligible: true });
    review.moves[2].sparring_eligible = true;
    review.moves[2].is_owner_move = false;
    const attempt = conversionAttempt({ source_ply: ply, source_fen: ply === 0 ? review.initial_fen : review.moves[2].fen });
    const session = playSession({ id: attempt.play_session_id, game_id: 'custom-game', player_color: 'black',
      opponent_config: { provider: 'stockfish', bot_level: '8' }, sparring: attempt });
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    vi.spyOn(ApiClient, 'getBots').mockResolvedValue([
      { level: 1, name: 'Beginner', description: 'Friendly' }, { level: 8, name: 'Expert', description: 'Strong' },
    ]);
    vi.spyOn(ApiClient, 'createPlaySession').mockResolvedValue(session);
    const createGame = vi.spyOn(ApiClient, 'createGame');
    const onPlay = vi.fn();
    const route = window.location.pathname;
    window.history.replaceState(null, '', route + '?ply=' + ply);
    render(<AnalysisScreen gameId="game-1" initialPly={ply} onPlayFromHere={onPlay} />);
    await reviewTool('Practise this win');
    window.history.replaceState(null, '', route);
    fireEvent.change(await screen.findByRole('combobox', { name: 'Bot level' }), { target: { value: '8' } });
    fireEvent.click(screen.getByRole('button', { name: 'Start practice' }));
    await waitFor(() => expect(onPlay).toHaveBeenCalledWith(session, attempt.source_fen));
    expect(ApiClient.createPlaySession).toHaveBeenCalledTimes(1);
    expect(ApiClient.createPlaySession).toHaveBeenCalledWith({
      player_id: 'player-1', opponent_config: { provider: 'stockfish', bot_level: '8' },
      sparring_source: { game_id: 'game-1', ply },
    });
    expect(createGame).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Review tools' })).toBeInTheDocument();
  });

  it('retains historical outcome, provenance and due date on the selected source after remount', async () => {
    const review = makeGameReview();
    review.moves[2].sparring = conversionAttempt({
      verification_status: 'historical', completed_at: '2026-11-19T10:00:00Z',
      result: '1/2-1/2', outcome: 'draw', next_review_at: '2026-11-20T10:00:00Z',
    });
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    const view = render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Practise this win');
    expect(await screen.findByRole('dialog', { name: 'Practise this win' })).toHaveTextContent('1/2-1/2');
    fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }));
    fireEvent.click(screen.getByRole('button', { name: 'First' }));
    fireEvent.click(screen.getByRole('button', { name: 'Review tools' }));
    expect(screen.queryByRole('menuitem', { name: 'Practise this win' })).not.toBeInTheDocument();
    view.unmount();
    render(<AnalysisScreen gameId="game-1" initialPly={3} />);
    await reviewTool('Practise this win');
    const result = await screen.findByRole('dialog', { name: 'Practise this win' });
    expect(within(result).getByText('You drew · 1/2-1/2 (not verified)')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Continue win practice' })).not.toBeInTheDocument();
  });

  it('resumes the retained active conversion via its session id after reloading review', async () => {
    const review = makeGameReview();
    review.moves[2].sparring = conversionAttempt();
    const attempt = review.moves[2].sparring;
    const session = playSession({ id: attempt.play_session_id, game_id: 'custom-game', player_color: 'black',
      opponent_config: {}, sparring: attempt });
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    vi.spyOn(ApiClient, 'getPlaySession').mockResolvedValue(session);
    const create = vi.spyOn(ApiClient, 'createPlaySession');
    const onPlay = vi.fn();
    const view = render(<AnalysisScreen gameId="game-1" initialPly={3} onPlayFromHere={onPlay} />);
    await reviewTool('Practise this win');
    expect(await screen.findByRole('button', { name: 'Continue win practice' })).toBeEnabled();
    view.unmount();
    render(<AnalysisScreen gameId="game-1" initialPly={3} onPlayFromHere={onPlay} />);
    await reviewTool('Practise this win');
    fireEvent.click(await screen.findByRole('button', { name: 'Continue win practice' }));
    await waitFor(() => expect(onPlay).toHaveBeenCalledWith(session, attempt.source_fen));
    expect(ApiClient.getPlaySession).toHaveBeenCalledWith('conversion-1');
    expect(create).not.toHaveBeenCalled();
  });

  it('selects display-only good moments without replacing mistake retries', async () => {
    const review = makeGameReview();
    review.good_moments = [{
      ply: 7, san: 'Qxf7#', skill_id: 'threat_processing.missed_check',
      explanation: 'The stored source analysis proves mate.', line: ['h5f7'],
    }];
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    render(<AnalysisScreen gameId="game-1" />);
    fireEvent.click(await screen.findByTestId('review-move-7'));
    expect(mistakes()).toHaveTextContent('The stored source analysis proves mate.');
    expect(screen.getByTestId('review-move-7')).toHaveAttribute('aria-current', 'step');
    await waitFor(() => expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(
      expect.objectContaining({ fen: review.moves[6].fen }),
    ));
    fireEvent.click(within(mistakes()).getByRole('radio', { name: /^2[.] Bc4/ }));
    expect(screen.getByRole('button', { name: /^Retry$/ })).toBeInTheDocument();
  });

  it.each([[3, 3], [999, 7], [Number.NaN, 0], [-1, 0]])('opens a linked source ply %s safely at %s', async (initialPly, expectedPly) => {
    render(<AnalysisScreen gameId="game-1" initialPly={initialPly} />);
    await screen.findByTestId('review-move-list');
    expect(screen.getByTestId(`review-graph-ply-${expectedPly}`)).toHaveAttribute('aria-pressed', 'true');
  });

  it('marks a key moment whose engine has no passing result, and keeps its retry', async () => {
    const review = makeGameReview();
    review.key_moments[0].provisional = true;
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    render(<AnalysisScreen gameId="game-1" />);
    await screen.findByRole('radio', { name: '2. Bc4 (provisional), Inaccuracy' });
    const area = within(mistakes());
    expect(area.getByRole('heading', { level: 4 })).toHaveTextContent('2. Bc4 (provisional) Inaccuracy');
    expect(screen.getByText('How this works').closest('details')).toHaveTextContent('passed Spot64’s accuracy check');
    expect(area.getByRole('button', { name: /^Retry$/ })).toBeEnabled();
  });


  it('continues graph arrow navigation from the current selection while focus stays on one point', async () => {
    const review = makeGameReview();
    render(<AnalysisScreen gameId="game-1" />);
    const point = await screen.findByTestId('review-graph-ply-0');
    fireEvent.keyDown(point, { key: 'Enter' });
    point.focus();
    await waitFor(() => expect(boards.get('review-board')).toBeDefined());
    for (const move of review.moves) {
      fireEvent.keyDown(point, { key: 'ArrowRight' });
      expect(screen.getByTestId(`review-graph-ply-${move.ply}`)).toHaveAttribute('aria-pressed', 'true');
      expect(screen.getByTestId(`review-move-${move.ply}`)).toHaveAttribute('aria-current', 'step');
      expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: move.fen }));
    }
    expect(point).toHaveFocus();
    fireEvent.keyDown(point, { key: 'ArrowRight' });
    expect(screen.getByTestId('review-graph-ply-7')).toHaveAttribute('aria-pressed', 'true');
    fireEvent.keyDown(point, { key: 'ArrowLeft' });
    fireEvent.keyDown(point, { key: 'ArrowLeft' });
    expect(screen.getByTestId('review-graph-ply-5')).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByTestId('review-move-5')).toHaveAttribute('aria-current', 'step');
  });

  it('links every move, including unflagged mate, to the board, graph and markers', async () => {
    const review = makeGameReview();
    render(<AnalysisScreen gameId="game-1" />);
    await screen.findByTestId('review-move-list');
    expect(boardStatus()).toHaveTextContent('Before 2. Bc4.');
    await waitFor(() => expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: review.moves[2].source_fen })));
    for (const move of review.moves) {
      fireEvent.click(screen.getByTestId(`review-move-${move.ply}`));
      expect(screen.getByTestId(`review-move-${move.ply}`)).toHaveAttribute('aria-current', 'step');
      expect(screen.getByTestId(`review-graph-ply-${move.ply}`)).toHaveAttribute('aria-pressed', 'true');
      expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: move.fen }));
    }
    expect(boardStatus()).toHaveTextContent('4. Qxf7#');
    fireEvent.click(within(mistakes()).getByRole('radio', { name: /^2[.] Bc4/ }));
    expect(screen.getByTestId('review-move-3')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByTestId('review-graph-ply-3')).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(screen.getByTestId('review-graph-ply-4'));
    expect(screen.getByTestId('review-move-4')).toHaveAttribute('aria-current', 'step');
    await waitFor(() => expect(boards.get('review-board')).toBeDefined());
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: review.moves[3].fen }));
    fireEvent.keyDown(screen.getByTestId('review-graph-ply-0'), { key: 'Enter' });
    expect(boardStatus()).toHaveTextContent('Start of the game.');
    fireEvent.click(screen.getByRole('button', { name: 'Last' }));
    expect(screen.getByTestId('review-move-7')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
  });

  it('shows the position the engine scores while it is on, and compares the moves again on request', async () => {
    const review = makeGameReview();
    render(<AnalysisScreen gameId="game-1" />);
    await screen.findByTestId('review-move-list');
    expect(boardStatus()).toHaveTextContent('Before 2. Bc4.');
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { ...navigator, clipboard: { writeText } });
    await reviewTool('Copy position (FEN)');
    expect(writeText).toHaveBeenLastCalledWith(review.moves[2].source_fen);
    fireEvent.click(screen.getByRole('switch', { name: 'Engine' }));
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: review.moves[2].fen }));
    fireEvent.click(screen.getByRole('button', { name: 'Compare moves' }));
    expect(screen.getByRole('switch', { name: 'Engine' })).not.toBeChecked();
    expect(boardStatus()).toHaveTextContent('Before 2. Bc4.');
  });

  it('shows your accuracy and distinguishes the grade of an individual move', async () => {
    render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByTestId('review-accuracy')).toHaveTextContent('95.7%');
    expect(screen.queryByTestId('review-band-counts')).not.toBeInTheDocument();
    expect(screen.getByTestId('review-move-1')).toHaveTextContent('Your move');
    expect(screen.getByTestId('review-move-2')).toHaveTextContent('Opponent move');
    expect(screen.getByTestId('review-move-3')).toHaveAccessibleName(/Your move · inaccuracy/);
    expect(screen.getByTestId('review-graph-ply-3')).toHaveAccessibleName('2. Bc4, inaccuracy, 40.0% White win probability, retry');
    expect(screen.getByTestId('review-move-5')).toHaveTextContent('Your move');
    expect(screen.getByTestId('review-graph-ply-5')).toHaveAccessibleName(/probability unavailable/);
    expect(screen.getByText('How this works').closest('details')).not.toHaveAttribute('open');
  });

  it('marks only-moves by either side', async () => {
    const review = makeGameReview();
    vi.mocked(ApiClient.getGameReview).mockResolvedValue({ ...review, moves: review.moves.map(move => ({
      ...move, best_gap: move.ply === 5 ? null : 0.4, only_move: move.ply === 5 ? null : move.ply === 6 || move.ply === 7,
    })) });
    render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByTestId('review-move-7')).toHaveTextContent('□');
    expect(screen.getByTestId('review-move-7')).toHaveTextContent('Your move · Only move');
    expect(screen.getByTestId('review-move-6')).toHaveTextContent('Opponent move · Only move');
    expect(screen.getByTestId('review-move-1')).not.toHaveTextContent('□');
    expect(screen.getByText('How this works')).toBeInTheDocument();
  });

  it('keeps the graph White-perspective for a Black owner and uses only the server owner summary', async () => {
    const review = makeGameReview();
    vi.mocked(ApiClient.getGameReview).mockResolvedValue({ ...review, owner_color: 'black', accuracy: 80,
      scored_moves: 2, total_owner_moves: 3,
      moves: review.moves.map(move => ({ ...move, is_owner_move: move.mover === 'black', band: move.mover === 'black' ? 'sound' : null })),
    });
    render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByTestId('review-accuracy')).toHaveTextContent('80.0%');
    expect(screen.getByTestId('review-graph-ply-7')).toHaveAccessibleName(/100.0% White win probability/);
    await waitFor(() => expect(boards.get('review-board')?.set).toHaveBeenLastCalledWith(expect.objectContaining({ orientation: 'black' })));
    expect(screen.getByTestId('review-move-1')).toHaveTextContent('Opponent move');
  });

  it('does not infer an unknown owner or present unavailable accuracy as zero', async () => {
    const review = makeGameReview();
    vi.mocked(ApiClient.getGameReview).mockResolvedValue({ ...review, owner_color: null, accuracy: null,
      moves: review.moves.map(move => ({ ...move, is_owner_move: false, band: null })), key_moments: [], session_id: null,
    });
    render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByTestId('review-unknown-owner')).toHaveTextContent('This game doesn’t say which side you played');
    expect(screen.queryByTestId('review-accuracy')).not.toBeInTheDocument();
    expect(screen.getByTestId('review-move-1')).toHaveTextContent('White');
    expect(screen.queryByRole('button', { name: /^Retry$/ })).not.toBeInTheDocument();
  });

  it.each([true, false])('shows no empty list of mistakes, and a graph only with scores (analysed: %s)', async analysed => {
    const review = makeGameReview();
    vi.mocked(ApiClient.getGameReview).mockResolvedValue({ ...review, key_moments: [], good_moments: [],
      moves: review.moves.map(move => ({ ...move, band: analysed && move.is_owner_move ? 'sound' : null,
        white_probability: analysed ? move.white_probability : null })) });
    if (!analysed) vi.mocked(ApiClient.getGameAnalysisStatus).mockResolvedValue({ status: 'not_analysed' });
    render(<AnalysisScreen gameId="game-1" />);
    await screen.findByTestId('review-move-list');
    if (!analysed) expect(await screen.findByRole('button', { name: 'Analyse game' })).toBeVisible();
    expect(screen.queryByText('Your mistakes', { selector: 'h3' })).not.toBeInTheDocument();
    expect(screen.queryAllByText('White win probability')).toHaveLength(analysed ? 1 : 0);
    expect(screen.queryAllByTestId('review-accuracy')).toHaveLength(analysed ? 1 : 0);
  });

  it('says why an old game without a side offers no analysis', async () => {
    const review = makeGameReview();
    vi.mocked(ApiClient.getGameReview).mockResolvedValue({ ...review, owner_color: null, accuracy: null, scored_moves: 0,
      moves: review.moves.map(move => ({ ...move, is_owner_move: false, band: null })), key_moments: [], session_id: null });
    vi.mocked(ApiClient.getGameAnalysisStatus).mockResolvedValue({ status: 'not_analysed' });
    render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByTestId('review-unknown-owner')).toHaveTextContent('You can still replay it.');
    expect(screen.queryByRole('button', { name: 'Analyse game' })).not.toBeInTheDocument();
  });

  it('offers explicit review-only backfill and then GETs the learning context separately', async () => {
    const review = makeGameReview();
    vi.mocked(ApiClient.getGameReview).mockResolvedValueOnce({ ...review, backfill_required: true, accuracy: null,
      scored_moves: 0, moves: review.moves.map(move => ({ ...move, loss: null, white_probability: null,
        band: move.is_owner_move ? 'unscored' : null })), key_moments: [], session_id: null,
    }).mockResolvedValue(review);
    render(<AnalysisScreen gameId="game-1" />);
    await screen.findByTestId('review-move-list');
    expect(ApiClient.backfillGameReview).not.toHaveBeenCalled();
    expect(screen.getByTestId('review-move-list').children).toHaveLength(7);
    expect(screen.getByTestId('review-accuracy')).toHaveTextContent('Accuracy needs more checked moves');
    await reviewTool('Check missing moves');
    await screen.findByTestId('review-key-moment-3');
    expect(ApiClient.backfillGameReview).toHaveBeenCalledTimes(1);
    expect(ApiClient.backfillGameReview).toHaveBeenCalledWith('game-1');
    expect(ApiClient.getGameReview).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByRole('button', { name: 'Review tools' }));
    expect(screen.queryByRole('menuitem', { name: 'Check missing moves' })).not.toBeInTheDocument();
  });

  it('words a single used attempt in the singular', async () => {
    const review = makeGameReview();
    review.key_moments[0].attempts_used = 1;
    review.key_moments[0].attempts_remaining = 2;
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByText('Retry')).toBeInTheDocument();
  });

  it('records a retry as helped, because the better move was on the screen', async () => {
    const review = makeGameReview();
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    const record = vi.spyOn(ApiClient, 'recordLessonAttempt').mockResolvedValue({ id: 'attempt', success: true, grading_status: 'verified', profile_update_result: 'applied', attempts_used: 1, judged_by: 'engine', reply_uci: null });
    render(<AnalysisScreen gameId="game-1" />);
    const retry = await screen.findByRole('button', { name: /^Retry$/ });
    expect(mistakes()).toHaveTextContent('Better move: 2. Nf3');
    fireEvent.click(retry);
    await act(async () => { boards.get('review-board')!.after!('g1', 'f3'); });
    await waitFor(() => expect(record).toHaveBeenCalledWith(expect.objectContaining({ hints_used: 1, submitted_move: 'g1f3' })));
  });

  it('keeps the retry open when Escape closes the note over it', async () => {
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(makeGameReview());
    render(<AnalysisScreen gameId="game-1" />);
    fireEvent.click(await screen.findByRole('button', { name: /^Retry$/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Note what you planned' }));
    fireEvent.keyDown(screen.getByRole('textbox', { name: 'What did you plan to play?' }), { key: 'Escape' });
    expect(screen.getByRole('button', { name: 'Close retry' })).toBeInTheDocument();
  });

  it('starts retry at server lifetime counts and cannot reset the final attempt by reopening', async () => {
    const review = makeGameReview();
    review.key_moments[0].attempts_used = 2;
    review.key_moments[0].attempts_remaining = 1;
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    const record = vi.spyOn(ApiClient, 'recordLessonAttempt').mockResolvedValue({ id: 'attempt', success: false, grading_status: 'verified', profile_update_result: 'applied', attempts_used: 3, judged_by: 'engine', reply_uci: null });
    render(<AnalysisScreen gameId="game-1" />);
    fireEvent.click(await screen.findByRole('button', { name: /^Retry$/ }));
    const retry = screen.getByTestId('critical-moment-review');
    expect(retry).toHaveTextContent('Last try.');
    expect(retry).toHaveTextContent('Consider your knight.');
    fireEvent.click(screen.getByTestId('request-next-hint'));
    expect(screen.getByTestId('hint-2')).toHaveTextContent('Try Nf3.');
    fireEvent.click(screen.getByRole('button', { name: 'Close retry' }));
    fireEvent.click(screen.getByRole('button', { name: /^Retry$/ }));
    expect(screen.getByTestId('critical-moment-review')).toHaveTextContent('Last try.');
    expect(screen.getByTestId('hint-2')).toHaveTextContent('Try Nf3.');
    await act(async () => { boards.get('review-board')!.after!('g1', 'f3'); });
    await waitFor(() => expect(record).toHaveBeenCalledWith(expect.objectContaining({ session_id: 'study-1', lesson_id: 'opportunity-1', source_kind: 'persisted_opportunity', hints_used: 3 })));
    expect(screen.getByTestId('mistake')).toHaveTextContent('Better move: 2. Nf3');
    fireEvent.click(within(mistakes()).getByRole('button', { name: 'Finish retry' }));
    expect(within(mistakes()).queryByRole('button', { name: /^Retry$/ })).not.toBeInTheDocument();
    fireEvent.click(screen.getByTestId('review-move-3'));
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: review.moves[2].fen }));
  });

  it('preserves Correct and the recorded result panel after success on the last lifetime attempt', async () => {
    const review = makeGameReview();
    review.key_moments[0].attempts_used = 2;
    review.key_moments[0].attempts_remaining = 1;
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    const record = vi.spyOn(ApiClient, 'recordLessonAttempt').mockResolvedValue({
      id: 'last-attempt', success: true, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine',
      attempts_used: 3,
      reply_uci: null,
    });
    render(<AnalysisScreen gameId="game-1" />);
    fireEvent.click(await screen.findByRole('button', { name: /^Retry$/ }));
    await act(async () => { boards.get('review-board')!.after!('g1', 'f3'); });
    const recorded = await screen.findByText('Correct.');
    expect(recorded).toHaveFocus();
    const panel = screen.getByTestId('critical-moment-review');
    expect(panel).toBeVisible();
    expect(within(panel).getByText('Correct.')).toBeVisible();
    expect(screen.getByTestId('mistake')).toHaveTextContent('Better move: 2. Nf3');
    expect(screen.queryByRole('button', { name: /^Retry$/ })).not.toBeInTheDocument();
    expect(boards.get('review-board')!.set).toHaveBeenLastCalledWith(expect.objectContaining({
      movable: { color: undefined, dests: undefined },
    }));
    await act(async () => { boards.get('review-board')!.after!('g1', 'f3'); });
    expect(record).toHaveBeenCalledTimes(1);
    expect(within(panel).getByText('Correct.')).toBeVisible();
  });

  it('shows exhausted moments as explanations and accepted moves without a retry board', async () => {
    const review = makeGameReview();
    review.key_moments[0].attempts_used = 3;
    review.key_moments[0].attempts_remaining = 0;
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    render(<AnalysisScreen gameId="game-1" />);
    await screen.findByTestId('review-key-moment-3');
    expect(screen.getByTestId('mistake')).toHaveTextContent(reviewLesson.explanation.text);
    expect(screen.getByTestId('mistake')).toHaveTextContent('Better move: 2. Nf3');
    expect(screen.queryByTestId('critical-moment-review')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /^Retry$/ })).not.toBeInTheDocument();
  });

  it('preserves play-from-here at the selected replay position', async () => {
    const review = makeGameReview();
    const session = playSession();
    vi.spyOn(ApiClient, 'createGame').mockResolvedValue({ variant: 'chess', id: 'new-game', pgn: '', white: 'White', black: 'Black', result: '*' });
    vi.spyOn(ApiClient, 'createPlaySession').mockResolvedValue(session);
    const onPlay = vi.fn();
    render(<AnalysisScreen gameId="game-1" onPlayFromHere={onPlay} />);
    fireEvent.click(await screen.findByTestId('review-move-4'));
    await reviewTool('Play from here');
    await waitFor(() => expect(onPlay).toHaveBeenCalledWith(session, review.moves[3].fen));
    expect(ApiClient.createGame).toHaveBeenCalledWith(expect.objectContaining({ owner_color: 'white', pgn: `[FEN "${review.moves[3].fen}"]\n[SetUp "1"]\n\n` }));
    expect(ApiClient.createPlaySession).toHaveBeenCalledWith(expect.objectContaining({ game_id: 'new-game', opponent_config: { provider: 'stockfish', bot_level: '1' } }));
  });

  it('shows a zero bar while queued, then clears provisional marks when analysis fails', async () => {
    vi.useFakeTimers();
    localStorage.setItem('spot64-health-panel', 'false');
    const stream = liveStream();
    const fetch = vi.fn().mockResolvedValue(stream.response);
    vi.stubGlobal('fetch', fetch);
    vi.mocked(ApiClient.getGameAnalysisStatus).mockResolvedValue({ status: 'not_analysed' });
    vi.spyOn(ApiClient, 'createAnalysisJob').mockResolvedValue({ id: 'job-1', game_id: 'game-1', status: 'pending' });
    await act(async () => { render(<AnalysisScreen gameId="game-1" />); });
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Analyse game' })); });
    expect(screen.getByRole('progressbar', { name: 'Analysis progress' })).toHaveValue(0);
    await act(async () => { await vi.advanceTimersByTimeAsync(999); });
    expect(screen.queryByText('Waiting to check your moves…')).not.toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(1); });
    expect(screen.getByText('Waiting to check your moves…')).toBeVisible();

    await act(async () => { stream.push('running', partialReview); });
    expect(screen.getByText('1 of 6 moves checked')).toBeVisible();
    expect(screen.getByTestId('review-move-1')).toHaveAttribute('data-band', 'blunder');
    expect(screen.getByTestId('review-graph-ply-1')).toHaveAccessibleName(/blunder, 27\.0% White win probability/);
    expect(screen.queryByTestId('review-accuracy')).not.toBeInTheDocument();
    expect(within(mistakes()).getByRole('radio', { name: /^1[.] e4/ })).toBeInTheDocument();

    await act(async () => { stream.push('failed'); });
    expect(screen.getByRole('alert')).toHaveTextContent('The analysis stopped before it finished.');
    expect(screen.getByRole('button', { name: 'Analyse again' })).toBeEnabled();
    expect(screen.queryByRole('progressbar', { name: 'Analysis progress' })).not.toBeInTheDocument();
    expect(screen.getByTestId('review-move-1')).not.toHaveAttribute('data-band');
    expect(screen.queryByTestId('review-graph-ply-1')).not.toBeInTheDocument();
    expect(screen.queryByTestId('review-accuracy')).not.toBeInTheDocument();
    expect(screen.getByTestId('review-move-list')).toBeInTheDocument();
  });

  it('keeps replay and progress after EOF and replaces them with the completed scores at the same move', async () => {
    vi.useFakeTimers();
    localStorage.setItem('spot64-health-panel', 'false');
    const stream = liveStream();
    const resumed = liveStream();
    const fetch = vi.fn().mockResolvedValueOnce(stream.response)
      .mockResolvedValueOnce(Response.json({ id: 'job-1', game_id: 'game-1', status: 'running', progress: partialReview }))
      .mockResolvedValueOnce(resumed.response);
    vi.stubGlobal('fetch', fetch);
    vi.mocked(ApiClient.getGameAnalysisStatus).mockResolvedValue({ status: 'running', job_id: 'job-1' });
    await act(async () => { render(<AnalysisScreen gameId="game-1" />); });
    await act(async () => { stream.push('running', partialReview); });
    fireEvent.click(screen.getByTestId('review-move-3'));
    expect(screen.getByTestId('review-move-3')).toHaveAttribute('aria-current', 'step');

    await act(async () => { stream.close(); });
    expect(screen.getByText('1 of 6 moves checked')).toBeVisible();
    expect(screen.queryByTestId('review-accuracy')).not.toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(250); });
    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      '/v1/analysis-jobs/job-1/events?include_progress=true', '/v1/analysis-jobs/job-1',
      '/v1/analysis-jobs/job-1/events?include_progress=true',
    ]);
    expect(screen.getByTestId('review-move-3')).toHaveAttribute('aria-current', 'step');

    await act(async () => { resumed.push('completed'); });
    expect(screen.getByTestId('review-accuracy')).toBeVisible();
    expect(screen.getByRole('heading', { name: /^Your mistakes$/ })).toBeVisible();
    expect(screen.queryByRole('progressbar', { name: 'Analysis progress' })).not.toBeInTheDocument();
    expect(screen.getByTestId('review-move-3')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByTestId('review-graph-ply-3')).toHaveAttribute('aria-pressed', 'true');
  });

  it.each([
    ['not_analysed', 'start-analysis'],
    ['pending', 'analysis-in-progress'],
    ['running', 'analysis-in-progress'],
    ['failed', 'analysis-failed'],
  ] as const)('keeps %s status visible when move-review loading fails', async (status, notice) => {
    vi.mocked(ApiClient.getGameReview).mockRejectedValue(new ApiRequestError('Review data is unavailable', 503));
    vi.mocked(ApiClient.getGameAnalysisStatus).mockResolvedValue({ status });
    render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByTestId(notice)).toBeVisible();
    expect(screen.getByText(/Couldn't load the game review/)).toBeVisible();
    expect(screen.queryByTestId('review-board')).not.toBeInTheDocument();
    expect(screen.queryByTestId('review-move-list')).not.toBeInTheDocument();
  });

  it('reports not-found and ignores stale responses after changing games', async () => {
    const first = Promise.withResolvers<GameReviewRead>();
    const requested = Promise.withResolvers<void>();
    vi.mocked(ApiClient.getGameReview).mockImplementationOnce(() => {
      requested.resolve();
      return first.promise;
    });
    const view = render(<AnalysisScreen gameId="missing" />);
    await act(async () => { await requested.promise; });
    view.rerender(<AnalysisScreen gameId="game-1" />);
    await screen.findByTestId('review-move-list');
    await act(async () => { first.reject(new ApiRequestError('Not Found', 404)); });
    expect(screen.queryByText('Game analysis was not found.')).not.toBeInTheDocument();
    view.unmount();
    vi.mocked(ApiClient.getGameReview).mockRejectedValue(new ApiRequestError('Not Found', 404));
    render(<AnalysisScreen gameId="missing" />);
    expect(await screen.findByText('Game analysis was not found.')).toBeInTheDocument();
  });

  it('opens the nearest move for a click anywhere on the graph', async () => {
    render(<AnalysisScreen gameId="game-1" />);
    const plot = await screen.findByRole('group', { name: 'White’s chance of winning by move' });
    vi.spyOn(plot, 'getBoundingClientRect').mockReturnValue({ left: 100, width: 700 } as DOMRect);
    fireEvent.click(plot, { clientX: 510 });
    expect(screen.getByTestId('review-move-4')).toHaveAttribute('aria-current', 'step');
  });

  it('keeps the engine off until asked, then plays a line into the sheet as a variation', async () => {
    const review = makeGameReview();
    const analyse = vi.spyOn(ApiClient, 'analyzePosition').mockImplementation(async ({ fen }) => ({ fen, variant: 'chess',
      lines: fen === review.moves[0].fen ? [{ score_cp: 30, mate: null, depth: 12, moves: [{ uci: 'c7c5', san: 'c5' }, { uci: 'g1f3', san: 'Nf3' }] }] : [] }));
    render(<AnalysisScreen gameId="game-1" initialPly={1} />);
    const engine = await screen.findByRole('switch', { name: 'Engine' });
    expect(engine).not.toBeChecked();
    expect(analyse).not.toHaveBeenCalled();
    fireEvent.click(engine);
    fireEvent.click(await screen.findByRole('button', { name: 'Play line 1 to 2. Nf3' }));
    const move = screen.getByRole('button', { name: 'Variation: 2. Nf3' });
    expect(move).toHaveAttribute('aria-current', 'step');
    expect(screen.getByTestId('review-move-list').children).toHaveLength(7);
    // The graph of the game stays where the variation leaves it.
    expect(screen.getByTestId('review-graph-ply-1')).toHaveAttribute('aria-pressed', 'true');
    fireEvent.keyDown(move, { key: 'ArrowUp' });
    expect(screen.getByTestId('review-move-2')).toHaveAttribute('aria-current', 'step');
  });

  it('keeps the explanation by the board and shows the better move after attempts are spent', async () => {
    const review = makeGameReview();
    const view = render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByTestId('review-move-list')).not.toHaveTextContent(reviewLesson.explanation.text);
    expect(screen.getByTestId('mistake')).toHaveTextContent(reviewLesson.explanation.text);
    expect(screen.queryByRole('button', { name: 'Variation: 2. Nf3' })).not.toBeInTheDocument();
    view.unmount();
    review.key_moments[0].attempts_remaining = 0;
    vi.mocked(ApiClient.getGameReview).mockResolvedValue(review);
    render(<AnalysisScreen gameId="game-1" />);
    expect(await screen.findByRole('button', { name: 'Variation: 2. Nf3' })).toBeInTheDocument();
  });
});
