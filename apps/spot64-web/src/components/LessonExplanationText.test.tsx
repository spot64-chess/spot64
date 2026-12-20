import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import type { SentenceEvidence } from '../api/types';
import { LessonExplanationText } from './LessonExplanationText';
import { reviewLesson } from './review.test-fixtures';

const line: SentenceEvidence = {
  text: 'e4 claims the centre.', kind: 'line', detail: 'e4', moves: ['e2e4'], squares: [], premises: [],
  origin_fen: reviewLesson.source.fen,
};

describe('player-facing lesson explanations', () => {
  it.each([
    "The engine's mating line is: Qh4+ g3 Qxg3#.",
    'Consider 1.e4 e5 2.Nf3 before committing.',
  ])('keeps historical wording without inferring proof or source: %s', text => {
    render(<LessonExplanationText lesson={{ ...reviewLesson, explanation: { ...reviewLesson.explanation, text, claims: [
      { text, evidence_ref: 'old', disclosure_level: 3, line: ['e2e4', 'e7e5'], certainty: 'observed' },
    ] } }} onPreview={vi.fn()} />);
    expect(screen.getByText(text)).toBeVisible();
    expect(screen.getByText('Evidence unavailable')).toBeVisible();
    expect(screen.getByText('No wording source was recorded.')).toBeVisible();
    expect(screen.queryByRole('button', { name: 'Show evidence' })).not.toBeInTheDocument();
  });

  it.each([
    ['accepted', 'Wording: AI model (fixture).'],
    ['not_attempted', 'Wording: built-in.'],
  ] as const)('uses the same checked replay for %s wording', (kind, source) => {
    const advice: SentenceEvidence = { text: 'Take another look.', kind: 'advice', moves: [], detail: null, origin_fen: null, squares: [], premises: [] };
    const unknown: SentenceEvidence = { ...advice, text: 'Then Nf3.', kind: 'unavailable' };
    const onPreview = vi.fn();
    render(<LessonExplanationText lesson={{ ...reviewLesson, explanation: {
      ...reviewLesson.explanation,
      text: `${line.text} ${advice.text} ${unknown.text}`,
    } }} evidence={{
      explanation_sentences: [line, advice, unknown], explanation_outcome: { kind, model: 'fixture', reason: null },
    }} onPreview={onPreview} />);
    expect(screen.getByText(source)).toBeVisible();
    expect(screen.getByText('Advice')).toBeVisible();
    expect(screen.getByText('Evidence unavailable')).toBeVisible();
    const show = screen.getByRole('button', { name: 'Show evidence' });
    expect(show).toHaveAccessibleDescription(line.text);
    fireEvent.click(show);
    expect(onPreview).toHaveBeenCalledWith([], line);
  });

  it('leaves external lessons as ordinary prose', () => {
    const text = 'Use e4 to take space.';
    render(<LessonExplanationText lesson={{ ...reviewLesson, source: {
      ...reviewLesson.source, kind: 'external',
    }, explanation: { ...reviewLesson.explanation, text } }} onPreview={vi.fn()} />);
    expect(screen.getByText(text)).toBeVisible();
    expect(screen.queryByText('Evidence unavailable')).not.toBeInTheDocument();
  });
});
