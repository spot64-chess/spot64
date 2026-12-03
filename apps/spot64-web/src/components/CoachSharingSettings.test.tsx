import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiClient } from '../api/client';
import type { SharedCoachRead } from '../api/types';
import { CoachSharingSettings } from './CoachSharingSettings';

const ana: SharedCoachRead = { coach_id: 'ana-code', display_name: 'Ana', linked_at: '2026-12-01T12:30:00Z' };
const unnamed: SharedCoachRead = { coach_id: 'unnamed-code', display_name: null, linked_at: '2026-12-02T01:00:00Z' };
const coaches = (...entries: SharedCoachRead[]) => ({ player_id: 'player-1', coaches: entries });

beforeEach(() => {
  localStorage.clear();
  localStorage.setItem('spot64_player_id', 'player-1');
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe('Coach sharing settings', () => {
  it('shares with the trimmed code, refreshes the list and announces the coach by name', async () => {
    const read = vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValueOnce(coaches()).mockResolvedValueOnce(coaches(ana));
    const share = vi.spyOn(ApiClient, 'shareWithCoach').mockResolvedValue(undefined);
    render(<CoachSharingSettings />);
    await screen.findByText('You do not share with a coach.');
    const input = screen.getByRole('textbox', { name: 'Coach code' });
    fireEvent.change(input, { target: { value: '  ana-code  ' } });
    fireEvent.click(screen.getByRole('button', { name: 'Share' }));
    expect(await screen.findByRole('button', { name: 'Stop sharing with Ana' })).toBeInTheDocument();
    expect(await screen.findByText('Now sharing with Ana.')).toHaveAttribute('role', 'status');
    expect(share).toHaveBeenCalledExactlyOnceWith('player-1', 'ana-code');
    expect(read.mock.calls).toEqual([['player-1'], ['player-1']]);
    expect(input).toHaveValue('');
  });

  it('uses a neutral success message when the coach has no name', async () => {
    vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValueOnce(coaches()).mockResolvedValueOnce(coaches(unnamed));
    vi.spyOn(ApiClient, 'shareWithCoach').mockResolvedValue(undefined);
    render(<CoachSharingSettings />);
    await screen.findByText('You do not share with a coach.');
    fireEvent.change(screen.getByRole('textbox', { name: 'Coach code' }), { target: { value: 'unnamed-code' } });
    fireEvent.click(screen.getByRole('button', { name: 'Share' }));
    expect(await screen.findByText('Now sharing with this coach.')).toHaveAttribute('role', 'status');
    expect(screen.getByRole('button', { name: 'Stop sharing with Unnamed coach' })).toBeInTheDocument();
  });

  it.each(['', '   '])('shows a field error for an empty code without making a share request: %j', async value => {
    vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValue(coaches());
    const share = vi.spyOn(ApiClient, 'shareWithCoach');
    render(<CoachSharingSettings />);
    await screen.findByText('You do not share with a coach.');
    const input = screen.getByRole('textbox', { name: 'Coach code' });
    fireEvent.change(input, { target: { value } });
    fireEvent.click(screen.getByRole('button', { name: 'Share' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Enter a coach code.');
    expect(input).toHaveAccessibleDescription('Enter a coach code.');
    expect(input).toHaveFocus();
    expect(share).not.toHaveBeenCalled();
  });

  it('shows the server error and keeps the code available for editing', async () => {
    const read = vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValue(coaches());
    vi.spyOn(ApiClient, 'shareWithCoach').mockRejectedValue(new Error('Could not share with this coach: No player has this coach code'));
    render(<CoachSharingSettings />);
    await screen.findByText('You do not share with a coach.');
    const input = screen.getByRole('textbox', { name: 'Coach code' });
    fireEvent.change(input, { target: { value: 'wrong-code' } });
    fireEvent.click(screen.getByRole('button', { name: 'Share' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not share with this coach: No player has this coach code');
    expect(input).toHaveValue('wrong-code');
    expect(read).toHaveBeenCalledTimes(1);
  });

  it('lists names and date-only sharing dates without exposing coach codes', async () => {
    vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValue(coaches(ana, unnamed));
    render(<CoachSharingSettings />);
    expect(screen.getByRole('region', { name: 'Share with a coach' })).toBeInTheDocument();
    await screen.findByRole('button', { name: 'Stop sharing with Ana' });
    const [first, second] = within(screen.getByRole('list', { name: 'Coaches you share with' })).getAllByRole('listitem');
    expect(first).toHaveTextContent('Ana');
    expect(first).toHaveTextContent('Shared 1 Dec 2026');
    expect(within(first).getByText('1 Dec 2026', { exact: true })).toHaveAttribute('dateTime', ana.linked_at);
    expect(second).toHaveTextContent('Unnamed coach');
    expect(second).toHaveTextContent('Shared 2 Dec 2026');
    expect(within(second).getByText('2 Dec 2026', { exact: true })).toHaveAttribute('dateTime', unnamed.linked_at);
    expect(first).not.toHaveTextContent('UTC');
    expect(second).not.toHaveTextContent('UTC');
    expect(within(second).getByRole('button', { name: 'Stop sharing with Unnamed coach' })).toBeInTheDocument();
    expect(screen.queryByText('You do not share with a coach.')).not.toBeInTheDocument();
  });

  it('shows the sharing day in the player’s own time zone, not the UTC day', async () => {
    const zone = process.env.TZ;
    process.env.TZ = 'Pacific/Kiritimati'; // UTC+14: 14:34 UTC on 2 Dec is already 3 Dec there.
    try {
      // The server's format: microseconds and an offset.
      const late = { coach_id: 'late-code', display_name: 'Lee', linked_at: '2026-12-02T14:34:20.577106Z' };
      vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValue(coaches(late));
      render(<CoachSharingSettings />);
      await screen.findByRole('button', { name: 'Stop sharing with Lee' });
      const [row] = within(screen.getByRole('list', { name: 'Coaches you share with' })).getAllByRole('listitem');
      expect(row).toHaveTextContent('Shared 3 Dec 2026');
    } finally {
      if (zone === undefined) delete process.env.TZ; else process.env.TZ = zone;
    }
  });

  it('requires confirmation, supports cancellation, then removes the row and restores focus', async () => {
    vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValue(coaches(ana));
    const stop = vi.spyOn(ApiClient, 'stopSharingWithCoach').mockResolvedValue(undefined);
    render(<CoachSharingSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Stop sharing with Ana' }));
    expect(stop).not.toHaveBeenCalled();
    const confirm = screen.getByRole('button', { name: 'Stop sharing with Ana — confirm' });
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    expect(stop).not.toHaveBeenCalled();
    expect(confirm).toHaveAccessibleName('Stop sharing with Ana');
    fireEvent.click(confirm);
    fireEvent.click(screen.getByRole('button', { name: 'Stop sharing with Ana — confirm' }));
    expect(await screen.findByText('Stopped sharing with Ana.')).toHaveAttribute('role', 'status');
    expect(stop).toHaveBeenCalledExactlyOnceWith('player-1', 'ana-code');
    expect(screen.getByText('You do not share with a coach.')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Stop sharing with Ana/ })).not.toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Coaches you share with' })).toHaveFocus();
  });

  it('keeps the row on a failed stop-sharing request', async () => {
    vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValue(coaches(ana, unnamed));
    vi.spyOn(ApiClient, 'stopSharingWithCoach').mockRejectedValue(new Error('Could not stop sharing: Connection lost'));
    render(<CoachSharingSettings />);
    fireEvent.click(await screen.findByRole('button', { name: 'Stop sharing with Ana' }));
    fireEvent.click(screen.getByRole('button', { name: 'Stop sharing with Ana — confirm' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not stop sharing: Connection lost');
    expect(screen.getByRole('button', { name: 'Stop sharing with Ana — confirm' })).toBeEnabled();
    expect(screen.getByRole('button', { name: 'Stop sharing with Unnamed coach' })).toBeInTheDocument();
  });

  it('shows loading, a load error and retries into the empty state', async () => {
    const read = vi.spyOn(ApiClient, 'getSharedCoaches').mockRejectedValueOnce(new Error('Could not load your coaches')).mockResolvedValueOnce(coaches());
    render(<CoachSharingSettings />);
    expect(screen.getByText('Loading coaches…')).toHaveAttribute('role', 'status');
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your coaches');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByText('You do not share with a coach.')).toBeInTheDocument();
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(read.mock.calls).toEqual([['player-1'], ['player-1']]);
  });

  it('does not mistake a failed list refresh for a failed share', async () => {
    vi.spyOn(ApiClient, 'getSharedCoaches').mockResolvedValueOnce(coaches()).mockRejectedValueOnce(new Error('Could not load your coaches')).mockResolvedValueOnce(coaches(ana));
    const share = vi.spyOn(ApiClient, 'shareWithCoach').mockResolvedValue(undefined);
    render(<CoachSharingSettings />);
    await screen.findByText('You do not share with a coach.');
    const input = screen.getByRole('textbox', { name: 'Coach code' });
    fireEvent.change(input, { target: { value: 'ana-code' } });
    fireEvent.click(screen.getByRole('button', { name: 'Share' }));
    expect(await screen.findByText('Now sharing with this coach.')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Could not load your coaches');
    expect(input).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('button', { name: 'Stop sharing with Ana' })).toBeInTheDocument();
    expect(share).toHaveBeenCalledTimes(1);
  });

  it('does not fetch or make sharing controls available without a player', () => {
    localStorage.removeItem('spot64_player_id');
    const read = vi.spyOn(ApiClient, 'getSharedCoaches');
    render(<CoachSharingSettings />);
    expect(screen.getByText('Create your player from Today to share with a coach.')).toBeInTheDocument();
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(read).not.toHaveBeenCalled();
  });
});
