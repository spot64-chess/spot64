import { act, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { LessonExplanationRead, LessonSpec, SentenceEvidence } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { Mistake, useMistake } from './Mistake';
import { reviewLesson } from './review.test-fixtures';

const lesson = { ...reviewLesson, verification: { ...reviewLesson.verification, status: 'unverified' } } satisfies LessonSpec;
const line: SentenceEvidence = {
  text: 'Black replies with e5.', kind: 'line', detail: null, origin_fen: lesson.source.fen,
  moves: ['e2e4', 'e7e5'], squares: [], premises: [],
};
const first: SentenceEvidence = { ...line, text: 'e4 claims the centre.', moves: ['e2e4'] };

function Review({ spec = lesson, sentences, outcome = null }: {
  spec?: LessonSpec; sentences?: SentenceEvidence[]; outcome?: LessonExplanationRead['explanation_outcome'];
}) {
  const view = useMistake(spec, 'd2d4', sentences && { explanation_outcome: outcome, explanation_sentences: sentences });
  return <><CoachBoard fen={spec.source.fen} disabled {...view.board} /><Mistake lesson={spec} view={view} provisional /></>;
}

afterEach(() => vi.useRealTimers());

it('plays the saved positions and changes the sentence as each move arrives on the existing board', () => {
  vi.useFakeTimers();
  render(<Review sentences={[line, first]} />);
  const result = screen.getByTestId('mistake');
  const board = screen.getByTestId('coach-board');
  const readout = document.querySelector('[aria-label="Pieces by square"]');
  expect(result).toHaveTextContent('You played 1. d4 (provisional)');
  expect(result).toHaveTextContent('The answers are not checked.');
  expect(readout).toHaveTextContent('d2: White pawn');
  fireEvent.click(within(result).getByRole('button', { name: 'Play the line' }));
  expect(readout).toHaveTextContent('e4: White pawn');
  expect(within(result).getByRole('status')).toHaveTextContent(first.text);
  act(() => vi.advanceTimersByTime(900));
  expect(readout).toHaveTextContent('e5: Black pawn');
  expect(within(result).getByRole('status')).toHaveTextContent(line.text);
  fireEvent.keyDown(within(result).getByRole('button', { name: 'Previous move' }), { key: 'Home' });
  expect(readout).toHaveTextContent('e2: White pawn');
  fireEvent.wheel(board, { deltaY: 80, cancelable: true });
  expect(readout).toHaveTextContent('e4: White pawn');
  expect(within(result).getByRole('status')).toHaveTextContent(first.text);
  fireEvent.keyDown(within(result).getByRole('button', { name: 'Next move' }), { key: 'End' });
  expect(readout).toHaveTextContent('e5: Black pawn');
  fireEvent.click(within(result).getByRole('button', { name: 'Return to position' }));
  expect(readout).toHaveTextContent('e2: White pawn');
  expect(screen.getByTestId('coach-board')).toBe(board);
});

it.each([
  ['source_verified', 'You can replay this line, but the answers are not checked.'],
  ['unverified', 'The answers are not checked.'],
] as const)('credits accepted model wording alongside the %s answer', (status, trust) => {
  render(<Review spec={{ ...lesson, verification: { ...lesson.verification, status } }} sentences={[line]}
    outcome={{ kind: 'accepted', model: 'local', reason: null }} />);
  const answer = within(screen.getByTestId('mistake'));
  expect(answer.getByRole('status')).toHaveTextContent(line.text);
  expect(answer.getByText('Written by your local model')).toBeVisible();
  expect(answer.getByText(trust, { exact: true })).toBeVisible();
});

it('does not offer to replay moves only mentioned in old prose', () => {
  const text = 'Consider 1.e4 e5 2.Nf3 before committing.';
  render(<Review spec={{ ...lesson, explanation: { ...reviewLesson.explanation, text } }} />);
  expect(screen.queryByRole('button', { name: 'Play the line' })).not.toBeInTheDocument();
  expect(screen.queryByText('Written by your local model')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'See why' }));
  const why = screen.getByRole('dialog', { name: 'Why this move?' });
  expect(within(why).getByText(text)).toBeVisible();
  expect(within(why).queryByRole('button', { name: 'Show on the board' })).not.toBeInTheDocument();
});
