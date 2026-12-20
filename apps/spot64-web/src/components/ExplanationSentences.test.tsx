import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { SentenceEvidence } from '../api/types';
import { ExplanationSentences } from './ExplanationSentences';

const FEN = 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3';
const fact: SentenceEvidence = {
  text: 'The knight on c6 guards e5.', kind: 'fact', detail: 'Black’s knight is on c6, and e5 is guarded.',
  origin_fen: FEN, moves: [], squares: ['c6', 'e5'], premises: [],
};
const before = 'The engine’s score before your move: +0.30 pawns.';
const capture: SentenceEvidence = {
  text: 'Nxe5 wins a pawn.', kind: 'line', detail: 'Nxe5 Nxe5', origin_fen: FEN, moves: ['f3e5', 'c6e5'], squares: [],
  premises: [
    { text: 'The engine’s line', kind: 'line', detail: null, origin_fen: FEN, moves: ['f3e5', 'c6e5'], squares: [], premises: [] },
    { text: 'The engine’s score before your move', kind: 'fact', detail: before, origin_fen: FEN, moves: [], squares: [], premises: [] },
  ],
};

describe('fact sentence evidence', () => {
  it('shows the position the fact describes, with its squares marked, and returns to the sentence', () => {
    const onPreview = vi.fn();
    const view = render(<ExplanationSentences sentences={[fact]} label="Lesson evidence" returnLabel="Return to lesson"
      onPreview={onPreview} />);
    // The fact's words stay beside the sentence.
    expect(screen.getByText(fact.detail!)).toBeVisible();
    const show = screen.getByRole('button', { name: 'Show evidence' });
    expect(show).toHaveAccessibleDescription(fact.text);
    fireEvent.click(show);
    expect(onPreview).toHaveBeenCalledWith([], fact, [
      { command: 'highlight_square', square: 'c6', description: fact.detail },
      { command: 'highlight_square', square: 'e5', description: fact.detail },
    ]);

    view.rerender(<ExplanationSentences sentences={[fact]} selected={fact} label="Lesson evidence" returnLabel="Return to lesson"
      onPreview={onPreview} />);
    const hide = screen.getByRole('button', { name: 'Hide evidence' });
    expect(hide).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('status')).toHaveTextContent('The position is shown with c6, e5 marked.');
    fireEvent.click(screen.getByRole('button', { name: 'Return to lesson' }));
    expect(onPreview).toHaveBeenLastCalledWith(null);
    expect(hide).toHaveFocus();
  });

  it('shows a fact without squares as its position alone', () => {
    const onPreview = vi.fn();
    const plain = { ...fact, squares: [] };
    render(<ExplanationSentences sentences={[plain]} selected={plain} label="Lesson evidence" returnLabel="Return to lesson"
      onPreview={onPreview} />);
    expect(screen.getByRole('status')).toHaveTextContent('The position is shown.');
    fireEvent.click(screen.getByRole('button', { name: 'Hide evidence' }));
    expect(onPreview).toHaveBeenCalledWith(null);
  });
});

describe('sentence premises', () => {
  it('lists every piece of evidence behind a sentence and shows the one chosen', () => {
    const onPreview = vi.fn();
    render(<ExplanationSentences sentences={[capture]} selected={capture} label="Lesson evidence" returnLabel="Return to lesson"
      onPreview={onPreview} />);
    const premises = screen.getByRole('list', { name: 'Evidence behind this sentence' });
    const line = screen.getByRole('button', { name: 'The engine’s line' });
    const score = screen.getByRole('button', { name: 'The engine’s score before your move' });
    expect(premises).toContainElement(score);
    // The sentence's own replay is shown first.
    expect(line).toHaveAttribute('aria-pressed', 'true');
    expect(score).toHaveAttribute('aria-pressed', 'false');
    expect(screen.getByText('Nxe5 Nxe5')).toBeVisible();
    expect(screen.getByRole('group', { name: 'Example: Lesson evidence' })).toBeInTheDocument();

    fireEvent.click(score);
    expect(onPreview).toHaveBeenLastCalledWith([], capture, []);
    expect(score).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByText(before)).toBeVisible();
    expect(screen.getByRole('status')).toHaveTextContent('The position is shown.');
    expect(screen.queryByRole('group', { name: 'Example: Lesson evidence' })).not.toBeInTheDocument();

    fireEvent.click(line);
    expect(onPreview).toHaveBeenCalledWith([], capture);
    expect(line).toHaveAttribute('aria-pressed', 'true');
    expect(screen.queryByText(before)).not.toBeInTheDocument();
    expect(screen.getByRole('group', { name: 'Example: Lesson evidence' })).toBeInTheDocument();
  });

  it('shows no list for a sentence with a single piece of evidence', () => {
    render(<ExplanationSentences sentences={[fact]} selected={fact} label="Lesson evidence" returnLabel="Return to lesson"
      onPreview={vi.fn()} />);
    expect(screen.queryByRole('list', { name: 'Evidence behind this sentence' })).not.toBeInTheDocument();
  });
});
