import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { initializeDesktop, refreshDesktopConnection, restartDesktopServer, showServerLog } from '../platform';
import { type StartupFailure, type StartupFailureKind } from '../errorWords';
import { DesktopHost } from './DesktopHost';

vi.mock('../platform', () => ({
  initializeDesktop: vi.fn(), refreshDesktopConnection: vi.fn(), restartDesktopServer: vi.fn(), showServerLog: vi.fn(),
  apiBase: () => '/v1', apiFetch: async () => new Response(''), subscribeUpdateStatus: async () => {},
  isDesktop: () => true, FEEDBACK_URL_LIMIT: 8000, feedbackIssueUrl: () => 'https://example.test',
  openFeedbackIssue: vi.fn(), updateStatus: async () => ({ installedVersion: '1.2.3' }),
}));

const stopped: StartupFailure = { kind: 'stopped', message: 'Process exited', logPath: '/tmp/spot64/server.log' };

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal('innerWidth', 1440);
  vi.mocked(initializeDesktop).mockReset().mockImplementation(async open => { open?.(false); });
  vi.mocked(refreshDesktopConnection).mockReset().mockResolvedValue(undefined);
  vi.mocked(restartDesktopServer).mockReset().mockResolvedValue(undefined);
  vi.mocked(showServerLog).mockReset().mockResolvedValue(undefined);
});
afterEach(() => {
  cleanup();
  window.history.replaceState({}, '', '/');
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

async function renderFailure(failure: StartupFailure) {
  vi.mocked(initializeDesktop).mockRejectedValueOnce(failure);
  await act(async () => { render(<DesktopHost />); });
}

describe('desktop failure screen', () => {
  it.each<[StartupFailureKind, string]>([
    ['could_not_launch', 'Spot64 could not open a file it needs to start.'],
    ['port_in_use', 'Another program is using the port Spot64 needs.'],
    ['timed_out', 'Spot64 did not finish starting within 30 seconds.'],
    ['stopped', 'Part of Spot64 stopped before it was ready.'],
    ['database', 'Spot64 could not open or upgrade your saved games and progress.'],
  ])('shows plain wording for %s and hides technical details', async (kind, sentence) => {
    await renderFailure({ ...stopped, kind });
    expect(screen.getByRole('heading', { name: "Spot64 couldn't start" })).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent(sentence);
    expect(screen.getByText('Technical details').closest('details')).not.toHaveAttribute('open');
    expect(screen.getByText(/Process exited/)).not.toBeVisible();
  });

  it('reveals logs, prefills a private review of the feedback, and retries', async () => {
    await renderFailure(stopped);
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Show log file' })); });
    expect(showServerLog).toHaveBeenCalledOnce();
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Report a problem' })); });
    expect(screen.getByLabelText('Summary')).toHaveValue("Spot64 couldn't start");
    expect(screen.getByLabelText('Details (optional)')).toHaveValue('Start-up failure: stopped');
    expect(screen.getByRole('region', { name: 'Issue preview' })).toHaveTextContent('Spot64 1.2.3');
    expect(screen.queryByRole('navigation', { name: 'Main navigation' })).not.toBeInTheDocument();
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Try again' })); });
    expect(restartDesktopServer).toHaveBeenCalledOnce();
    expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeInTheDocument();
  });

  it('copies the database diagnosis with the process status and log path', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    const original = Object.getOwnPropertyDescriptor(navigator, 'clipboard');
    Object.defineProperty(navigator, 'clipboard', { configurable: true, value: { writeText } });
    try {
      await renderFailure({ kind: 'database', message: 'The server stopped during start: signal: 9 (SIGKILL)', logPath: '/tmp/spot64 test/logs/server.log' });
      fireEvent.click(screen.getByText('Technical details'));
      await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Copy' })); });
      expect(writeText).toHaveBeenCalledWith('Start-up failure: database\nThe server stopped during start: signal: 9 (SIGKILL)\nLog file: /tmp/spot64 test/logs/server.log');
      expect(screen.getByRole('status')).toHaveTextContent('Technical details copied.');
    } finally {
      if (original) Object.defineProperty(navigator, 'clipboard', original);
      else Reflect.deleteProperty(navigator, 'clipboard');
    }
  });

  it('replaces application screens when the server dies later', async () => {
    vi.mocked(refreshDesktopConnection).mockRejectedValueOnce(stopped);
    await act(async () => { render(<DesktopHost />); });
    expect(screen.getByRole('navigation', { name: 'Main navigation' })).toBeInTheDocument();
    await act(async () => { await vi.advanceTimersByTimeAsync(1_000); });
    expect(screen.getByRole('alert')).toHaveTextContent('Part of Spot64 stopped');
    expect(screen.queryByRole('navigation', { name: 'Main navigation' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled();
    await act(async () => { await vi.advanceTimersByTimeAsync(5_000); });
    expect(refreshDesktopConnection).toHaveBeenCalledOnce();
  });

  it('disables restart while pending and keeps the new failure details', async () => {
    const pendingRestart = Promise.withResolvers<void>();
    vi.mocked(restartDesktopServer).mockReturnValueOnce(pendingRestart.promise);
    await renderFailure(stopped);
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(screen.getByRole('button', { name: 'Trying again…' })).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Show log file' })).toBeDisabled();
    expect(screen.getByRole('status')).toHaveTextContent('up to 30 seconds');
    await act(async () => { pendingRestart.reject({ kind: 'database', message: 'Restart failed', logPath: '/tmp/spot64/new-server.log' }); });
    expect(screen.getByRole('alert')).toHaveTextContent('could not open or upgrade');
    expect(screen.getByText(/new-server.log/)).not.toBeVisible();
    expect(screen.getByRole('button', { name: 'Try again' })).toBeEnabled();
    expect(screen.getByRole('heading', { name: "Spot64 couldn't start" })).toHaveFocus();
  });

  it('shows neutral advice and keeps the unknown rejection in technical details', async () => {
    await renderFailure({ kind: 'unknown', message: 'Unrecognised error', logPath: '' });
    expect(screen.getByRole('alert')).toHaveTextContent('Try again; if it keeps happening, report the problem.');
    expect(screen.getByText(/Unrecognised error/)).not.toBeVisible();
  });

  it('stops polling when the desktop host is unmounted', async () => {
    const view = render(<DesktopHost />);
    await act(async () => {});
    view.unmount();
    await act(async () => { await vi.advanceTimersByTimeAsync(3_000); });
    expect(refreshDesktopConnection).not.toHaveBeenCalled();
  });
});
