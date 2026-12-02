import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type { PatternRecurrenceReport } from '../api/types';
import { PatternRecurrencePanel } from './PatternRecurrencePanel';

export const recurrenceFixture: PatternRecurrenceReport = {
  player_id: 'owner', minimum_games_per_period: 3, minimum_owner_moves_per_game: 20,
  coverage: { owned_saved_games: 8, ambiguous_played_time: 2 },
  caveat: 'Descriptive association only. 95% Wilson intervals assume independent owner moves; moves within games are correlated. Training did not necessarily cause a change.',
  patterns: [{
    code: 'threat_processing.missed_capture', name: 'Missed capture', first_training_at: '2026-10-10T12:00:00Z',
    status: 'comparison', reason: 'Enough analysed games.',
    before: { candidate_games: 3, games: 3, owner_moves: 60, occurrences: 21, per_100_moves: 35, wilson_95_per_100: [24.16, 47.63], excluded: {} },
    after: { candidate_games: 4, games: 3, owner_moves: 60, occurrences: 3, per_100_moves: 5, wilson_95_per_100: [1.72, 13.7], excluded: { unsupported_candidate_evidence: 1 } },
  }],
};

afterEach(() => { cleanup(); vi.restoreAllMocks(); vi.unstubAllGlobals(); });

