import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Chess } from 'chess.js';
import { ApiClient } from '../api/client';
import { HintPanel } from './HintPanel';
import { linePosition } from './linePosition';
import type { InsightStep, LessonSpec } from '../api/types';

type SquareHighlight = Extract<LessonSpec['hints'][number]['visualizations'][number], { command: 'highlight_square' | 'highlight_piece' }>;

function squareHighlight(command: SquareHighlight['command'], description: string, square: string) {
  return { command, description, square } satisfies SquareHighlight;
}

const fen = new Chess().fen();
const insight: InsightStep = { step: 3, fen, visualizations: [], candidates: [{ number: 1, move: 'e2e4', san: 'e4', line: ['e2e4', 'e7e5'], reasons: [], fallback: true, visualizations: [] }] };
afterEach(() => { cleanup(); vi.restoreAllMocks(); });
describe('HintPanel', () => {
  it('announces hint steps and restores the Hint control on Escape or Close', async () => {
    vi.spyOn(ApiClient, 'getPositionInsight').mockResolvedValue(insight);
    const onPreview = vi.fn();
    render(<HintPanel playerId="p" fen={fen} onPreview={onPreview} />);
    const hint = screen.getByRole('button', { name: 'Hint' });
    hint.focus();
    fireEvent.click(hint);
    const details = await screen.findByRole('region', { name: 'Hint details' });
    await waitFor(() => expect(details).toHaveFocus());
    fireEvent.keyDown(details, { key: 'Escape' });
    expect(screen.queryByRole('region', { name: 'Hint details' })).not.toBeInTheDocument();
    expect(hint).toHaveFocus();
    expect(onPreview).toHaveBeenLastCalledWith(null);
    fireEvent.click(hint);
    await screen.findByRole('region', { name: 'Hint details' });
    fireEvent.click(screen.getByRole('button', { name: 'Close hints' }));
    expect(hint).toHaveFocus();
  });
  it('restores keyboard focus after a pending hint disabled its trigger', async () => {
    const { promise, resolve } = Promise.withResolvers<InsightStep>();
    vi.spyOn(ApiClient, 'getPositionInsight').mockReturnValue(promise);
    render(<HintPanel playerId="p" fen={fen} onPreview={vi.fn()} />);
    const hint = screen.getByRole('button', { name: 'Hint' });
    hint.focus();
    fireEvent.click(hint);
    hint.blur();
    await act(async () => resolve({ step: 1, text: 'Study the centre.', visualizations: [] }));
    expect(hint).toHaveFocus();
    fireEvent.keyDown(hint, { key: 'Escape' });
    expect(screen.queryByRole('region', { name: 'Hint details' })).not.toBeInTheDocument();
  });
  it('preserves standalone FEN study without a live assistance claim', async () => {
    const request = vi.spyOn(ApiClient, 'getPositionInsight').mockResolvedValue({ step: 1, text: 'Study the centre.', visualizations: [] });
    render(<HintPanel playerId="p" fen={fen} onPreview={vi.fn()} />);
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await screen.findByText('Study the centre.');
    expect(request).toHaveBeenCalledWith({ player_id: 'p', fen, step: 1 });
  });

  it('keeps the marks on the board when the next hint is words alone', async () => {
    const marks = [squareHighlight('highlight_square', 'Inspect', 'e2')];
    vi.spyOn(ApiClient, 'getPositionInsight')
      .mockResolvedValueOnce({ step: 1, text: 'What do you notice?', visualizations: marks })
      .mockResolvedValueOnce({ step: 2, text: 'Look for a stronger move.', motif: 'engine preference', piece: 'pawn', square: 'e2', targets: [], visualizations: [] });
    const onPreview = vi.fn();
    render(<HintPanel playerId="p" fen={fen} onPreview={onPreview} />);
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await screen.findByText('What do you notice?');
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await screen.findByText('Look for a stronger move.');
    expect(onPreview).toHaveBeenLastCalledWith({ sourceFen: fen, fen, visualizations: marks });
    fireEvent.click(screen.getByRole('button', { name: 'Close hints' }));
    expect(onPreview).toHaveBeenLastCalledWith(null);
  });

  it('discards a delayed response when the session changes at the same FEN', async () => {
    const { promise, resolve } = Promise.withResolvers<InsightStep>();
    vi.spyOn(ApiClient, 'getPositionInsight').mockReturnValue(promise);
    const onPreview = vi.fn();
    const view = render(<HintPanel playerId="p" sessionId="first" fen={fen} onPreview={onPreview} />);
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    view.rerender(<HintPanel playerId="p" sessionId="second" fen={fen} onPreview={onPreview} />);
    await act(async () => resolve(insight));
    expect(screen.queryByText('engine preference')).not.toBeInTheDocument();
    expect(onPreview).toHaveBeenLastCalledWith(null);
  });

  it('requests the active session and previews without submitting a game move', async () => {
    const request = vi.spyOn(ApiClient, 'getPositionInsight')
      .mockResolvedValueOnce({ step: 1, text: 'What do you notice?', visualizations: [squareHighlight('highlight_square', 'Inspect', 'e2')] })
      .mockResolvedValueOnce({ step: 2, text: 'Consider your pawn.', motif: 'engine preference', piece: 'pawn', square: 'e2', targets: [], visualizations: [squareHighlight('highlight_piece', 'Pawn', 'e2')] })
      .mockResolvedValueOnce(insight);
    const submit = vi.spyOn(ApiClient, 'makePlaySessionMove');
    const onPreview = vi.fn();
    render(<HintPanel playerId="p" sessionId="s" fen={fen} onPreview={onPreview} />);
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await screen.findByText('What do you notice?');
    expect(request).toHaveBeenLastCalledWith({ player_id: 'p', play_session_id: 's', step: 1 });
    expect(onPreview).toHaveBeenLastCalledWith(expect.objectContaining({ visualizations: [expect.objectContaining({ command: 'highlight_square', square: 'e2' })] }));
    expect(screen.queryByText('1. e4')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await screen.findByText('Consider your pawn.');
    expect(request).toHaveBeenLastCalledWith({ player_id: 'p', play_session_id: 's', step: 2 });
    expect(screen.queryByText('1. e4')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await screen.findByRole('button', { name: 'Show line for e4' });
    expect(request).toHaveBeenLastCalledWith({ player_id: 'p', play_session_id: 's', step: 3 });
    expect(onPreview).toHaveBeenLastCalledWith(expect.objectContaining({ visualizations: [expect.objectContaining({ origin: 'e2', target: 'e4' })] }));
    fireEvent.click(screen.getByRole('button', { name: 'Show line for e4' }));
    expect(onPreview).toHaveBeenLastCalledWith(expect.objectContaining({ fen: linePosition(fen, ['e2e4'], 1) }));
    fireEvent.click(screen.getByRole('button', { name: 'Next move' }));
    expect(screen.getByRole('group', { name: 'Example: Candidate 1' })).toHaveTextContent('Move 2 of 2');
    fireEvent.click(screen.getByText('Return to game position'));
    expect(onPreview).toHaveBeenLastCalledWith(expect.objectContaining({ fen }));
    expect(submit).not.toHaveBeenCalled();
  });
  it('shows both positional and tactical reasons', async () => {
    const result = structuredClone(insight);
    if (result.step !== 3) throw new Error('Expected moves');
    result.candidates[0].fallback = false;
    result.candidates[0].reasons = [
      { kind: 'centre', tier: 'principle', description: 'Occupies a centre square.', line: ['e2e4'], squares: ['e4'] },
      { kind: 'check', tier: 'tactical', description: 'Gives check.', line: ['e2e4'], squares: ['e8'] },
    ];
    vi.spyOn(ApiClient, 'getPositionInsight').mockResolvedValue(result);
    render(<HintPanel playerId="p" fen={fen} onPreview={vi.fn()} />);
    fireEvent.click(screen.getByText('Hint'));
    await screen.findByText('Occupies a centre square.');
    expect(screen.getByText('Occupies a centre square.')).toBeVisible();
  });
  it('discards a delayed response after the actual position changes', async () => {
    const { promise, resolve } = Promise.withResolvers<InsightStep>();
    vi.spyOn(ApiClient, 'getPositionInsight').mockReturnValue(promise);
    const onPreview = vi.fn();
    const view = render(<HintPanel playerId="p" fen={fen} onPreview={onPreview} />);
    fireEvent.click(screen.getByText('Hint'));
    view.rerender(<HintPanel playerId="p" fen={linePosition(fen, ['e2e4'], 1)} onPreview={onPreview} />);
    await act(async () => resolve(insight));
    await waitFor(() => expect(screen.queryByText('engine preference')).toBeNull());
    expect(onPreview).toHaveBeenLastCalledWith(null);
  });
  it('shows request errors and permits retry', async () => {
    vi.spyOn(ApiClient, 'getPositionInsight').mockRejectedValue(new Error('Engine busy'));
    render(<HintPanel playerId="p" fen={fen} onPreview={vi.fn()} />);
    fireEvent.click(screen.getByText('Hint'));
    expect(await screen.findByRole('alert')).toHaveTextContent('Engine busy');
    expect(screen.getByText('Hint')).not.toBeDisabled();
  });

  it('shows an early hint without an example, then plays a candidate from the game position', async () => {
    const start = '1b2k3/8/8/4N3/8/8/8/3QK3 w - - 0 1';
    vi.spyOn(ApiClient, 'getPositionInsight')
      .mockResolvedValueOnce({ step: 1, text: 'What can you notice around the highlighted square?', visualizations: [squareHighlight('highlight_square', 'Inspect e5.', 'e5')] })
      .mockResolvedValueOnce({ step: 3, fen: start, visualizations: [], candidates: [{ number: 1, move: 'd1d4', san: 'Qd4', line: ['d1d4', 'e8e7'],
        reasons: [{ kind: 'defence', tier: 'tactical', description: 'Qd4 defends the knight on e5.', line: ['d1d4'], squares: ['e5'] }], fallback: false, visualizations: [] }] });
    const onPreview = vi.fn();
    render(<HintPanel playerId="p" fen={start} onPreview={onPreview} />);
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    await screen.findByText('What can you notice around the highlighted square?');
    // The first hint shows its square and nothing else: no move, no line to play.
    expect(onPreview).toHaveBeenLastCalledWith({ sourceFen: start, fen: start, visualizations: [expect.objectContaining({ square: 'e5' })] });
    expect(screen.queryByRole('group', { name: /Example/ })).toBeNull();
    expect(screen.queryByText(/Qd4/)).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Hint' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Show line for Qd4' }));
    expect(onPreview).toHaveBeenLastCalledWith(expect.objectContaining({ sourceFen: start, visualizations: expect.arrayContaining([
      expect.objectContaining({ command: 'highlight_square', squares: ['d1', 'd4'] }),
      expect.objectContaining({ command: 'highlight_piece', squares: ['d4', 'e5'], description: 'The queen on d4 now defends the knight on e5.' }),
    ]) }));
    expect(screen.getByRole('group', { name: 'Example: Candidate 1' })).toHaveTextContent('The queen on d4 now defends the knight on e5.');
    fireEvent.click(screen.getByRole('button', { name: 'Return to game position' }));
    expect(onPreview).toHaveBeenLastCalledWith(expect.objectContaining({ sourceFen: start, fen: start }));
    expect(screen.queryByRole('group', { name: 'Example: Candidate 1' })).toBeNull();
  });
});
