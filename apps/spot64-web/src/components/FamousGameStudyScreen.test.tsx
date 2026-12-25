import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { Chess } from 'chess.js';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient, ensurePlayerAuthorization } from '../api/client';
import type { FamousGameRead } from '../api/types';
import type { Key } from 'chessground/types';
import { FamousGameStudyScreen } from './FamousGameStudyScreen';

const chessgroundMock = vi.hoisted(() => ({
  set: vi.fn(),
  after: undefined as ((from: Key, to: Key) => void) | undefined,
}));

vi.mock('chessground', () => ({
  Chessground: (_element: Element, config: {
    movable: { events: { after: (from: Key, to: Key) => void } };
  }) => {
    chessgroundMock.after = config.movable.events.after;
    return { destroy: vi.fn(), set: chessgroundMock.set, redrawAll: vi.fn() };
  },
}));

vi.mock('../api/client', () => ({
  ApiClient: {
    createPlaySession: vi.fn(),
    getFamousGames: vi.fn(),
    recordFamousGameAttempt: vi.fn(),
  },
  getOrCreatePlayerId: vi.fn(() => 'player-1'),
  ensurePlayerAuthorization: vi.fn(async () => 'player-1'),
}));

const moves = ['e4', 'e5', 'Nf3', 'Nc6', 'Bb5'];
const question = {
  id: 'opening',
  ply: 2,
  fen: 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2',
  prompt: 'Which move attacks the centre?',
  played_move: 'Nf3',
  accepted_moves: ['Nf3'],
  verified_alternatives: [{ san: 'Bc4', explanation: 'An active bishop but it does not attack e5.' }],
  hints: ['Develop a piece.', 'Use the knight on g1.'],
  comparison: 'Nf3 attacks e5.',
};
const game: FamousGameRead = {
  id: 'game',
  payload: {
    title: 'Morphy vs Barnes, London 1858',
    historical_context: 'A public-domain game from London.',
    strategic_context: 'Open lines decide the attack.',
    moves,
    decisions: [question],
    assets: [],
  },
  skill_mapping: { 'tactics.development': 1 },
};
const anotherGame: FamousGameRead = {
  ...game, id: 'another', payload: { ...game.payload,
    title: 'Morphy vs Barnes, London 1858: Attacking the centre', strategic_context: 'Space needs activity.',
  },
};

async function openGame(onPlayFromHere = vi.fn()) {
  render(<FamousGameStudyScreen onPlayFromHere={onPlayFromHere} />);
  fireEvent.click(await screen.findByRole('button', { name: game.payload.title }));
}
function pointerMove(from: Key, to: Key) {
  act(() => { chessgroundMock.after?.(from, to); });
}
function fenAfter(move: string) {
  const chess = new Chess(question.fen);
  chess.move(move);
  return chess.fen();
}

function expectGameMoveOnBoard() {
  expect(chessgroundMock.set).toHaveBeenLastCalledWith(expect.objectContaining({
    fen: fenAfter('Nf3'), lastMove: ['g1', 'f3'], movable: { color: undefined, dests: undefined },
  }));
  const history = within(screen.getByRole('list', { name: 'Moves' }));
  expect(history.getAllByRole('listitem').map(item => item.textContent)).toEqual(['1. e4', '1... e5', '2. Nf3']);
}

