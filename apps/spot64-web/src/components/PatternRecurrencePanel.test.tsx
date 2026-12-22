import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type { PlayerRecurrenceReport } from '../api/types';
import { mistakeRates } from './mistakeRates.test-fixtures';
import { PatternRecurrencePanel, usePatternRecurrence, type PracticeState } from './PatternRecurrencePanel';

export const recurrenceFixture: PlayerRecurrenceReport = {
  mistake_rates: mistakeRates(),
  player_id: 'owner', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20,
  coverage: { owned_saved_games: 8, ambiguous_played_time: 2 },
  caveat: 'Descriptive association only. 95% Wilson intervals assume independent owner moves; moves within games are correlated. Training did not necessarily cause a change.',
  patterns: [{
    code: 'threat_processing.missed_capture', name: 'Missed capture', provisional: false, first_training_at: '2026-10-10T12:00:00Z',
    status: 'comparison', reason: 'Enough analysed games.',
    before: { candidate_games: 3, games: 3, owner_moves: 60, occurrences: 21, per_100_moves: 35, wilson_95_per_100: [24.16, 47.63], excluded: {} },
    after: { candidate_games: 4, games: 3, owner_moves: 60, occurrences: 3, per_100_moves: 5, wilson_95_per_100: [1.72, 13.7], excluded: { unsupported_candidate_evidence: 1 } },
  }],
};

