import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { SentenceEvidence } from '../api/types';
import { ExplanationSentences } from './ExplanationSentences';

const FEN = 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3';
const fact: SentenceEvidence = {
  text: 'The knight on c6 guards e5.', kind: 'fact', detail: 'Black’s knight is on c6, and e5 is guarded.',
  origin_fen: FEN, moves: [], squares: ['c6', 'e5'], premises: [],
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