describe('before/after Progress', () => {
  it('shows plain period counts, with intervals and coverage in one disclosure', async () => {
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue(recurrenceFixture);
    render(<PatternRecurrencePanel playerId="owner" />);
    const pattern = await screen.findByRole('region', { name: 'Missed capture' });
    expect(within(pattern).getByText('Compared')).toBeInTheDocument();
    const before = within(pattern).getByRole('region', { name: 'Before practice' });
    expect(before).toHaveTextContent('3 games, 60 of your moves: 21 times (35.00 per 100 moves)');
    expect(within(pattern).getByRole('region', { name: 'After practice' })).toHaveTextContent('3 games, 60 of your moves: 3 times (5.00 per 100 moves)');
    expect(within(pattern).getByText(/First practised/)).toHaveTextContent(/First practised .*2026/);
    expect(pattern.querySelector('time')).toHaveAttribute('datetime', '2026-10-10T12:00:00Z');
    expect(within(pattern).queryByText(/Wilson interval/)).not.toBeInTheDocument();
    const summary = screen.getByText('How this is counted');
    const rules = summary.closest('details')!;
    expect(rules).not.toHaveAttribute('open');
    fireEvent.click(summary);
    expect(rules).toHaveAttribute('open');
    expect(within(rules).getByText('95% Wilson interval: 24.16–47.63 per 100 moves')).toBeVisible();
    expect(within(rules).getByText(/assume independent owner moves/)).toHaveTextContent('correlated');
    expect(within(rules).getByText('Unsupported candidate evidence: 1')).toBeVisible();
    expect(within(rules).getByText('Ambiguous played time: 2')).toBeVisible();
  });

  it('collapses unpractised patterns into a single line, without extra sections', async () => {
    const row = recurrenceFixture.patterns[0];
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [
      row,
      { ...row, code: 'a', name: 'Knight fork', first_training_at: null, status: 'not_enough_games' },
      { ...row, code: 'b', name: 'Allowed checkmate', first_training_at: null, status: 'not_enough_games' },
    ] });
    render(<PatternRecurrencePanel playerId="owner" />);
    expect(await screen.findByText('Not practised yet: Knight fork, Allowed checkmate.')).toBeVisible();
    expect(screen.queryByRole('region', { name: 'Knight fork' })).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Allowed checkmate' })).not.toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Missed capture' })).toBeVisible();
  });

  it('leaves insufficient rates unavailable and gives the required and actual game counts', async () => {
    const row = recurrenceFixture.patterns[0];
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [{
      ...row, status: 'not_enough_games',
      before: { ...row.before, games: 2, owner_moves: 40, occurrences: null, per_100_moves: null, wilson_95_per_100: null },
      after: { ...row.after, games: 1, owner_moves: 20, occurrences: null, per_100_moves: null, wilson_95_per_100: null },
    }] });
    render(<PatternRecurrencePanel playerId="owner" />);
    expect(await screen.findByText('Not enough games yet: needs 3 games on each side with at least 20 of your moves; so far 2 before and 1 after.')).toBeVisible();
    expect(screen.getAllByText('Not enough games')).toHaveLength(2);
    expect(screen.queryByText(/0 times/)).not.toBeInTheDocument();
  });

  it('explains an empty report in one line', async () => {
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue({ ...recurrenceFixture, patterns: [] });
    render(<PatternRecurrencePanel playerId="owner" />);
    expect(await screen.findByText('Practise a recurring pattern to see whether it shows up less in your games.')).toBeVisible();
  });

  it('keeps failure and retry local and discards another owner’s late response', async () => {
    const old = Promise.withResolvers<PatternRecurrenceReport>();
    const read = vi.spyOn(ApiClient, 'getPatternRecurrence')
      .mockReturnValueOnce(old.promise)
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce(recurrenceFixture);
    const view = render(<><p>Other Profile panel</p><PatternRecurrencePanel playerId="old-owner" /></>);
    view.rerender(<><p>Other Profile panel</p><PatternRecurrencePanel playerId="owner" /></>);
    expect(await screen.findByRole('alert')).toHaveTextContent('offline');
    old.resolve({ ...recurrenceFixture, player_id: 'old-owner' });
    expect(screen.getByText('Other Profile panel')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('Compared')).toBeInTheDocument();
    expect(read).toHaveBeenLastCalledWith('owner');
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('downloads exactly one ZIP only on click, shows loading and recovers locally from failure', async () => {
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue(recurrenceFixture);
    const pending = Promise.withResolvers<Blob>();
    const packet = new Blob(['packet bytes'], { type: 'application/zip' });
    const download = vi.spyOn(ApiClient, 'getCoachPacket')
      .mockReturnValueOnce(pending.promise)
      .mockRejectedValueOnce(new Error('local server unavailable'))
      .mockResolvedValueOnce(packet);
    const create = vi.fn().mockReturnValue('blob:coach-packet');
    const revoke = vi.fn();
    vi.stubGlobal('URL', { createObjectURL: create, revokeObjectURL: revoke });
    const clicked: Array<{ href: string; filename: string }> = [];
    vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      clicked.push({ href: this.href, filename: this.download });
    });
    render(<PatternRecurrencePanel playerId="owner" />);
    await screen.findByText('Compared');
    expect(download).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Download for your coach' }));
    expect(screen.getByRole('button', { name: 'Preparing…' })).toBeDisabled();
    expect(create).not.toHaveBeenCalled();
    await act(async () => { pending.resolve(packet); });
    expect(download).toHaveBeenCalledExactlyOnceWith('owner', expect.any(AbortSignal));
    expect(create).toHaveBeenCalledExactlyOnceWith(packet);
    expect(clicked).toEqual([{ href: 'blob:coach-packet', filename: 'spot64-coach-packet.zip' }]);
    expect(revoke).toHaveBeenCalledExactlyOnceWith('blob:coach-packet');
    expect(document.querySelector('a[download]')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: 'Download for your coach' }));
    expect(await screen.findByRole('alert')).toHaveTextContent("Coach packet unavailable: Couldn't download the coach packet.");
    expect(screen.getByText('Compared')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Download for your coach' }));
    await waitFor(() => expect(clicked).toHaveLength(2));
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });

  it('aborts and discards old-owner and unmounted downloads even if the transport resolves late', async () => {
    vi.spyOn(ApiClient, 'getPatternRecurrence').mockResolvedValue(recurrenceFixture);
    const old = Promise.withResolvers<Blob>();
    const unmounted = Promise.withResolvers<Blob>();
    const download = vi.spyOn(ApiClient, 'getCoachPacket')
      .mockReturnValueOnce(old.promise).mockReturnValueOnce(unmounted.promise);
    const create = vi.fn();
    vi.stubGlobal('URL', { createObjectURL: create, revokeObjectURL: vi.fn() });
    const view = render(<PatternRecurrencePanel playerId="old-owner" />);
    fireEvent.click(screen.getByRole('button', { name: 'Download for your coach' }));
    const oldSignal = download.mock.calls[0][1]!;
    view.rerender(<PatternRecurrencePanel playerId="owner" />);
    expect(oldSignal.aborted).toBe(true);
    expect(screen.getByRole('button', { name: 'Download for your coach' })).toBeEnabled();
    await act(async () => { old.resolve(new Blob(['old owner'])); });
    expect(create).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Download for your coach' }));
    const currentSignal = download.mock.calls[1][1]!;
    view.unmount();
    expect(currentSignal.aborted).toBe(true);
    await act(async () => { unmounted.resolve(new Blob(['unmounted owner'])); });
    expect(create).not.toHaveBeenCalled();
  });
});
