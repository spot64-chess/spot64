import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as platform from '../platform';
import type { UpdateStatus } from '../platform';
import { UpdateAbout, UpdatesPanel, UpdatesProvider, useUpdateAvailable } from './Updates';

vi.mock('../platform', async (original) => ({
  ...await original<typeof platform>(),
  isDesktop: vi.fn(() => true), updateStatus: vi.fn(), subscribeUpdateStatus: vi.fn(),
  checkUpdates: vi.fn(), downloadUpdate: vi.fn(), cancelUpdateDownload: vi.fn(), retryUpdate: vi.fn(), restartToUpdate: vi.fn(), setCheckAutomatically: vi.fn(), setPreviewUpdates: vi.fn(), openReleaseUrl: vi.fn(),
}));
const base: UpdateStatus = {
  revision: 0, state: 'idle', installedVersion: '0.6.1', availableVersion: '0.6.2', percent: null,
  lastChecked: null, checkAutomatically: true, preview: false, reason: null,
  downloadUrl: 'https://github.com/spot64-chess/spot64/releases/latest',
  releaseNotesUrl: 'https://github.com/spot64-chess/spot64/releases/tag/v0.6.2',
};
let initialStatus: UpdateStatus;
let pushStatus: (status: UpdateStatus) => void;
let subscriptionSignal: AbortSignal;
const unlisten = vi.fn();
beforeEach(() => {
  vi.mocked(platform.isDesktop).mockReturnValue(true);
  initialStatus = base;
  unlisten.mockReset();
  vi.mocked(platform.subscribeUpdateStatus).mockImplementation(async (onStatus, signal) => {
    pushStatus = onStatus;
    subscriptionSignal = signal;
    signal.addEventListener('abort', unlisten, { once: true });
    onStatus(platform.isDesktop() ? initialStatus : platform.browserUpdateStatus);
    return unlisten;
  });
  vi.mocked(platform.checkUpdates).mockResolvedValue(base);
  vi.mocked(platform.downloadUpdate).mockResolvedValue(base);
  vi.mocked(platform.cancelUpdateDownload).mockResolvedValue(base);
  vi.mocked(platform.retryUpdate).mockResolvedValue(base);
  vi.mocked(platform.restartToUpdate).mockResolvedValue(base);
  vi.mocked(platform.setCheckAutomatically).mockImplementation(async (enabled) => ({ ...initialStatus, checkAutomatically: enabled, revision: 1 }));
  vi.mocked(platform.setPreviewUpdates).mockImplementation(async (enabled) => ({ ...initialStatus, preview: enabled, revision: 1 }));
});
afterEach(() => { cleanup(); vi.clearAllMocks(); vi.useRealTimers(); });
function renderUpdates() {
  return render(<UpdatesProvider><UpdatesPanel /><UpdateAbout /></UpdatesProvider>);
}