describe('FamousGameStudyScreen', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(ensurePlayerAuthorization).mockResolvedValue('player-1');
    chessgroundMock.after = undefined;
    vi.mocked(ApiClient.getFamousGames).mockResolvedValue([game, anotherGame]);
    vi.mocked(ApiClient.recordFamousGameAttempt).mockResolvedValue({ id: 'attempt-1', success: true, hint_assisted: false, scored: true });
    vi.mocked(ApiClient.createPlaySession).mockResolvedValue({ id: 'session-1', player_id: 'player-1', game_id: 'game-1',
      opponent_config: { provider: 'stockfish', bot_level: '1' }, status: 'active', coach_mode: false, assistance_modes: [],
      player_color: 'white', clock: null, clock_config: null, opponent_move: null, pgn: '', result: null, sparring: null });
  });

  it('keeps a page heading on the list during loading and after a load error', async () => {
    vi.mocked(ApiClient.getFamousGames).mockRejectedValueOnce(new Error('Not available'));
    render(<FamousGameStudyScreen onPlayFromHere={vi.fn()} />);
    expect(screen.getByRole('heading', { level: 1, name: 'Famous games' })).toBeVisible();
    expect(screen.getByText('Loading famous games…')).toHaveClass('visually-hidden');
    expect(await screen.findByRole('alert')).toHaveTextContent('Not available');
    expect(screen.getByRole('heading', { level: 1, name: 'Famous games' })).toBeVisible();
  });

  it('describes each game and shows the question, previous moves and last move when selected', async () => {
    render(<FamousGameStudyScreen onPlayFromHere={vi.fn()} />);
    expect(await screen.findByRole('button', { name: game.payload.title })).toBeVisible();
    expect(screen.getByText('Open lines decide the attack.')).toBeVisible();
    expect(screen.getByText('Space needs activity.')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: game.payload.title }));
    expect(screen.getByRole('heading', { level: 1, name: game.payload.title })).toBeVisible();
    expect(screen.getByText(`Morphy, White, to move: ${question.prompt}`)).toBeVisible();
    expect(within(screen.getByRole('list', { name: 'Moves' })).getAllByRole('listitem').map(item => item.textContent)).toEqual(['1. e4', '1... e5']);
    expect(chessgroundMock.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: question.fen, lastMove: ['e7', 'e5'] }));
  });

  it('keeps public study available when authorization fails but cannot reveal an unrecorded outcome', async () => {
    vi.mocked(ensurePlayerAuthorization).mockRejectedValueOnce(new Error('Registration unavailable'));
    await openGame();
    expect(await screen.findByRole('alert')).toHaveTextContent('Registration unavailable');
    expect(screen.getByRole('button', { name: 'Make move' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Play on from here' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Show the move' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Show hint' })).toBeEnabled();
  });

  it('scores a correct board move once and offers the next steps on the finished study', async () => {
    await openGame();
    pointerMove('g1', 'f3');
    expect(await screen.findByText('Correct.')).toBeVisible();
    expect(screen.getByTestId('move-comparison')).toHaveTextContent(question.comparison);
    expect(ApiClient.recordFamousGameAttempt).toHaveBeenCalledWith(game.id, {
      player_id: 'player-1', decision_id: question.id, hint_assisted: false, response_payload: { move: 'Nf3' },
    });
    await waitFor(expectGameMoveOnBoard);
    pointerMove('b8', 'c6');
    expect(ApiClient.recordFamousGameAttempt).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('button', { name: 'Show the move' })).not.toBeInTheDocument();
    expect(screen.getAllByText('Study finished')).toHaveLength(1);
    expect(screen.getByRole('button', { name: 'Play on from here' })).toBeEnabled();
    fireEvent.click(screen.getByRole('button', { name: 'Back to famous games' }));
    expect(screen.getByRole('heading', { level: 1, name: 'Famous games' })).toBeVisible();
  });

  it('acknowledges a correct but unscored answer and sends hint use with a move', async () => {
    vi.mocked(ApiClient.recordFamousGameAttempt).mockResolvedValueOnce({ id: 'attempt-1', success: true, hint_assisted: true, scored: false });
    await openGame();
    fireEvent.click(screen.getByRole('button', { name: 'Show hint' }));
    pointerMove('g1', 'f3');
    expect(await screen.findByText('Correct.')).toBeVisible();
    expect(ApiClient.recordFamousGameAttempt).toHaveBeenCalledWith(game.id, expect.objectContaining({ hint_assisted: true }));
    await waitFor(expectGameMoveOnBoard);
  });

  it('explains a verified alternative and plays the game move instead, without another attempt', async () => {
    vi.mocked(ApiClient.recordFamousGameAttempt).mockResolvedValueOnce({ id: 'attempt-1', success: false, hint_assisted: false, scored: true });
    await openGame();
    pointerMove('f1', 'c4');
    expect(await screen.findByText('Bc4 was not the game move.')).toBeVisible();
    expect(screen.getByText(question.verified_alternatives[0].explanation)).toBeVisible();
    expect(screen.getByText('Game move: Nf3')).toBeVisible();
    expect(screen.getByTestId('move-comparison')).toHaveTextContent(question.comparison);
    await waitFor(expectGameMoveOnBoard);
    pointerMove('g1', 'f3');
    expect(ApiClient.recordFamousGameAttempt).toHaveBeenCalledTimes(1);
  });

  it('shows hints separately and records reveal before playing the game move', async () => {
    vi.mocked(ApiClient.recordFamousGameAttempt).mockResolvedValueOnce({ id: 'attempt-1', success: false, hint_assisted: true, scored: true });
    await openGame();
    fireEvent.click(screen.getByRole('button', { name: 'Show hint' }));
    expect(screen.getByText('Develop a piece.')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: 'Next hint' }));
    expect(screen.getByText('Use the knight on g1.', { selector: '[role=status]' })).toBeVisible();
    expect(screen.getByRole('list', { name: 'Board annotations' })).toHaveTextContent('Use the knight on g1.');
    fireEvent.click(screen.getByRole('button', { name: 'Show the move' }));
    expect(await screen.findByText('The answer is revealed.')).toBeVisible();
    expect(screen.getByText('Use the knight on g1.', { selector: '[role=status]' })).toBeVisible();
    expect(ApiClient.recordFamousGameAttempt).toHaveBeenCalledWith(game.id, {
      player_id: 'player-1', decision_id: question.id, hint_assisted: true, response_payload: { revealed: true },
    });
    await waitFor(expectGameMoveOnBoard);
    pointerMove('b8', 'c6');
    expect(ApiClient.recordFamousGameAttempt).toHaveBeenCalledTimes(1);
  });

  it('uses the shared keyboard form, rejects illegal moves and sends canonical chess notation', async () => {
    await openGame();
    const input = screen.getByRole('textbox', { name: 'Move (UCI or SAN)' });
    fireEvent.change(input, { target: { value: 'g1g4' } });
    fireEvent.submit(screen.getByRole('form', { name: 'Enter chess move' }));
    expect(ApiClient.recordFamousGameAttempt).not.toHaveBeenCalled();
    fireEvent.change(input, { target: { value: 'g1f3' } });
    fireEvent.submit(screen.getByRole('form', { name: 'Enter chess move' }));
    expect(await screen.findByText('Correct.')).toBeVisible();
    expect(ApiClient.recordFamousGameAttempt).toHaveBeenCalledWith(game.id, expect.objectContaining({ response_payload: { move: 'Nf3' } }));
  });

  it('offers another question only after answering, and unlocks the board for that question', async () => {
    const chess = new Chess(question.fen);
    chess.move('Nf3'); chess.move('Nc6');
    vi.mocked(ApiClient.getFamousGames).mockResolvedValueOnce([{ ...game, payload: { ...game.payload, decisions: [question, {
      ...question, id: 'next', ply: 4, fen: chess.fen(), prompt: 'Where should the bishop go?', played_move: 'Bb5', accepted_moves: ['Bb5'],
    }] } }]);
    await openGame();
    expect(screen.queryByRole('button', { name: 'Next question' })).not.toBeInTheDocument();
    pointerMove('g1', 'f3');
    fireEvent.click(await screen.findByRole('button', { name: 'Next question' }));
    expect(screen.queryByText('Correct.')).not.toBeInTheDocument();
    expect(screen.getByText('Morphy, White, to move: Where should the bishop go?')).toBeVisible();
    pointerMove('f1', 'b5');
    expect(await screen.findByText('Study finished')).toBeVisible();
    expect(ApiClient.recordFamousGameAttempt).toHaveBeenLastCalledWith(game.id, expect.objectContaining({ decision_id: 'next', response_payload: { move: 'Bb5' } }));
  });

  it('plays on from the position on the board as the side the question asked about', async () => {
    const onPlayFromHere = vi.fn();
    await openGame(onPlayFromHere);
    pointerMove('g1', 'f3');
    await screen.findByText('Correct.');
    fireEvent.click(screen.getByRole('button', { name: 'Play on from here' }));
    const shown = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2';
    await waitFor(() => expect(onPlayFromHere).toHaveBeenCalledWith(expect.objectContaining({ id: 'session-1' }), shown));
    expect(ApiClient.createPlaySession).toHaveBeenCalledWith(expect.objectContaining({
      player_id: 'player-1', initial_fen: shown, player_color: 'white',
    }));
  });
});
