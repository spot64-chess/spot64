import { errorNotice } from './ErrorNotice';
import { createContext, useContext, useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import { browserUpdateStatus, checkUpdates, downloadUpdate, isDesktop, openReleaseUrl, restartToUpdate, setCheckAutomatically, setPreviewUpdates, subscribeUpdateStatus, type UpdateStatus } from '../platform';
import { Button, SettingRow, StatusLine } from './Primitives';
import './Updates.css';

function useUpdater() {
  const [status, setStatus] = useState<UpdateStatus | null>(() => isDesktop() ? null : browserUpdateStatus);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ failure: unknown; action: string } | null>(null);
  const mounted = useRef(false);
  const acting = useRef(false);
  function receive(next: UpdateStatus) {
    if (mounted.current) setStatus((current) => current === null || next.revision > current.revision ? next : current);
  }
  useEffect(() => {
    mounted.current = true;
    const controller = new AbortController();
    void subscribeUpdateStatus(receive, controller.signal).catch((failure: unknown) => {
      if (!controller.signal.aborted) setError({ failure, action: 'read the update status' });
    });
    return () => { mounted.current = false; controller.abort(); };
  }, []);
  async function act(action: () => Promise<UpdateStatus>, description: string) {
    if (acting.current) return;
    acting.current = true;
    setBusy(true);
    setError(null);
    try {
      receive(await action());
    } catch (failure) {
      if (mounted.current) setError({ failure, action: description });
    } finally {
      acting.current = false;
      if (mounted.current) setBusy(false);
    }
  }
  async function openRelease(url: string) {
    setError(null);
    try {
      await openReleaseUrl(url);
    } catch (failure) {
      if (mounted.current) setError({ failure, action: 'open the release information' });
    }
  }
  return { status, busy, error, act, openRelease };
}

interface Updater {
  status: UpdateStatus | null;
  busy: boolean;
  error: { failure: unknown; action: string } | null;
  act: (action: () => Promise<UpdateStatus>, description: string) => Promise<void>;
  openRelease: (url: string) => Promise<void>;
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
    case 'available': return `Version ${status.availableVersion} is available.`;
    case 'downloading': return `Downloading ${status.availableVersion}${status.percent === null ? '…' : ` · ${Math.round(status.percent)}%`}`;
    case 'ready': return `Version ${status.availableVersion} is ready. Restart when you are ready to update.`;
    case 'installing': return 'Installing update and restarting…';
    case 'failed': return 'Update failed.';
    case 'unavailable': return 'In-app updates are unavailable.';
  }
}

function UpdateActions({ updater }: { updater: Updater }) {
  const { status, busy, act } = updater;
  if (!status) return null;
  if (status.state === 'available') return <Button disabled={busy} onClick={() => { void act(downloadUpdate, 'update Spot64'); }}>Download</Button>;
  if (status.state === 'ready') return <Button disabled={busy} onClick={() => { void act(restartToUpdate, 'update Spot64'); }}>Restart to update</Button>;
  if (status.state === 'failed') return <Button disabled={busy} onClick={() => { void act(checkUpdates, 'check for updates'); }}>Retry</Button>;
  return null;
}

function UpdatesPanelContent({ updater }: { updater: Updater }) {
  const { status, busy, error, act } = updater;
  if (!isDesktop()) return <SettingRow id="app-updates" title="Updates" note="Update the copy of Spot64 you use in your browser." />;
  const unavailable = status?.state === 'unavailable';
  const pending = !status || ['checking', 'downloading', 'installing'].includes(status.state);
  const hasAction = status && ['available', 'ready', 'failed'].includes(status.state);
  const failed = error !== null || status?.state === 'failed';
  const note = error ? errorNotice(error.failure, error.action)
    : !status ? 'Checking your update settings…'
    : status.state === 'failed' ? status.reason ? errorNotice(new Error(status.reason), 'update Spot64') : 'Could not update. Try again.'
    : unavailable ? status.reason ?? 'Download a new copy to update.'
    : statusText(status);

  return <>
    <SettingRow id="app-updates" title="Updates" className="settings-download" note={
      <StatusLine kind={failed ? 'error' : 'status'} data-state={status?.state}>{note}</StatusLine>
    } control={<div className="settings-download-action">
      {status?.state === 'downloading' ? <progress aria-label="Update download" max={100} value={status.percent ?? undefined} />
        : unavailable ? <ReleaseLink updater={updater} download />
        : hasAction ? <UpdateActions updater={updater} />
        : <Button disabled={busy || pending} onClick={() => { void act(checkUpdates, 'check for updates'); }}>Check for updates</Button>}
    </div>} />
    <SettingRow title="Automatically check for updates" note={<span id="automatic-updates-description">When this is on, Spot64 downloads updates by itself. You choose when to restart.</span>} control={
      <input type="checkbox" aria-label="Automatically check for updates" aria-describedby="automatic-updates-description" checked={status?.checkAutomatically ?? false} disabled={!status || busy || unavailable} onChange={event => {
        const enabled = event.target.checked;
        void act(() => setCheckAutomatically(enabled), 'save your update setting');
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
    <SettingRow title="Version" control={<span role="status">{isDesktop() ? installed ?? '—' : browserUpdateStatus.installedVersion}</span>} />
    <SettingRow title="Release notes" control={<ReleaseLink updater={updater} />} />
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
