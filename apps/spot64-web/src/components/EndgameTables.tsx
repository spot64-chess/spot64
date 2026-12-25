import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiRequestError, requestFailure } from '../api/client';
import { readProgress } from '../api/progress';
import type { EndgameTableState } from '../api/types';
import { apiBase, apiFetch, isDesktop } from '../platform';
import { errorNotice } from './ErrorNotice';
import { Button, Dialog, SettingRow, StatusLine } from './Primitives';

const active = (state: EndgameTableState | null) => state?.status === 'running' || state?.status === 'cancelling';
const megabytes = (bytes: number) => `${(bytes / 1_000_000).toFixed(1)} MB`;
const base = () => `${apiBase()}/app/endgame-tables`;
const browserInfo = 'Ask whoever runs Spot64 to add tables for five pieces.';
const actions = {
  download: { method: 'POST', path: '', label: 'start the table download' },
  cancel: { method: 'DELETE', path: '', label: 'cancel the table download' },
  remove: { method: 'DELETE', path: '/files', label: 'remove the five-piece tables' },
} as const;

export function useEndgameTables() {
  const [state, setState] = useState<EndgameTableState | null>(null);
  const latest = useRef<EndgameTableState | null>(null);
  const [unavailable, setUnavailable] = useState(false);
  const [connectionError, setConnectionError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [pending, setPending] = useState(false);
  const busy = useRef(false);
  const stream = useRef<AbortController | null>(null);
  const mounted = useRef(false);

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

  async function act(action: keyof typeof actions, accepted?: () => void) {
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
      accepted?.();
      accept(next);
      if (active(latest.current) && (action === 'download' || !stream.current)) void connect();
    } catch (error) {
      if (mounted.current) setActionError(error);
    } finally {
      busy.current = false;
      if (mounted.current) setPending(false);
    }
  }

  return { state, running, unavailable, connectionError, actionError, setActionError, pending, connect, act };
}

function DesktopEndgameTables() {
  const { state, running, unavailable, connectionError, actionError, setActionError, pending, connect, act } = useEndgameTables();
  const [confirmRemove, setConfirmRemove] = useState(false);
  const controls = useRef<HTMLDivElement>(null);
  const cancelButton = useRef<HTMLButtonElement>(null);
  const statusLine = useRef<HTMLParagraphElement>(null);
  const downloadButton = useRef<HTMLButtonElement>(null);
  const removeButton = useRef<HTMLButtonElement>(null);
  const pendingFocus = useRef(false);
  const restoreRemoveFocus = useRef(false);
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
    if (!pending) {
      restoreRemoveFocus.current = true;
      setConfirmRemove(false);
    }
  }

  function change(action: keyof typeof actions) {
    return act(action, () => {
      if (action === 'remove') setConfirmRemove(false);
      pendingFocus.current = true;
    });
  }

  const installed = state?.installed;
  const remaining = state ? Math.max(1, Math.round((state.bytes_total - state.bytes_done) / (1024 * 1024))) : 934;
  const size = `${remaining} MiB${state?.bytes_done ? ' left' : ''}. No games are sent.`;
  let line: React.ReactNode = unavailable ? browserInfo : 'Checking your endgame tables…';
  let error = false;
  if (connectionError !== null) {
    line = errorNotice(connectionError, 'read the table download progress');
    error = true;
  } else if (!confirmRemove && actionError !== null) {
    line = errorNotice(actionError);
    error = true;
  } else if (state && installed) {
    const speed = state.bytes_per_second;
    if (running) line = status === 'cancelling' ? 'Cancelling…' : `${megabytes(state.bytes_done)} of ${megabytes(state.bytes_total)}${speed ? ` · ${megabytes(speed)}/s` : ''}`;
    else if (status === 'failed') {
      line = state.error_code === 'endgame_table_space' ? `Free some disk space and try again. ${size}`
        : <>{errorNotice(new ApiRequestError(state.error ?? 'Download failed', 500, state.error_code), 'download the tables')} {size}</>;
      error = true;
    } else if (installed.complete) line = `Installed · ${megabytes(installed.bytes_on_disk)}.`;
    else if (status === 'cancelled') line = `Download cancelled. Download again to get the remaining ${remaining} MiB. No games are sent.`;
    else if (installed.rejected_files.length > 0) line = `Some files need replacing. ${size}`;
    else line = size;
  }

  return <>
    <SettingRow id="endgame-tables" title="Endgame tables" className="settings-download" note={
      <StatusLine kind={error ? 'error' : 'status'} ref={statusLine} tabIndex={-1}>{line}</StatusLine>
    } control={<div className="settings-download-action" ref={controls}>
      {running ? <>
        <progress aria-label="Downloading tables" aria-valuetext={state ? `${megabytes(state.bytes_done)} of ${megabytes(state.bytes_total)}` : undefined} value={state?.bytes_done} max={state?.bytes_total} />
        <Button ref={cancelButton} aria-disabled={pending || status === 'cancelling'} onClick={() => void change('cancel')}>Cancel</Button>
      </> : connectionError !== null ? <Button onClick={() => void connect()}>Reconnect</Button>
        : !unavailable && !installed?.complete ? <Button ref={downloadButton} disabled={!state} aria-disabled={pending} onClick={() => void change('download')}>Download five-piece tables</Button> : null}
    </div>} />
    <SettingRow title="Remove five-piece tables" note="Tables for up to four pieces stay." control={
      <Button ref={removeButton} disabled={!installed?.files_on_disk || running || pending} onClick={() => {
        if (!pending) { setActionError(null); setConfirmRemove(true); }
      }}>Remove five-piece tables</Button>
    }>
    {confirmRemove ? <Dialog open title="Remove five-piece tables?" description="The included tables for up to four pieces will stay." onClose={closeConfirmation} closeDisabled={pending}>
      <div className="settings-actions">
        <Button disabled={pending} onClick={closeConfirmation}>Keep tables</Button>
        <Button variant="primary" disabled={pending || running} onClick={() => void change('remove')}>{pending ? 'Removing…' : 'Remove tables'}</Button>
      </div>
      {actionError !== null ? <StatusLine kind="error">{errorNotice(actionError)}</StatusLine> : null}
    </Dialog> : null}
    </SettingRow>
  </>;
}

export function EndgameTablesPanel() {
  return isDesktop() ? <DesktopEndgameTables /> : <SettingRow id="endgame-tables" title="Endgame tables" note={browserInfo} />;
}
