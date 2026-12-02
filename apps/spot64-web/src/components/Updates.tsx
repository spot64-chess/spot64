import { errorNotice } from './ErrorNotice';
import { errorWords } from '../errorWords';
import { createContext, useContext, useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import { browserUpdateStatus, checkUpdates, downloadUpdate, isDesktop, openReleaseUrl, restartToUpdate, setCheckAutomatically, setPreviewUpdates, subscribeUpdateStatus, type UpdateStatus } from '../platform';
import { Button, LoadingLine, Panel, StatusLine } from './Primitives';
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
  const { status, busy, error, act, openRelease } = updater;
  if (!isDesktop()) return <Panel title="Updates" id="app-updates" tabIndex={-1}>
    <p>Spot64 in your browser is updated by your Spot64 server.</p>
    <p><a href={browserUpdateStatus.releaseNotesUrl} target="_blank" rel="noreferrer">Release notes</a> · <a href={browserUpdateStatus.downloadUrl} target="_blank" rel="noreferrer">Download Spot64</a></p>
  </Panel>;
  const unavailable = status?.state === 'unavailable';
  const pending = !status || ['checking', 'downloading', 'installing'].includes(status.state);
  function openLink(event: MouseEvent<HTMLAnchorElement>) {
    if (!isDesktop() || (event.button !== 0 && event.button !== 1)) return;
    event.preventDefault();
    const url = event.currentTarget.getAttribute('href');
    if (url) void openRelease(url);
  }
  return <Panel title="Updates" id="app-updates" tabIndex={-1}>
    {status ? <>
      <div className="updates-facts">
      <p>Installed version: {status.installedVersion}</p>
      <p>Last checked: {status.lastChecked === null ? 'Never' : <time dateTime={new Date(status.lastChecked).toISOString()}>{new Date(status.lastChecked).toLocaleString()}</time>}</p>
      </div>
      <p className="updates-state" data-state={status.state} role="status">{statusText(status)}</p>
      {status.reason && status.state !== 'upToDate' ? <p>{status.reason}</p> : null}
      {status.state === 'downloading' ? <progress aria-label="Update download" max={100} value={status.percent ?? undefined} /> : null}
    </> : <LoadingLine>Loading update settings…</LoadingLine>}
    <div className="updates-actions">
      <Button disabled={busy || pending || unavailable} onClick={() => { void act(checkUpdates, 'check for updates'); }}>Check for updates</Button>
      <UpdateActions updater={updater} />
    </div>
    <label className="updates-automatic"><input type="checkbox" checked={status?.checkAutomatically ?? false} disabled={!status || busy || unavailable} aria-describedby="automatic-updates-description" onChange={(event) => { const enabled = event.target.checked; void act(() => setCheckAutomatically(enabled), 'save your update setting'); }} />Automatically check for updates</label>
    <p className="muted" id="automatic-updates-description">Checks at launch and daily, and downloads updates in the background. Spot64 only restarts when you choose Restart to update.</p>
    <label className="updates-automatic"><input type="checkbox" checked={status?.preview ?? false} disabled={busy || pending || unavailable} aria-describedby="preview-updates-description" onChange={(event) => { const enabled = event.target.checked; void act(() => setPreviewUpdates(enabled), 'save your update setting'); }} />Get Preview builds</label>
    <p className="muted" id="preview-updates-description">The newest features, usually every day or two. They may have rough edges, and your data is backed up before every update.</p>
    {status ? <p><a href={status.releaseNotesUrl} target="_blank" rel="noreferrer" onClick={openLink} onAuxClick={openLink}>Release notes</a>{unavailable ? <> · <a href={status.downloadUrl} target="_blank" rel="noreferrer" onClick={openLink} onAuxClick={openLink}>Download Spot64</a></> : null}</p> : null}
    {error ? <StatusLine kind="error">{errorNotice(error.failure, error.action)}</StatusLine> : null}
  </Panel>;
}
function StandaloneUpdatesPanel() {
  return <UpdatesPanelContent updater={useUpdater()} />;
}
export function UpdatesPanel() {
  const updater = useContext(UpdatesContext);
  return updater ? <UpdatesPanelContent updater={updater} /> : <StandaloneUpdatesPanel />;
}
export function UpdatesFoot({ onOpenSettings }: { onOpenSettings: () => void }) {
  const updater = useContext(UpdatesContext);
  if (!updater?.status || !['downloading', 'ready', 'available'].includes(updater.status.state)) return null;
  const { status } = updater;
  const message = updater.error ? `${statusText(status)} ${errorWords(updater.error.failure, updater.error.action)}` : statusText(status);
  return <div className="updates-foot" aria-label="App update">
    <p className="visually-hidden" role="status">{message}</p>
    <button className="updates-indicator" aria-label={`Updates: ${message} Open Settings`} title={message} onClick={onOpenSettings}>
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M5 17v4h14v-4" /></svg>
    </button>
    <div className="updates-foot-details">
      <p>{status.state === 'ready' ? `Version ${status.availableVersion} is ready` : statusText(status)}</p>
      <UpdateActions updater={updater} />
      {updater.error ? <p role="alert">{errorNotice(updater.error.failure, updater.error.action)}</p> : null}
    </div>
  </div>;
}
