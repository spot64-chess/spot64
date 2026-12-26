import { fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type { ConceptResultsReport } from '../api/types';
import { conceptResultsFixture } from './conceptResults.test-fixtures';
import { mistakeRate, mistakeRates, recurrenceReport } from './mistakeRates.test-fixtures';
import { WhatYouKnow } from './WhatYouKnow';

const noGames = recurrenceReport({ mistake_rates: mistakeRates({ games: 0, moves: 0, rates: [] }) });
const recurrence = { report: noGames, error: null, refresh: () => {} };

afterEach(() => vi.restoreAllMocks());

it('loads, retries a failed request and names ideas with no evidence', async () => {
  const pending = Promise.withResolvers<ConceptResultsReport>();
  const empty: ConceptResultsReport = { ...conceptResultsFixture, concepts: [conceptResultsFixture.concepts[1]!] };
  vi.spyOn(ApiClient, 'getPlayerConcepts')
    .mockReturnValueOnce(pending.promise)
    .mockResolvedValue(empty);
  render(<WhatYouKnow playerId="profile-player" recurrence={recurrence} />);
  const panel = within(screen.getByRole('region', { name: 'What you know' }));
  expect(panel.getByRole('status')).toHaveTextContent('Loading your results');
  pending.reject(new Error('Offline'));
  expect(await panel.findByRole('alert')).toHaveTextContent('Results unavailable');
  fireEvent.click(panel.getByRole('button', { name: 'Try again' }));
  expect(await panel.findByText(/^No results yet/)).toBeVisible();
  expect(panel.getByText('Outpost')).not.toBeVisible();
  fireEvent.click(panel.getByText('Ideas to practise'));
  expect(panel.getByText('Outpost')).toBeVisible();
});

it('keeps rates, practice, shared parts and the link to a good move separate', async () => {
  vi.spyOn(ApiClient, 'getPlayerConcepts').mockResolvedValue(conceptResultsFixture);
  const report = recurrenceReport({ mistake_rates: mistakeRates({ rates: [
    mistakeRate({ provisional: true }), mistakeRate({ code: 'legacy.fork', name: 'Legacy fork' }),
  ] }) });
  const onNavigate = vi.fn();
  render(<WhatYouKnow playerId="profile-player" recurrence={{ ...recurrence, report }} onNavigate={onNavigate} />);
  expect(await screen.findByRole('heading', { name: 'Tactics' })).toBeVisible();
  expect(screen.getByText('Games, Lessons, Puzzles, Good moves')).toBeVisible();
  expect(screen.getByText('One piece attacks two targets.')).not.toBeVisible();
  fireEvent.click(screen.getByText('Fork'));
  expect(screen.getByText('One piece attacks two targets.')).toBeVisible();
  expect(screen.getByText('Knight fork (provisional)')).toBeVisible();
  expect(screen.getByText(/1.0 per 100 moves \(0.4–2.0 likely range\)/)).toBeVisible();
  expect(screen.queryByText('Legacy fork')).not.toBeInTheDocument();
  expect(screen.getByText(/2 of 4 solved at the first try. A figure needs 5 results./)).toBeVisible();
  expect(screen.getByText(/6 of 8 solved at the first try. 75% \(45%–91% likely range\)/)).toBeVisible();
  expect(screen.getByText('3 puzzles shared with Double attack. No separate figure.')).toBeVisible();
  expect(screen.getByText('Forking checks only. 1 checked move.')).toBeVisible();
  const link = screen.getByRole('link', { name: 'Move 7 as Black, Nxd2+, against Fixture White' });
  expect(link).toHaveAttribute('href', '/games/review-game/analysis?ply=14');
  fireEvent.click(link);
  expect(onNavigate).toHaveBeenCalledWith('/games/review-game/analysis?ply=14');
});

it('lists an idea with only shared evidence as one to practise, with the number of puzzles', async () => {
  const shared = { source: 'puzzles', type: 'one_to_many', note: null, solved: null, share: null, interval_95: null } as const;
  const [fork, outpost] = conceptResultsFixture.concepts;
  const passedPawn = { ...outpost!, id: 'passed_pawn', name: 'Passed pawn', practice: [{ ...shared, shared_with: ['Pawn promotion'], counted: 6 }] };
  const kingSafety = { ...outpost!, id: 'king_safety', name: 'King safety', practice: [{ ...shared, shared_with: ['King attack'], counted: 1 }] };
  vi.spyOn(ApiClient, 'getPlayerConcepts')
    .mockResolvedValueOnce({ ...conceptResultsFixture, concepts: [fork!, passedPawn, kingSafety] })
    .mockResolvedValueOnce({ ...conceptResultsFixture, concepts: [passedPawn] });
  const { unmount } = render(<WhatYouKnow playerId="profile-player" recurrence={recurrence} />);
  fireEvent.click(await screen.findByText('Ideas to practise'));
  expect(screen.getByText('Passed pawn: 6 puzzles shared with Pawn promotion')).toBeVisible();
  expect(screen.getByText('King safety: 1 puzzle shared with King attack')).toBeVisible();
  expect(screen.queryByRole('heading', { name: 'Piece placement' })).not.toBeInTheDocument();
  expect(screen.queryByText(/^No (idea|results yet\. Analyse)/)).not.toBeInTheDocument();
  unmount();

  render(<WhatYouKnow playerId="profile-player" recurrence={recurrence} />);
  expect(await screen.findByText(/^No idea has results of its own yet/)).toBeVisible();
});

it('shows known practice when game results are unavailable without guessing which ideas have no evidence', async () => {
  vi.spyOn(ApiClient, 'getPlayerConcepts').mockResolvedValue(conceptResultsFixture);
  const refresh = vi.fn();
  render(<WhatYouKnow playerId="profile-player" recurrence={{ report: null, error: 'Offline', refresh }} />);
  expect(await screen.findByRole('alert')).toHaveTextContent('Game results unavailable');
  expect(screen.getByText('Lessons, Puzzles, Good moves')).toBeVisible();
  expect(screen.queryByText('Ideas to practise')).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
  expect(refresh).toHaveBeenCalledOnce();
});
