import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useState } from 'react';
import { Chess } from 'chess.js';
import type { PositionExplanationClaim, PositionExplanationLine } from '../api/types';
import { EnginePane } from './EnginePane';
import type { Engine } from './useEngine';

afterEach(cleanup);

const FEN = new Chess().fen();
const LINE: PositionExplanationLine = { line_id: 'line-1', rank: 1, depth: 12, seldepth: 14, score_cp: 30, mate: null,
  moves: [{ uci: 'e2e4', san: 'e4' }, { uci: 'e7e5', san: 'e5' }, { uci: 'g1f3', san: 'Nf3' }] } as PositionExplanationLine;
const CLAIM: PositionExplanationClaim = { text: '1.e4 takes the centre.', evidence_ref: 'line-1', line_id: 'line-1',
  moves: ['e2e4', 'e7e5', 'g1f3'],
  sentences: [{ kind: 'line', text: '1.e4 takes the centre.', origin_fen: FEN, moves: ['e2e4'], detail: 'e4', squares: [], premises: [] }] };

const engine = {
  evaluation: { state: 'ready', lines: [LINE] },
  explanation: { state: 'ready', result: { fen: FEN, source: 'template', fallback_reason: null, text: '', lines: [LINE], claims: [CLAIM], facts: {} } },
  explain: vi.fn(), toggle: vi.fn(), retry: vi.fn(), accept: vi.fn(),
} as unknown as Engine;

function Harness({ onPreview }: { onPreview: (moves: string[] | null) => void }) {
  const [claim, setClaim] = useState<PositionExplanationClaim>();
  return <EnginePane engine={engine} fen={FEN} selectedClaim={claim} onPlay={vi.fn()}
    onPreview={(moves, next) => { setClaim(next); onPreview(moves); }} />;
}

describe('EnginePane example', () => {
  it('keeps the example step when the pointer leaves the lines or a move loses focus', () => {
    const onPreview = vi.fn();
    render(<Harness onPreview={onPreview} />);
    fireEvent.click(screen.getByRole('button', { name: 'Line 1 · e4: Preview line' }));
    expect(onPreview).toHaveBeenLastCalledWith(CLAIM.moves);
    fireEvent.click(screen.getByRole('button', { name: 'Next move' }));
    expect(onPreview).toHaveBeenLastCalledWith(['e2e4']);
    const move = screen.getByRole('button', { name: 'Play line 1 through 2: e5' });
    fireEvent.mouseEnter(move);
    expect(onPreview).toHaveBeenLastCalledWith(['e2e4', 'e7e5']);
    fireEvent.mouseLeave(move.closest('ol')!);
    expect(onPreview).toHaveBeenLastCalledWith(['e2e4']);
    fireEvent.focus(move);
    fireEvent.blur(move);
    expect(onPreview).toHaveBeenLastCalledWith(['e2e4']);
    expect(screen.getByRole('group', { name: /Example: Line 1/ })).toHaveTextContent('Move 1 of 3: e4.');
  });
});
