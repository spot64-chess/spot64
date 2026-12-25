import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import type { EndgameTableState } from '../api/types';
import { apiFetch, isDesktop } from '../platform';
import { EndgameOffer } from './EndgameOffer';

vi.mock('../platform', () => ({ apiBase: () => '/v1', apiFetch: vi.fn(), isDesktop: vi.fn() }));
const position = '8/8/3k4/8/3P4/4Q3/3K1r2/8 w - - 0 1';
const fourPieces = '8/8/3k4/8/8/4Q3/3K1r2/8 w - - 0 1';
const url = '/v1/app/endgame-tables';
const initial: EndgameTableState = {
  revision: 1, status: 'idle', files_done: 2, files_total: 220, bytes_done: 62_000_000, bytes_total: 979_611_840,
  bytes_per_second: null, error: null, error_code: null, installed: {
    complete: false, materials_covered: 1, materials_total: 110, covered_materials: ['KRvKQP'], files_on_disk: 2,
    bytes_on_disk: 62_000_000, rejected_files: [],
  },
};
const stream = (state: EndgameTableState) => new Response(`${JSON.stringify(state)}\n`);

beforeEach(() => { vi.mocked(isDesktop).mockReturnValue(true); });
afterEach(() => { cleanup(); vi.resetAllMocks(); localStorage.clear(); });

it('does not request tables for a browser or for a position with fewer than five pieces', () => {
  const view = render(<EndgameOffer fen={fourPieces} />);
  expect(apiFetch).not.toHaveBeenCalled();
  vi.mocked(isDesktop).mockReturnValue(false);
  view.rerender(<EndgameOffer fen={position} />);
  expect(apiFetch).not.toHaveBeenCalled();
  expect(screen.queryByRole('button', { name: 'Download' })).not.toBeInTheDocument();
});

it('offers only material not already covered by a partial installation, and remembers Not now', async () => {
  vi.mocked(apiFetch).mockImplementation(async () => stream(initial));
  const view = render(<EndgameOffer fen={position} />);
  await waitFor(() => expect(apiFetch).toHaveBeenCalledOnce());
  expect(screen.queryByRole('button', { name: 'Download' })).not.toBeInTheDocument();
  const uncovered = position.replace('4Q3', '4R3');
  view.rerender(<EndgameOffer fen={uncovered} />);
  expect(await screen.findByText('Exact endgame results need a download of 918 MB.')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Not now' }));
  view.unmount();
  render(<EndgameOffer fen={uncovered} />);
  await waitFor(() => expect(apiFetch).toHaveBeenCalledTimes(2));
  expect(screen.queryByRole('button', { name: 'Download' })).not.toBeInTheDocument();
  expect(vi.mocked(apiFetch).mock.calls.every(([path, init]) => path === `${url}/events` && !init?.method)).toBe(true);
});

it('downloads only after a click and cancels from the same engine pane', async () => {
  const idle = { ...initial, installed: { ...initial.installed, covered_materials: ['KRvKRP'] } };
  const running: EndgameTableState = { ...idle, revision: 2, status: 'running', bytes_done: 85_000_000 };
  const cancelled: EndgameTableState = { ...idle, revision: 3, status: 'cancelled' };
  vi.mocked(apiFetch).mockImplementation(async (path, init) => {
    if (init?.method === 'POST') return Response.json(running, { status: 202 });
    if (init?.method === 'DELETE') return Response.json(cancelled);
    if (path === `${url}/events`) return stream(idle);
    throw new Error('Unexpected table request');
  });
  render(<EndgameOffer fen={position} />);
  const download = await screen.findByRole('button', { name: 'Download' });
  expect(apiFetch).toHaveBeenCalledOnce();
  fireEvent.click(download);
  expect(await screen.findByRole('progressbar', { name: 'Downloading endgame tables' })).toHaveAttribute('value', '85000000');
  expect(apiFetch).toHaveBeenCalledWith(url, { method: 'POST' });
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
  expect(await screen.findByRole('button', { name: 'Download' })).toBeEnabled();
  expect(apiFetch).toHaveBeenCalledWith(url, { method: 'DELETE' });
  expect(screen.queryByRole('progressbar')).not.toBeInTheDocument();
});

it('says that the download failed and offers it again', async () => {
  const failed: EndgameTableState = { ...initial, revision: 2, status: 'failed', error: 'connection reset' };
  vi.mocked(apiFetch).mockImplementation(async () => stream(failed));
  render(<EndgameOffer fen={position.replace('4Q3', '4R3')} />);
  expect(await screen.findByText(/^Couldn't download the tables\./)).toBeVisible();
  expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled();
});
