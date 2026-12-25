import { useCallback, useEffect, useRef, useState } from 'react';
import { requestFailure } from '../api/client';
import { readProgress } from '../api/progress';
import type { EndgameTableState } from '../api/types';
import { apiBase, apiFetch, isDesktop } from '../platform';
import { errorNotice } from './ErrorNotice';
import { Button, Dialog, LoadingLine, Panel, ProgressBar, StatusLine } from './Primitives';

const active = (state: EndgameTableState | null) => state?.status === 'running' || state?.status === 'cancelling';
const megabytes = (bytes: number) => `${(bytes / 1_000_000).toFixed(1)} MB`;
const base = () => `${apiBase()}/app/endgame-tables`;
const browserInfo = <p>To add five-piece tables, place the files in your Spot64 data folder’s tablebases folder. Spot64 checks them before use.</p>;
const actions = {
  download: { method: 'POST', path: '', label: 'start the table download' },
  cancel: { method: 'DELETE', path: '', label: 'cancel the table download' },
  remove: { method: 'DELETE', path: '/files', label: 'remove the five-piece tables' },
} as const;

function DesktopEndgameTables() {
  const [state, setState] = useState<EndgameTableState | null>(null);
  const latest = useRef<EndgameTableState | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [connectionError, setConnectionError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const [confirmRemove, setConfirmRemove] = useState(false);
  const busy = useRef(false);
  const stream = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const controls = useRef<HTMLDivElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const statusLine = useRef<HTMLParagraphElement>(null);
  const downloadButton = useRef<HTMLButtonElement>(null);
  const removeButton = useRef<HTMLButtonElement>(null);
  const pendingFocus = useRef(false);
  const restoreRemoveFocus = useRef(false);

  const accept = useCallback((next: EndgameTableState) => {
    if (!mounted.current || (latest.current && next.revision <= latest.current.revision)) return;
    latest.current = next;
    setState(next);
  }, []);
  const connect = useCallback(async () => {
    stream.current?.abort();
    const controller = new AbortController();
    stream.current = controller;
    setConnectionError(null);
    try {
      const response = await apiFetch(base() + '/events', { signal: controller.signal });
      if (controller.signal.aborted) return;
      if (response.status === 404) {
        setUnavailable(true);
        return;
      }
      if (!response.ok) throw await requestFailure(response, 'read the table download progress');
      await readProgress<EndgameTableState>(response, controller.signal, accept, next => !active(next));
    } catch (error) {
      if (!controller.signal.aborted) setConnectionError(error);
    } finally {
      if (stream.current === controller) stream.current = null;
    }
  }, [accept]);
  useEffect(() => {
    mounted.current = true;
    void connect();
    return () => {
      mounted.current = false;
      stream.current?.abort();
      stream.current = null;
    };
  }, [connect]);

  const running = active(state);
  const status = state?.status;
  useEffect(() => {
    if (!pendingFocus.current) return;
    if (document.activeElement !== document.body && !controls.current?.contains(document.activeElement)) {
      pendingFocus.current = false;
      return;
    }
    if (status === 'running') cancelButton.current?.focus();
    else if (!running) {
      (statusLine.current ?? downloadButton.current)?.focus();
      pendingFocus.current = false;
    }
  }, [running, status, state?.installed.files_on_disk]);
  useEffect(() => {
    if (!confirmRemove && restoreRemoveFocus.current) {
      restoreRemoveFocus.current = false;
      removeButton.current?.focus();
    }
  }, [confirmRemove]);

  function closeConfirmation() {
    if (!busy.current) {
      restoreRemoveFocus.current = true;
      setConfirmRemove(false);
    }
  }

  async function act(action: keyof typeof actions) {
    if (busy.current || (action === 'cancel' ? status !== 'running' : running)) return;
    busy.current = true;
    setPending(true);
    setActionError(null);
    const { method, path, label } = actions[action];
    try {
      const response = await apiFetch(base() + path, { method });
      if (!response.ok) {
        if (mounted.current && (response.status === 409 || action === 'remove')) void connect();
        throw await requestFailure(response, label);
      }
      const next = await response.json() as EndgameTableState;
      if (!mounted.current) return;
      if (action === 'remove') setConfirmRemove(false);
      pendingFocus.current = true;
      accept(next);
      if (active(next) && (action === 'download' || !stream.current)) void connect();
    } catch (error) {
      if (mounted.current) setActionError(error);
    } finally {
      busy.current = false;
      if (mounted.current) setPending(false);
    }
  }

  if (unavailable) return browserInfo;
  const retry = connectionError !== null ? <>
    <StatusLine kind="error">{errorNotice(connectionError, 'read the table download progress')}</StatusLine>
    <Button onClick={() => void connect()}>Reconnect to download progress</Button>
  </> : null;
  if (!state) return retry ?? <LoadingLine>Checking the endgame tables…</LoadingLine>;
  const installed = state.installed;
  const remaining = Math.max(1, Math.round((state.bytes_total - state.bytes_done) / (1024 * 1024)));
  const progress = `${megabytes(state.bytes_done)} of ${megabytes(state.bytes_total)}`;
  const summary = status === 'cancelled' ? `Download cancelled. Download again to get the remaining ${remaining} MiB.`
    : installed.complete ? 'Five-piece tables are ready.'
      : installed.rejected_files.length > 0 ? 'Some files did not pass the check. Download again to replace them.'
        : installed.files_on_disk > 0 ? `Download ${remaining} MiB to finish installing five-piece tables.`
          : `Five-piece tables are not installed. Download size: ${remaining} MiB.`;

  return <div className="settings-stack" ref={controls}>
    {running ? <>
      <ProgressBar label="Downloading tables" value={state.bytes_done} max={state.bytes_total} valueText={progress} />
      {status === 'cancelling' ? <StatusLine>Cancelling download…</StatusLine> : null}
      <Button ref={cancelButton} aria-disabled={pending || status === 'cancelling'} onClick={() => void act('cancel')}>Cancel download</Button>
    </> : <>
      {status === 'failed' && state.error
        ? <StatusLine ref={statusLine} tabIndex={-1} kind="error">{state.error}</StatusLine>
        : <StatusLine ref={statusLine} tabIndex={-1}>{summary}</StatusLine>}
      {!installed.complete ? <Button ref={downloadButton} variant="primary" aria-disabled={pending} onClick={() => void act('download')}>Download five-piece tables</Button> : null}
      {installed.files_on_disk > 0 ? <Button ref={removeButton} aria-disabled={pending} onClick={() => {
        if (!busy.current) { setActionError(null); setConfirmRemove(true); }
      }}>Remove five-piece tables</Button> : null}
    </>}
    {retry}
    {!confirmRemove && actionError !== null ? <StatusLine kind="error">{errorNotice(actionError)}</StatusLine> : null}
    {confirmRemove ? <Dialog open title="Remove five-piece tables?" description="The included tables for up to four pieces will stay." onClose={closeConfirmation} closeDisabled={pending}>
      <Button disabled={pending} onClick={closeConfirmation}>Keep tables</Button>
      <Button variant="primary" disabled={pending || running} onClick={() => void act('remove')}>{pending ? 'Removing…' : 'Remove tables'}</Button>
      {actionError !== null ? <StatusLine kind="error">{errorNotice(actionError)}</StatusLine> : null}
    </Dialog> : null}
  </div>;
}

export function EndgameTablesPanel() {
  return <Panel id="endgame-tables" tabIndex={-1} title="Endgame tables">
    <p>Positions with up to 4 pieces: included.</p>
    {isDesktop() ? <DesktopEndgameTables /> : browserInfo}
  </Panel>;
}
