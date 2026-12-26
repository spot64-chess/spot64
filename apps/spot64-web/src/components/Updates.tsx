import { ErrorNotice } from './ErrorNotice';
import { createContext, useContext, useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import { browserUpdateStatus, cancelUpdateDownload, checkUpdates, downloadUpdate, isDesktop, openReleaseUrl, restartToUpdate, retryUpdate, setCheckAutomatically, setPreviewUpdates, subscribeUpdateStatus, type UpdateStatus } from '../platform';
import { Button, LoadingLine, SettingRow, StatusLine } from './Primitives';

interface Updater {
  status: UpdateStatus | null;
  busy: boolean;
  error: { failure: unknown; action: string; retry: () => void } | null;
  act: (action: () => Promise<UpdateStatus>, description: string) => Promise<void>;
  command: (action: () => Promise<UpdateStatus>, description: string) => Promise<void>;
  openRelease: (url: string) => Promise<void>;
}

function useUpdater(): Updater {
  const [status, setStatus] = useState<UpdateStatus | null>(() => isDesktop() ? null : browserUpdateStatus);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ failure: unknown; action: string; retry: () => void } | null>(null);
  const [subscription, reconnect] = useState(0);
  const mounted = useRef(false);
  const acting = useRef(false);
  function receive(next: UpdateStatus) {
    if (mounted.current) setStatus((current) => current === null || next.revision > current.revision ? next : current);
  }
  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    void subscribeUpdateStatus(receive, controller.signal).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError({ failure, action: 'read the update status', retry: () => { setError(null); reconnect(value => value + 1); } });
    });
    return () => { mounted.current = false; controller.abort(); };
  }, [subscription]);
  async function run(operation: () => Promise<void>, action: string, retry: () => void) {
    setError(null);
    try {
      await operation();
    } catch (failure) {
      if (mounted.current) setError({ failure, action, retry });
    }
  }
  async function act(action: () => Promise<UpdateStatus>, description: string) {
    if (acting.current) return;
    acting.current = true;
    setBusy(true);
    await run(async () => receive(await action()), description, () => { void act(action, description); });
    acting.current = false;
    if (mounted.current) setBusy(false);
  }
  function command(action: () => Promise<UpdateStatus>, description: string): Promise<void> {
    return run(async () => receive(await action()), description, () => { void command(action, description); });
  }
  function openRelease(url: string) {
    return run(() => openReleaseUrl(url), 'open the release information', () => { void openRelease(url); });
  }
  return { status, busy, error, act, command, openRelease };
}
const UpdatesContext = createContext<Updater | null>(null);
export function UpdatesProvider({ children }: { children: ReactNode }) {
  const updater = useUpdater();
  return <UpdatesContext.Provider value={updater}>{children}</UpdatesContext.Provider>;
}
/** An update is on its way or waits for a restart: Settings carries a dot until it is dealt with. */
export function useUpdateAvailable() {
  const state = useContext(UpdatesContext)?.status?.state;
  return state === 'available' || state === 'downloading' || state === 'ready';
}

function statusText(status: UpdateStatus): string {
  switch (status.state) {
    case 'idle': return 'Ready to check for updates.';
    case 'checking': return 'Checking for updates…';
    case 'upToDate': return status.reason ?? 'Spot64 is up to date.';
    case 'available': return `Version ${status.availableVersion} is ready to download.`;
    case 'downloading': return status.percent === null ? 'Downloading the update…' : `Downloading the update · ${Math.round(status.percent)}%`;
    case 'ready': return `Version ${status.availableVersion} is ready to install.`;
    case 'installing': return 'Updating Spot64…';
    case 'failed': return status.reason ?? 'Could not update Spot64.';
    case 'unavailable': return status.reason ?? 'Download a new copy to update.';
  }
}