function LoadedPanel({ playerId, practice }: { playerId: string; practice: PracticeState }) {
  return <PatternRecurrencePanel source={usePatternRecurrence(playerId)} practice={practice} />;
}

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe('before/after Progress', () => {
  it('shows the rates and bars, with interval, coverage and sample details folded away', async () => {
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue(recurrenceFixture);
    render(<LoadedPanel playerId="owner" practice="pattern" />);
    const pattern = await screen.findByRole('region', { name: 'Missed capture' });
    expect(within(pattern).getByText('35 → 5 times per 100 moves')).toBeVisible();
    const before = within(pattern).getByRole('meter', { name: 'Before practice' });
    const after = within(pattern).getByRole('meter', { name: 'After practice' });
    expect(before).toHaveAttribute('aria-valuetext', '35 times per 100 moves');
    expect(after).toHaveAttribute('aria-valuetext', '5 times per 100 moves');
    expect(before).toHaveAttribute('max', '35');
    expect(after).toHaveAttribute('max', '35');
    expect(before).toHaveAttribute('value', '35');
    expect(after).toHaveAttribute('value', '5');
    expect(screen.queryByRole('button', { name: 'Download for your coach' })).not.toBeInTheDocument();
    const summary = screen.getByText('How this is counted');
    const rules = summary.closest('details')!;
    expect(rules).not.toHaveAttribute('open');
    expect(within(rules).getByText('3 games, 60 of your moves: 21 times.')).not.toBeVisible();
    fireEvent.click(summary);
    expect(rules).toHaveAttribute('open');
    expect(within(rules).getByText('3 games, 60 of your moves: 21 times.')).toBeVisible();
    expect(within(rules).getByText('3 games, 60 of your moves: 3 times.')).toBeVisible();
    expect(within(rules).getByText(/First practised/)).toHaveTextContent(/First practised .*2026/);
    expect(within(rules).getByText('95% Wilson interval: 24.16–47.63 per 100 moves')).toBeVisible();
    expect(within(rules).getByText(/assume independent owner moves/)).toHaveTextContent('correlated');
    expect(within(rules).getByText('Unsupported candidate evidence: 1')).toBeVisible();
    expect(within(rules).getByText('Ambiguous played time: 2')).toBeVisible();
  });

  it('keeps fractional rates readable and distinguishes a very small positive rate from zero', async () => {
    const row = recurrenceFixture.patterns[0];
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [{
      ...row,
      before: { ...row.before, per_100_moves: 100 / 9 },
      after: { ...row.after, per_100_moves: 0.006 },
    }] });
    render(<LoadedPanel playerId="owner" practice="pattern" />);
    expect(await screen.findByText('11.11 → <0.01 times per 100 moves')).toBeVisible();
    expect(screen.getByRole('meter', { name: 'After practice' })).toHaveAttribute('aria-valuetext', '<0.01 times per 100 moves');
  });

  it.each([
    { before: 5, after: 35, max: 35 },
    { before: 0, after: 0, max: 1 },
  ])('scales both bars together when rates are $before and $after', async ({ before, after, max }) => {
    const row = recurrenceFixture.patterns[0];
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [{
      ...row,
      before: { ...row.before, per_100_moves: before },
      after: { ...row.after, per_100_moves: after },
    }] });
    render(<LoadedPanel playerId="owner" practice="pattern" />);
    expect(await screen.findByText(`${before} → ${after} times per 100 moves`)).toBeVisible();
    const beforeBar = screen.getByRole('meter', { name: 'Before practice' });
    const afterBar = screen.getByRole('meter', { name: 'After practice' });
    expect(beforeBar).toHaveAttribute('max', String(max));
    expect(afterBar).toHaveAttribute('max', String(max));
    expect(beforeBar).toHaveAttribute('value', String(before));
    expect(afterBar).toHaveAttribute('value', String(after));
  });

  it('does not list unpractised patterns alongside practised patterns', async () => {
    const row = recurrenceFixture.patterns[0];
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [
      row,
      { ...row, code: 'a', name: 'Knight fork', provisional: false, first_training_at: null, status: 'not_enough_games' },
      { ...row, code: 'b', name: 'Allowed checkmate', provisional: false, first_training_at: null, status: 'not_enough_games' },
    ] });
    render(<LoadedPanel playerId="owner" practice="pattern" />);
    expect(await screen.findByText('35 → 5 times per 100 moves')).toBeVisible();
    expect(screen.queryByText('Knight fork')).not.toBeInTheDocument();
    expect(screen.queryByText('Allowed checkmate')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Knight fork' })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Allowed checkmate' })).not.toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Missed capture' })).toBeVisible();
  });

  it('shows one progress line per practised pattern, without invented rates', async () => {
    const row = recurrenceFixture.patterns[0];
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [{
      ...row, status: 'not_enough_games',
      before: { ...row.before, games: 4, owner_moves: 80, occurrences: null, per_100_moves: null, wilson_95_per_100: null },
      after: { ...row.after, games: 1, owner_moves: 20, occurrences: null, per_100_moves: null, wilson_95_per_100: null },
    }, {
      ...row, code: 'fork', name: 'Knight fork', status: 'not_enough_games',
      before: { ...row.before, games: 2, owner_moves: 40, per_100_moves: null, wilson_95_per_100: null },
      after: { ...row.after, games: 0, owner_moves: 0, occurrences: null, per_100_moves: null, wilson_95_per_100: null },
    }] });
    render(<LoadedPanel playerId="owner" practice="pattern" />);
    expect(await screen.findByRole('region', { name: 'Missed capture' })).toHaveTextContent('Missed capture · Before: 3 of 3 games · After: 1 of 3 games');
    expect(screen.getByRole('region', { name: 'Knight fork' })).toHaveTextContent('Knight fork · Before: 2 of 3 games · After: 0 of 3 games');
    expect(screen.queryByRole('meter')).not.toBeInTheDocument();
    expect(screen.queryByText(/times per 100 moves/)).not.toBeInTheDocument();
  });

  it.each([
    { patterns: [] },
    { patterns: [{ ...recurrenceFixture.patterns[0], provisional: false, first_training_at: null, status: 'not_enough_games' as const }] },
  ])('shows only an invitation to practise when nothing has been practised', async ({ patterns }) => {
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns });
    render(<LoadedPanel playerId="owner" practice="pattern" />);
    const link = await screen.findByRole('link', { name: 'Practise a recurring pattern' });
    expect(link.closest('p')).toHaveTextContent('Practise a recurring pattern to see whether it shows up less in your games.');
    expect(link).toHaveAttribute('href', '#recurring-pattern');
    expect(screen.queryByText('How this is counted')).not.toBeInTheDocument();
    expect(screen.queryByRole('meter')).not.toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });

  it('does not link to practise when the player has no recurring pattern yet', async () => {
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [] });
    render(<LoadedPanel playerId="owner" practice="none" />);
    expect(await screen.findByText('Once a mistake repeats in your games, practise it to see whether it shows up less.')).toBeVisible();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('makes no claim about repeated mistakes while the recurring pattern is not known', async () => {
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [] });
    const view = render(<LoadedPanel playerId="owner" practice="unavailable" />);
    const panel = await screen.findByRole('region', { name: 'Before and after practice' });
    expect(await within(panel).findByText('Practise a recurring pattern to see whether it shows up less in your games.')).toBeVisible();
    expect(within(panel).queryByRole('link')).not.toBeInTheDocument();
    expect(within(panel).queryByText(/Once a mistake repeats/)).not.toBeInTheDocument();

    view.rerender(<LoadedPanel playerId="owner" practice="loading" />);
    expect(within(panel).getByRole('status')).toHaveTextContent('Loading pattern comparison…');
    expect(within(panel).queryByText(/Once a mistake repeats|Practise a recurring pattern/)).not.toBeInTheDocument();
  });

  it('keeps failure and retry local and discards another owner’s late response', async () => {
    const old = Promise.withResolvers<PlayerRecurrenceReport>();
    const read = vi.spyOn(ApiClient, 'getPatternRecurrence')
      .mockReturnValueOnce(old.promise)
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce(recurrenceFixture);
    const view = render(<><p>Other Profile panel</p><LoadedPanel playerId="old-owner" practice="pattern" /></>);
    view.rerender(<><p>Other Profile panel</p><LoadedPanel playerId="owner" practice="pattern" /></>);
    expect(await screen.findByRole('alert')).toHaveTextContent('offline');
    old.resolve({ ...recurrenceFixture, player_id: 'old-owner' });
    expect(screen.getByText('Other Profile panel')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('35 → 5 times per 100 moves')).toBeInTheDocument();
    expect(read).toHaveBeenLastCalledWith('owner');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

});
