import { fireEvent, render, screen, within } from '@testing-library/react';
import { beforeEach, expect, it, vi } from 'vitest';
import { BlindTestApi } from '../api/blindTest';
import type { BlindTestComparison, BlindTestResult } from '../api/types';
import { BlindTestAnswers, BlindTestResultPanel } from './BlindTestResult';

vi.mock('./CoachBoard', () => ({
  CoachBoard: ({ visualizations }: { visualizations?: { description: string }[] }) =>
    <div data-testid="board">{visualizations?.map(mark => mark.description).join(' ')}</div>,
}));

const none: BlindTestComparison = {
  first: { right: 0, answered: 0, interval_95: null }, second: { right: 0, answered: 0, interval_95: null }, change: null,
};
const more: BlindTestComparison = {
  first: { right: 2, answered: 10, interval_95: [0.057, 0.51] }, second: { right: 9, answered: 10, interval_95: [0.596, 0.982] }, change: 'more',
};
const same: BlindTestComparison = { ...more, change: null };
const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const result: BlindTestResult = {
  trained: more, untrained: same, safe: none,
  ideas: [{ ...more, code: 'fork', name: 'Knight fork', trained: true }],
  first: [
    { fen: START, move: 'a2a3', passed: false, accepted: ['e2e4'], idea: 'Knight fork' },
    { fen: START, move: 'e2e4', passed: true, accepted: ['e2e4'], idea: 'Knight fork' },
  ],
  second: [
    { fen: START, move: 'g2g4', passed: false, accepted: ['e2e4', 'd2d4', 'g1f3', 'c2c4', 'b1c3', 'e2e3', 'd2d3'], idea: null },
    { fen: START, move: 'h2h4', passed: false, accepted: [], idea: 'Knight fork' },
  ],
};

beforeEach(() => { vi.restoreAllMocks(); });

it('names a change only when the numbers show one, with counts and ranges', () => {
  render(<BlindTestResultPanel result={result} />);
  expect(screen.getByText('Ideas you trained: you found good moves more often in the second test.')).toBeVisible();
  expect(screen.getByText('Ideas you didn’t train: there isn’t enough data to say that anything changed.')).toBeVisible();
  const table = screen.getByRole('table', { name: 'Good moves found, with the likely range' });
  expect(within(table).getByRole('row', { name: 'Ideas you trained 2 of 10 6% to 51% 9 of 10 60% to 98%' })).toBeVisible();
  expect(within(table).getByRole('row', { name: 'Quiet positions No answers No answers' })).toBeVisible();
});

it('compares nothing when the second test has no answers', () => {
  render(<BlindTestResultPanel result={{ ...result, trained: none, untrained: none, ideas: [], second: [] }} />);
  expect(screen.getByText(/You answered nothing in the second test/)).toBeVisible();
  expect(screen.queryByRole('table')).not.toBeInTheDocument();
  expect(screen.getByRole('link', { name: 'Go through the positions' })).toHaveAttribute('href', '/profile?tests=answers');
});

it('goes through the missed positions, then all of them', async () => {
  vi.spyOn(BlindTestApi, 'result').mockResolvedValue(result);
  render(<BlindTestAnswers />);
  expect(await screen.findByRole('heading', { name: 'a3 was not a good move.' })).toBeVisible();
  expect(screen.getByText('Position 1 of 3. First test.')).toBeVisible();
  expect(screen.getByText('What it was about: Knight fork.')).toBeVisible();
  expect(screen.getByTestId('board')).toHaveTextContent('Your move: a3 The good move: e4');
  expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled();
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  // Many good moves: some are named, and no arrow singles one out.
  expect(screen.getByText('Good moves: e4, d4, Nf3, c4, Nc3 and 2 more.')).toBeVisible();
  expect(screen.getByTestId('board')).toHaveTextContent(/^Your move: g4$/);
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  expect(screen.getByText(/no longer part of Spot64/)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled();
  fireEvent.click(screen.getByRole('radio', { name: 'All' }));
  expect(screen.getByText('Position 1 of 4. First test.')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Next' }));
  expect(screen.getByRole('heading', { name: 'e4 was a good move.' })).toBeVisible();
});

it('says when the answers come', async () => {
  vi.spyOn(BlindTestApi, 'result').mockResolvedValue(null);
  render(<BlindTestAnswers />);
  expect(await screen.findByText('You see your answers here after the second test.')).toBeVisible();
});