function UpdateAction({ updater }: { updater: Updater }) {
  const { status, busy, error, act, command } = updater;
  if (error) return <Button disabled={busy && status?.state !== 'downloading'} onClick={error.retry}>Try again</Button>;
  switch (status?.state) {
    case 'available': return <Button disabled={busy} onClick={() => { void act(downloadUpdate, 'download the update'); }}>Update</Button>;
    case 'ready': return <Button disabled={busy} onClick={() => { void act(restartToUpdate, 'install the update'); }}>Restart to update</Button>;
    case 'failed': return <Button disabled={busy} onClick={() => { void act(retryUpdate, 'update Spot64'); }}>Try again</Button>;
    case 'downloading': return <>
      <progress aria-label="Update download" max={100} value={status.percent ?? undefined} />
      <Button onClick={() => { void command(cancelUpdateDownload, 'cancel the update download'); }}>Cancel</Button>
    </>;
    case 'unavailable': return <ReleaseLink updater={updater} download />;
    default: return <Button disabled={busy || !status || status.state === 'checking' || status.state === 'installing'} onClick={() => { void act(checkUpdates, 'check for updates'); }}>Check for updates</Button>;
  }
}

function UpdateProgress({ status, error }: Pick<Updater, 'status' | 'error'>) {
  if (error) return <StatusLine kind="error"><ErrorNotice error={error.failure} action={error.action} compact /></StatusLine>;
  if (!status) return <LoadingLine>Loading your update settings…</LoadingLine>;
  // The desktop update test reads data-state.
  if (status.state === 'checking') return <LoadingLine data-state={status.state}>{statusText(status)}</LoadingLine>;
  return <StatusLine kind={status.state === 'failed' ? 'error' : 'status'} data-state={status.state}>{statusText(status)}</StatusLine>;
}

function UpdatesPanelContent({ updater }: { updater: Updater }) {
  const { status, busy, error, act, command } = updater;
  if (!isDesktop()) return <SettingRow id="app-updates" title="Updates" note="Update the copy of Spot64 you use in your browser." />;
  const unavailable = status?.state === 'unavailable';
  const pending = !status || ['checking', 'downloading', 'installing'].includes(status.state);
  return <>
    <SettingRow id="app-updates" title="Updates" className="settings-download" note={<UpdateProgress status={status} error={error} />}
      control={<div className="settings-download-action"><UpdateAction updater={updater} /></div>} />
    <SettingRow title="Automatically check for updates" note={<span id="automatic-updates-description">Looks for updates. You choose when to download.</span>} control={
      <input type="checkbox" aria-label="Automatically check for updates" aria-describedby="automatic-updates-description" checked={status?.checkAutomatically ?? false} disabled={!status || unavailable} onChange={event => {
        const enabled = event.target.checked;
        void command(() => setCheckAutomatically(enabled), 'save your update setting');
      }} />
    } />
    <SettingRow title="Get Preview builds" note={<span id="preview-updates-description">Try changes early. Spot64 backs up your data before each update.</span>} control={
      <input type="checkbox" aria-label="Get Preview builds" aria-describedby="preview-updates-description" checked={status?.preview ?? false} disabled={busy || pending || unavailable} onChange={event => {
        const enabled = event.target.checked;
        void act(() => setPreviewUpdates(enabled), 'save your update setting');
      }} />
    } />
  </>;
}

function ReleaseLink({ updater, download = false }: { updater: Updater | null; download?: boolean }) {
  const status = updater?.status ?? browserUpdateStatus;
  const url = download ? status.downloadUrl : status.releaseNotesUrl;
  function openLink(event: MouseEvent<HTMLAnchorElement>) {
    if (!isDesktop() || !updater || (event.button !== 0 && event.button !== 1)) return;
    event.preventDefault();
    void updater.openRelease(url);
  }
  return <a href={url} target="_blank" rel="noreferrer" onClick={openLink} onAuxClick={openLink}>{download ? 'Download Spot64' : 'Read release notes'}</a>;
}

export function UpdateAbout() {
  const updater = useContext(UpdatesContext);
  const installed = updater?.status?.installedVersion;
  return <>
    <SettingRow id="settings-version" title="Version" note={<span role="status">{isDesktop() ? installed ?? '—' : browserUpdateStatus.installedVersion}</span>} control={<ReleaseLink updater={updater} />} />
    {!isDesktop() ? <SettingRow title="Desktop app" control={<ReleaseLink updater={null} download />} /> : null}
  </>;
}

function StandaloneUpdatesPanel() {
  return <UpdatesPanelContent updater={useUpdater()} />;
}
export function UpdatesPanel() {
  const updater = useContext(UpdatesContext);
  return updater ? <UpdatesPanelContent updater={updater} /> : <StandaloneUpdatesPanel />;
}
