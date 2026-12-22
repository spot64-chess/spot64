import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { EndgameTableState } from '../api/types';
import { apiFetch, isDesktop } from '../platform';
import { EndgameTablesPanel } from './EndgameTables';

vi.mock('../platform', () => ({ apiBase: () => '/v1', apiFetch: vi.fn(), isDesktop: vi.fn() }));
const url = '/v1/app/endgame-tables';
const initial: EndgameTableState = {
  revision: 1, status: 'idle', files_done: 0, files_total: 220, bytes_done: 0, bytes_total: 979_000_000,
  bytes_per_second: null, error: null, error_code: null, installed: {
    complete: false, materials_covered: 0, materials_total: 110, files_on_disk: 0, bytes_on_disk: 0, rejected_files: [],
  },
};
const partial: EndgameTableState = {
  ...initial, revision: 4, status: 'cancelled', files_done: 12, bytes_done: 20_000_000,
  installed: { ...initial.installed, materials_covered: 4, files_on_disk: 12, bytes_on_disk: 20_000_000 },
};
function record(state: EndgameTableState) { return JSON.stringify(state) + '\n'; }

beforeEach(() => { vi.mocked(isDesktop).mockReturnValue(true); });
afterEach(() => { cleanup(); vi.resetAllMocks(); });

it('shows browser instructions without requesting the desktop route', () => {
  vi.mocked(isDesktop).mockReturnValue(false);
  render(<EndgameTablesPanel />);
  expect(screen.getByText(/place the files in your Spot64 data folder/)).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Download five-piece tables' })).toBeNull();
  expect(apiFetch).not.toHaveBeenCalled();
});

it('offers no download when the desktop API is unavailable', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(null, { status: 404 }));
  render(<EndgameTablesPanel />);
  expect(await screen.findByText(/place the files in your Spot64 data folder/)).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Download five-piece tables' })).toBeNull();
});

it('downloads only on demand, shows streamed progress, and can resume after cancellation', async () => {
  let stream!: ReadableStreamDefaultController<Uint8Array>;
  const running: EndgameTableState = { ...initial, revision: 2, status: 'running' };
  const next = { ...running, revision: 3, files_done: 12, bytes_done: 23_000_000, bytes_per_second: 2_000_000 };
  const send = (state: EndgameTableState) => stream.enqueue(new TextEncoder().encode(record(state)));
  vi.mocked(apiFetch)
    .mockResolvedValueOnce(new Response(record(initial)))
    .mockResolvedValueOnce(Response.json(running, { status: 202 }))
    .mockResolvedValueOnce(new Response(new ReadableStream({ start(controller) { stream = controller; send(next); } })))
    .mockResolvedValueOnce(Response.json({ ...next, revision: 4, status: 'cancelling' }));
  render(<EndgameTablesPanel />);
  const start = await screen.findByRole('button', { name: 'Download five-piece tables' });
  expect(apiFetch).toHaveBeenCalledTimes(1);
  expect(screen.getByText(/^Download size: 934 MiB\./)).toBeVisible();
  fireEvent.click(start);
  const bar = await screen.findByRole('progressbar', { name: 'Downloading tables' });
  expect(bar).toHaveAttribute('aria-valuetext', '12 of 220 files · 23.0 MB of 979.0 MB · 2.0 MB/s');
  expect(apiFetch).toHaveBeenCalledWith(url, { method: 'POST' });
  fireEvent.click(screen.getByRole('button', { name: 'Cancel download' }));
  expect(apiFetch).toHaveBeenCalledWith(url, { method: 'DELETE' });
  await act(async () => send({ ...partial, revision: 5 }));
  expect(screen.getByText('Positions with 5 pieces: incomplete (4 of 110 endings).')).toBeVisible();
  expect(screen.getByRole('button', { name: 'Download five-piece tables' })).toBeVisible();
  expect(screen.getByText('Download cancelled. Files that passed the check were kept.')).toBeVisible();
  expect(screen.getByText(/^Left to download: 915 MiB\./)).toBeVisible();
});

it('keeps files when confirmation is dismissed and removes them only after confirmation', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(record(partial)))
    .mockResolvedValueOnce(Response.json({ ...initial, revision: 5 }));
  render(<EndgameTablesPanel />);
  const remove = await screen.findByRole('button', { name: 'Remove five-piece tables' });
  fireEvent.click(remove);
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Keep tables' }));
  expect(apiFetch).toHaveBeenCalledTimes(1);
  fireEvent.click(remove);
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: 'Remove tables' }));
  expect(apiFetch).toHaveBeenCalledWith(url + '/files', { method: 'DELETE' });
  expect(await screen.findByText('Positions with 5 pieces: not installed.')).toBeVisible();
  expect(screen.queryByRole('button', { name: 'Remove five-piece tables' })).toBeNull();
});

it('shows a worker’s free-space refusal and allows another download', async () => {
  vi.mocked(apiFetch).mockResolvedValueOnce(new Response(record(initial)))
    .mockResolvedValueOnce(Response.json({ ...initial, revision: 2, status: 'running' }, { status: 202 }))
    .mockResolvedValueOnce(new Response(record({
      ...initial, revision: 3, status: 'failed',
      error: 'Not enough free space. Free some disk space and try again.',
      error_code: 'endgame_table_space',
    })));
  render(<EndgameTablesPanel />);
  fireEvent.click(await screen.findByRole('button', { name: 'Download five-piece tables' }));
  expect(await screen.findByRole('alert')).toHaveTextContent('Not enough free space. Free some disk space and try again.');
  expect(screen.getByRole('button', { name: 'Download five-piece tables' })).toBeEnabled();
});