describe('Updates', () => {
  it.each([
    ['idle', 'Ready to check for updates.'],
    ['upToDate', 'Spot64 is up to date.'], ['available', 'Version 0.6.2 is ready to download.'],
    ['downloading', 'Downloading the update · 42%'],
    ['ready', 'Version 0.6.2 is ready to install.'],
    ['installing', 'Updating Spot64…'], ['failed', 'Could not update Spot64.'],
    ['unavailable', 'Download a new copy to update.'],
  ] as const)('renders %s state', async (state, text) => {
    initialStatus = { ...base, state, percent: 42 };
    renderUpdates();
    const row = within(screen.getByRole('group', { name: 'Updates' }));
    expect(await row.findByText(text, { exact: false })).toBeVisible();
    expect(row.queryAllByRole('button').length).toBeLessThanOrEqual(1);
    expect(within(screen.getByRole('group', { name: 'Version' })).getByRole('status')).toHaveTextContent(base.installedVersion);
    expect(screen.getByRole('link', { name: 'Read release notes' })).toHaveAttribute('href', base.releaseNotesUrl);
  });
  it('marks an update that waits for the player, until the app is up to date', async () => {
    const Mark = () => <p>{useUpdateAvailable() ? 'Update waits' : 'Nothing waits'}</p>;
    initialStatus = { ...base, state: 'ready' };
    render(<UpdatesProvider><Mark /></UpdatesProvider>);
    expect(await screen.findByText('Update waits')).toBeVisible();
    act(() => pushStatus({ ...base, state: 'upToDate', revision: 9 }));
    expect(screen.getByText('Nothing waits')).toBeVisible();
  });

  it('uses the persisted automatic check preference and sends changes to the shell', async () => {
    initialStatus = { ...base, checkAutomatically: false };
    renderUpdates();
    const toggle = await screen.findByRole('checkbox', { name: 'Automatically check for updates' });
    expect(toggle).toHaveAccessibleDescription('Looks for updates. You choose when to download.');
    await waitFor(() => expect(toggle).toBeEnabled());
    expect(toggle).not.toBeChecked();
    fireEvent.click(toggle);
    await waitFor(() => expect(platform.setCheckAutomatically).toHaveBeenCalledWith(true));
    await waitFor(() => expect(toggle).toBeChecked());
  });
  it.each([true, false])('uses the persisted Preview setting and sends the opposite choice to the shell (%s)', async (preview) => {
    initialStatus = { ...base, preview };
    renderUpdates();
    const toggle = await screen.findByRole('checkbox', { name: 'Get Preview builds' });
    expect(toggle).toHaveAccessibleDescription('Try changes early. Spot64 backs up your data before each update.');
    expect((toggle as HTMLInputElement).checked).toBe(preview);
    fireEvent.click(toggle);
    await waitFor(() => expect(platform.setPreviewUpdates).toHaveBeenCalledWith(!preview));
    await waitFor(() => expect((toggle as HTMLInputElement).checked).toBe(!preview));
  });
  it('shows why a newer Preview build stays installed when switching to Stable', async () => {
    initialStatus = {
      ...base, state: 'upToDate', installedVersion: '0.6.1-preview.20261203.1',
      reason: "You'll stay on 0.6.1-preview.20261203.1 until a Stable release passes it.",
    };
    renderUpdates();
    expect(await within(screen.getByRole('group', { name: 'Updates' })).findByRole('status')).toHaveTextContent(initialStatus.reason!);
    expect(screen.queryByText('Spot64 is up to date.')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Restart to update' })).not.toBeInTheDocument();
  });
  it.each([
    ['available', 'Update', 'downloadUpdate'], ['ready', 'Restart to update', 'restartToUpdate'],
    ['failed', 'Try again', 'retryUpdate'],
  ] as const)('invokes the explicit %s action', async (state, name, command) => {
    initialStatus = { ...base, state, checkAutomatically: false };
    renderUpdates();
    fireEvent.click((await screen.findAllByRole('button', { name }))[0]);
    await waitFor(() => expect(platform[command]).toHaveBeenCalledOnce());
  });
  it('shows that it is waiting before the first status and while a check runs', async () => {
    let first = () => {};
    vi.mocked(platform.subscribeUpdateStatus).mockImplementation(async onStatus => {
      pushStatus = onStatus;
      first = () => onStatus({ ...base, state: 'upToDate' });
      return unlisten;
    });
    renderUpdates();
    const row = within(screen.getByRole('group', { name: 'Updates' }));
    expect(row.getByRole('status')).toHaveTextContent('Loading your update settings…');
    expect(row.getByRole('status')).toHaveClass('ui-loading');
    act(() => first());
    expect(row.getByRole('status')).toHaveTextContent('Spot64 is up to date.');
    act(() => pushStatus({ ...base, revision: 1, state: 'checking' }));
    expect(row.getByRole('status')).toHaveTextContent('Checking for updates…');
    expect(row.getByRole('status')).toHaveClass('ui-loading');
    expect(row.getByRole('button', { name: 'Check for updates' })).toBeDisabled();
    act(() => pushStatus({ ...base, revision: 2, state: 'failed', reason: 'No connection' }));
    expect(row.getByRole('alert')).toHaveTextContent('No connection');
    expect(row.queryByRole('status')).not.toBeInTheDocument();
  });
  it('checks manually', async () => {
    initialStatus = { ...base, lastChecked: 1800000000000, checkAutomatically: false };
    renderUpdates();
    const check = screen.getByRole('button', { name: 'Check for updates' });
    await waitFor(() => expect(check).toBeEnabled());
    fireEvent.click(check);
    await waitFor(() => expect(platform.checkUpdates).toHaveBeenCalledOnce());
  });
  it.each(['Linux .deb installations cannot update in-app.', 'The install location is read-only.', 'Move Spot64 out of the translocated location.'])('shows unavailable reason: %s', async (reason) => {
    initialStatus = { ...base, state: 'unavailable', reason };
    renderUpdates();
    expect(await screen.findByText(reason)).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Download Spot64' })).toHaveAttribute('href', base.downloadUrl);
    expect(screen.queryByRole('button', { name: 'Check for updates' })).not.toBeInTheDocument();
    expect(screen.getByRole('checkbox', { name: 'Automatically check for updates' })).toBeDisabled();
    expect(screen.getByRole('checkbox', { name: 'Get Preview builds' })).toBeDisabled();
  });
  it.each([
    ['Read release notes', base.releaseNotesUrl], ['Download Spot64', base.downloadUrl],
  ])('routes the desktop %s anchor through the shell only on activation', async (name, url) => {
    initialStatus = { ...base, state: 'unavailable' };
    renderUpdates();
    const link = await screen.findByRole('link', { name });
    expect(link).toHaveAttribute('href', url);
    expect(platform.openReleaseUrl).not.toHaveBeenCalled();
    expect(fireEvent.click(link)).toBe(false);
    await waitFor(() => expect(platform.openReleaseUrl).toHaveBeenCalledExactlyOnceWith(url));
  });
  it.each([
    ['keyboard', 'click', 0, 0, false],
    ['modified click', 'click', 0, 1, true],
    ['middle click', 'auxclick', 1, 1, false],
  ] as const)('routes desktop %s activation without WebView navigation', async (_name, type, button, detail, ctrlKey) => {
    renderUpdates();
    const link = await screen.findByRole('link', { name: 'Read release notes' });
    const event = new MouseEvent(type, { bubbles: true, cancelable: true, button, detail, ctrlKey });
    expect(fireEvent(link, event)).toBe(false);
    await waitFor(() => expect(platform.openReleaseUrl).toHaveBeenCalledExactlyOnceWith(base.releaseNotesUrl));
  });
  it('opens release notes while an update action is busy', async () => {
    const { promise, resolve } = Promise.withResolvers<UpdateStatus>();
    vi.mocked(platform.checkUpdates).mockReturnValueOnce(promise);
    renderUpdates();
    const link = await screen.findByRole('link', { name: 'Read release notes' });
    const check = screen.getByRole('button', { name: 'Check for updates' });
    fireEvent.click(check);
    expect(check).toBeDisabled();
    expect(fireEvent.click(link)).toBe(false);
    await waitFor(() => expect(platform.openReleaseUrl).toHaveBeenCalledExactlyOnceWith(base.releaseNotesUrl));
    await act(async () => { resolve(base); });
  });
  it('shows a release opener failure without losing the link', async () => {
    vi.mocked(platform.openReleaseUrl).mockRejectedValueOnce(new Error('Cannot open release link'));
    renderUpdates();
    const link = await screen.findByRole('link', { name: 'Read release notes' });
    fireEvent.click(link);
    expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't open the release information.");
    expect(link).toHaveAttribute('href', base.releaseNotesUrl);
  });
  it.each(['Read release notes', 'Download Spot64'])('keeps normal browser %s navigation without invoking the shell', (name) => {
    vi.mocked(platform.isDesktop).mockReturnValue(false);
    renderUpdates();
    const link = screen.getByRole('link', { name });
    expect(link).toHaveAttribute('href', platform.browserUpdateStatus.downloadUrl);
    expect(link).toHaveAttribute('target', '_blank');
    let preventedByApp: boolean | undefined;
    // Observe the app handler, then cancel the test's default action: never open a browser.
    document.addEventListener('click', (event) => {
      preventedByApp = event.defaultPrevented;
      event.preventDefault();
    }, { once: true });
    fireEvent.click(link);
    expect(preventedByApp).toBe(false);
    expect(platform.openReleaseUrl).not.toHaveBeenCalled();
  });
  it('shows release links in browsers, with no native controls', () => {
    vi.mocked(platform.isDesktop).mockReturnValue(false);
    renderUpdates();
    expect(screen.getByRole('link', { name: 'Read release notes' })).toHaveAttribute('href', platform.browserUpdateStatus.releaseNotesUrl);
    expect(screen.getByRole('link', { name: 'Download Spot64' })).toHaveAttribute('href', platform.browserUpdateStatus.downloadUrl);
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
    expect(screen.queryByRole('checkbox')).not.toBeInTheDocument();
    expect(screen.queryByRole('switch')).not.toBeInTheDocument();
    expect(screen.queryByText(/Installed version:|Last checked:|In-app updates are unavailable/)).not.toBeInTheDocument();
    expect(platform.updateStatus).not.toHaveBeenCalled();
  });
  it('surfaces command failures without claiming an update succeeded', async () => {
    vi.mocked(platform.checkUpdates).mockRejectedValueOnce(new Error('Network unavailable'));
    renderUpdates();
    const check = screen.getByRole('button', { name: 'Check for updates' });
    await waitFor(() => expect(check).toBeEnabled());
    fireEvent.click(check);
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent("Couldn't check for updates.");
    expect(within(screen.getByRole('group', { name: 'Updates' })).getAllByRole('button')).toEqual([screen.getByRole('button', { name: 'Try again' })]);
  });
  it('names a failed setting save as a setting, not as an update', async () => {
    vi.mocked(platform.setPreviewUpdates).mockRejectedValueOnce(new Error('Cannot save the update preference'));
    renderUpdates();
    fireEvent.click(await screen.findByRole('checkbox', { name: 'Get Preview builds' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent("Couldn't save your update setting.");
    expect(alert).not.toHaveTextContent("Couldn't update Spot64");
  });
  it('aborts its subscription on unmount without a progress timer or status refetch', async () => {
    vi.useFakeTimers();
    const view = renderUpdates();
    expect(platform.subscribeUpdateStatus).toHaveBeenCalledOnce();
    expect(subscriptionSignal.aborted).toBe(false);
    expect(platform.updateStatus).not.toHaveBeenCalled();
    expect(vi.getTimerCount()).toBe(0);
    view.unmount();
    expect(subscriptionSignal.aborted).toBe(true);
    expect(unlisten).toHaveBeenCalledOnce();
    await act(async () => { pushStatus({ ...base, revision: 1, state: 'ready' }); });
    expect(vi.getTimerCount()).toBe(0);
  });
  it('offers a checked update without downloading and can cancel an in-flight download', async () => {
    const pending = Promise.withResolvers<UpdateStatus>();
    vi.mocked(platform.downloadUpdate).mockReturnValueOnce(pending.promise);
    vi.mocked(platform.cancelUpdateDownload).mockResolvedValueOnce({ ...base, revision: 3, state: 'available' });
    renderUpdates();
    await act(async () => { pushStatus({ ...base, revision: 1, state: 'available' }); });
    expect(platform.downloadUpdate).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /^Update$/ }));
    await act(async () => { pushStatus({ ...base, revision: 2, state: 'downloading', percent: 42 }); });
    expect(screen.getByRole('progressbar', { name: 'Update download' })).toHaveAttribute('value', '42');
    expect(screen.queryByRole('button', { name: 'Restart to update' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));
    await waitFor(() => expect(platform.cancelUpdateDownload).toHaveBeenCalledOnce());
    await act(async () => { pending.resolve({ ...base, revision: 3, state: 'available' }); });
    expect(screen.getByRole('button', { name: /^Update$/ })).toBeEnabled();
    expect(platform.restartToUpdate).not.toHaveBeenCalled();
    expect(platform.subscribeUpdateStatus).toHaveBeenCalledOnce();
    expect(platform.updateStatus).not.toHaveBeenCalled();
  });
  it('subscribes once when a panel is rendered without a provider', () => {
    render(<UpdatesPanel />);
    expect(platform.subscribeUpdateStatus).toHaveBeenCalledOnce();
  });
  it('keeps newer events when a pending action returns an older snapshot', async () => {
    const pending = Promise.withResolvers<UpdateStatus>();
    vi.mocked(platform.checkUpdates).mockReturnValueOnce(pending.promise);
    renderUpdates();
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }));
    await act(async () => { pushStatus({ ...base, revision: 3, state: 'downloading', percent: 75 }); });
    await act(async () => { pending.resolve({ ...base, revision: 2, state: 'available' }); });
    expect(screen.getByRole('progressbar', { name: 'Update download' })).toHaveAttribute('value', '75');
    await act(async () => { pushStatus({ ...base, revision: 2, state: 'available' }); });
    expect(screen.getByRole('progressbar', { name: 'Update download' })).toHaveAttribute('value', '75');
    expect(platform.updateStatus).not.toHaveBeenCalled();
  });
  it('accepts action snapshots and rejects older or duplicate events through the same reducer', async () => {
    vi.mocked(platform.checkUpdates).mockResolvedValueOnce({ ...base, revision: 3, state: 'upToDate' });
    renderUpdates();
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }));
    await screen.findByText('Spot64 is up to date.');
    await act(async () => {
      pushStatus({ ...base, revision: 2, state: 'checking' });
      pushStatus({ ...base, revision: 3, state: 'failed', reason: 'Stale failure' });
    });
    expect(screen.getByText('Spot64 is up to date.')).toBeInTheDocument();
    expect(screen.queryByText('Stale failure')).not.toBeInTheDocument();
    await act(async () => { pushStatus({ ...base, revision: 4, state: 'failed', reason: 'Download failed' }); });
    expect(screen.getByRole('alert')).toHaveTextContent('Download failed');
    expect(screen.getByRole('button', { name: 'Try again' })).toBeInTheDocument();
    expect(platform.updateStatus).not.toHaveBeenCalled();
  });
  it('surfaces subscription startup failure rather than silently polling', async () => {
    vi.mocked(platform.subscribeUpdateStatus).mockRejectedValueOnce(new Error('Listener unavailable'));
    renderUpdates();
    expect(await screen.findByRole('alert')).toHaveTextContent("Couldn't read the update status.");
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(await screen.findByRole('button', { name: 'Check for updates' })).toBeEnabled();
    expect(platform.subscribeUpdateStatus).toHaveBeenCalledTimes(2);
    expect(platform.updateStatus).not.toHaveBeenCalled();
  });
});
