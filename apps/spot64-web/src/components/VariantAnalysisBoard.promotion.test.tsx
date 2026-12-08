import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { Key } from 'chessground/types';
import { ApiClient } from '../api/client';
import * as client from '../api/client';
import type { VariantPositionRead } from '../api/types';
import { savePromotionPicker } from '../boardAppearance';
import { VariantAnalysisBoard } from './VariantAnalysisBoard';

type BoardConfig = { movable?: { color?: string; dests?: Map<Key, Key[]>; events?: { after?: (from: Key, to: Key) => void } } };
const ground = vi.hoisted(() => ({ set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn() }));
vi.mock('chessground', () => ({ Chessground: () => ground }));

const PROMOTING: VariantPositionRead = {
  variant: 'antichess', fen: 'rnbqkbnr/2P5/8/8/8/8/3P4/RNBQKBNR w - - 0 1', turn: 'white', san: [],
  legal_moves: ['c7b8q', 'c7b8r', 'c7b8b', 'c7b8n', 'c7b8k', 'd2d3'], check: false, pockets: null, remaining_checks: null, outcome: null,
};
const lastMovable = () => (ground.set.mock.calls as [BoardConfig][]).map(([config]) => config.movable).filter(movable => movable !== undefined).at(-1);

describe('VariantAnalysisBoard promotion', () => {
  beforeEach(() => {
    savePromotionPicker('vertical');
    vi.spyOn(client, 'ensurePlayerAuthorization').mockResolvedValue('player-1');
    vi.spyOn(ApiClient, 'variantPosition').mockResolvedValue(PROMOTING);
    vi.spyOn(ApiClient, 'analyzePosition').mockImplementation(async ({ fen }) => ({ fen, variant: 'antichess', lines: [] }));
  });
  afterEach(() => { vi.restoreAllMocks(); ground.set.mockClear(); });

  it('offers every legal piece on the board and lets the pawn move again after the move is taken back', async () => {
    render(<VariantAnalysisBoard variant="antichess" />);
    // The status line can render before the effect that hands Chessground the legal moves has run.
    await waitFor(() => expect(lastMovable()?.events?.after).toBeTypeOf('function'));
    await act(async () => { lastMovable()!.events!.after!('c7', 'b8'); });
    const picker = screen.getByRole('group', { name: 'Choose promotion piece' });
    expect(within(picker).getAllByRole('button').map(button => button.getAttribute('aria-label')))
      .toEqual(['Promote to queen', 'Promote to knight', 'Promote to rook', 'Promote to bishop', 'Promote to king']);
    ground.set.mockClear();
    fireEvent.keyDown(within(picker).getByRole('button', { name: 'Promote to queen' }), { key: 'Escape' });
    expect(screen.queryByRole('group', { name: 'Choose promotion piece' })).not.toBeInTheDocument();
    expect(ground.set).toHaveBeenCalledWith(expect.objectContaining({ fen: 'rnbqkbnr/2P5/8/8/8/8/3P4/RNBQKBNR' }));
    expect(lastMovable()).toMatchObject({ color: 'white', dests: new Map([['c7', ['b8']], ['d2', ['d3']]]) });

    await act(async () => { lastMovable()!.events!.after!('c7', 'b8'); });
    fireEvent.click(screen.getByRole('button', { name: 'Promote to king' }));
    await waitFor(() => expect(ApiClient.variantPosition).toHaveBeenLastCalledWith('player-1', { variant: 'antichess', moves: ['c7b8k'] }));
  });
});
