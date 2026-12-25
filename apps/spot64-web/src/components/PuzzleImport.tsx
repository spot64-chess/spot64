import { errorNotice } from './ErrorNotice';
import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import type { ReactNode } from 'react';
import { apiBase, apiFetch, choosePuzzleFile, isDesktop } from '../platform';
import { ApiClient, requestFailure } from '../api/client';
import type { PuzzleImportStart, PuzzleImportState } from '../api/types';
import { readProgress } from '../api/progress';
import { Button, LoadingLine, ProgressBar, SettingRow, StatusLine } from './Primitives';

const idle: PuzzleImportState = { revision: 0, status: 'idle', phase: null, done: 0, total: null, unit: 'puzzles', bytes_per_second: null, error: null, summary: null };
const activeJob = (state: PuzzleImportState) => state.status === 'running' || state.status === 'cancelling';
interface Controller {
  state: PuzzleImportState;
  desktop: boolean;
  pending: boolean;
  error: ReactNode | null;
  download: () => void;
  chooseFile: () => void;
  cancel: () => void;
  reconnect: (() => void) | null;
  startPuzzles: () => void;
}
const ImportContext = createContext<Controller | null>(null);

export function PuzzleImportProvider({ children, onStartPuzzles }: { children: ReactNode; onStartPuzzles: () => void }) {
  const desktop = isDesktop();
  const [state, setState] = useState(idle);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  const [streamError, setStreamError] = useState<ReactNode>(null);
  const busy = useRef(false);
  const latest = useRef(idle);
  const revision = useRef(-1);
  const stream = useRef<AbortController | null>(null);
  const mounted = useRef(false);
  const accept = useCallback((next: PuzzleImportState) => {
    if (!Number.isSafeInteger(next.revision) || next.revision < 0 || !['idle', 'running', 'cancelling', 'cancelled', 'succeeded', 'failed'].includes(next.status)) {
      throw new Error('Malformed puzzle import progress.');
    }
    if (!mounted.current || next.revision <= revision.current) return;
    revision.current = next.revision;
    latest.current = next;
    setState(next);
    setError(null);
    setStreamError(null);
  }, []);
  const request = useCallback(async (method: 'POST' | 'DELETE', body?: PuzzleImportStart) => {
    const response = await apiFetch(`${apiBase()}/app/puzzle-import`, {
      method,
      ...(body ? { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {}),
    });
    if (!response.ok) {
      throw await requestFailure(response, method === 'DELETE' ? 'cancel puzzle import' : 'start puzzle import');
    }
    return await response.json() as PuzzleImportState;
  }, []);
  const connect = useCallback(async () => {
    stream.current?.abort();
    const controller = new AbortController();
    stream.current = controller;
    setStreamError(null);
    try {
      const response = await apiFetch(`${apiBase()}/app/puzzle-import/events`, { signal: controller.signal });
      await readProgress<PuzzleImportState>(response, controller.signal, next => {
        if (stream.current === controller) accept(next);
      }, next => !activeJob(next));
    } catch (failure) {
      if (!controller.signal.aborted && mounted.current && stream.current === controller) {
        setStreamError(errorNotice(failure, 'read the puzzle import progress'));
      }
    } finally {
      if (stream.current === controller) stream.current = null;
    }
  }, [accept]);
  const running = activeJob(state);
  useEffect(() => {
    mounted.current = true;
    if (desktop) void connect();
    return () => {
      mounted.current = false;
      stream.current?.abort();
      stream.current = null;
    };
  }, [desktop, connect]);
  const act = async (action: 'download' | 'file' | 'cancel') => {
    if (!desktop || busy.current || (action !== 'cancel' && running) || (action === 'cancel' && state.status === 'cancelling')) return;
    busy.current = true; setPending(true); setError(null);
    try {
      const path = action === 'file' ? await choosePuzzleFile() : null;
      if (!mounted.current || (action === 'file' && path === null)) return;
      const next = await request(action === 'cancel' ? 'DELETE' : 'POST', action === 'cancel' ? undefined : action === 'file' ? { source: 'file', path } : { source: 'download' });
      if (mounted.current) {
        accept(next);
        if (activeJob(latest.current) && (action !== 'cancel' || stream.current === null)) void connect();
      }
    } catch (failure) {
      if (mounted.current) setError(errorNotice(failure, 'import puzzles'));
    } finally {
      busy.current = false;
      if (mounted.current) setPending(false);
    }
  };
  const reconnect = running && streamError ? () => {
    if (!stream.current) void connect();
  } : null;
  return <ImportContext.Provider value={{ state, desktop, pending, error: error ?? streamError, download: () => void act('download'), chooseFile: () => void act('file'), cancel: () => void act('cancel'), reconnect, startPuzzles: onStartPuzzles }}>{children}</ImportContext.Provider>;
}

export function usePuzzleImport() { return useContext(ImportContext); }
export function importProgressText(state: PuzzleImportState): string {
  if (state.status === 'cancelling') return 'Cancelling…';
  if (state.phase === 'download') {
    const mb = (bytes: number) => (bytes / 1_000_000).toFixed(1);
    return `${mb(state.done)}${state.total !== null ? ` of ${mb(state.total)}` : ''} MB downloaded`;
  }
  if (state.phase === 'import') return `${state.done.toLocaleString()}${state.total !== null ? ` of ${state.total.toLocaleString()}` : ''} puzzles added`;
  return 'Adding puzzles…';
}

function PuzzleSource() {
  return <p><a href="https://database.lichess.org/#puzzles">Lichess puzzles</a> · CC0</p>;
}
function BrowserPuzzleLibrary() {
  const [count, setCount] = useState<number | 'loading' | 'error'>('loading');
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    void ApiClient.getPuzzleLibrary().then(result => {
      if (current) setCount(result.puzzles);
    }).catch(() => {
      if (current) setCount('error');
    });
    return () => { current = false; };
  }, [attempt]);
  return <>
    {count === 'loading' ? <LoadingLine>Checking the puzzle library…</LoadingLine>
      : count === 'error' ? <>
        <p role="alert">Could not check the puzzle library.</p>
        <Button onClick={() => { setCount('loading'); setAttempt(value => value + 1); }}>Try again</Button>
      </>
      : <StatusLine>{count === 0 ? 'No puzzles installed yet.'
        : `${count.toLocaleString()} ${count === 1 ? 'puzzle' : 'puzzles'} installed.`}</StatusLine>}
    <PuzzleSource />
  </>;
}

export function PuzzleLibraryControls({ compact = false }: { compact?: boolean }) {
  const controller = usePuzzleImport();
  const controlsRef = useRef<HTMLDivElement>(null);
  const cancelRef = useRef<HTMLButtonElement>(null);
  const startRef = useRef<HTMLButtonElement>(null);
  const statusRef = useRef<HTMLParagraphElement>(null);
  const errorRef = useRef<HTMLParagraphElement>(null);
  const previousStatus = useRef(controller?.state.status);
  const status = controller?.state.status;
  const accepted = controller?.state.summary?.accepted ?? 0;
  useEffect(() => {
    if (previousStatus.current === status) return;
    previousStatus.current = status;
    if (document.activeElement !== document.body && !controlsRef.current?.contains(document.activeElement)) return;
    if (status === 'running') cancelRef.current?.focus();
    else if (!compact && status === 'succeeded' && accepted > 0) startRef.current?.focus();
    else if (status === 'cancelled' || status === 'failed' || status === 'succeeded') statusRef.current?.focus();
  }, [status, accepted, compact]);
  const requestError = controller?.error;
  useEffect(() => {
    if (requestError && (document.activeElement === document.body || controlsRef.current?.contains(document.activeElement))) errorRef.current?.focus();
  }, [requestError]);
  if (!controller?.desktop) return <BrowserPuzzleLibrary />;
  const { state, pending, error } = controller;
  const active = activeJob(state);
  const ready = state.status === 'succeeded' && accepted > 0;
  return <div ref={controlsRef} className="puzzle-library-controls">
    {!compact ? <PuzzleSource /> : null}
    {active ? <>
      <ProgressBar label={state.phase === 'download' ? 'Download' : 'Import'} value={state.total !== null ? state.done : undefined} max={state.total ?? undefined} valueText={importProgressText(state)} />
      <Button ref={cancelRef} aria-disabled={pending || state.status === 'cancelling'} onClick={controller.cancel}>{compact ? 'Cancel' : state.phase === 'download' ? 'Cancel download' : 'Cancel import'}</Button>
    </> : <>
      {state.status === 'succeeded' ? <>
        <StatusLine ref={statusRef} tabIndex={-1}>{ready ? 'Puzzles ready.' : compact ? 'No puzzles added. Try again.' : 'No puzzles added. Choose another file.'}</StatusLine>
        {state.error ? <StatusLine>{state.error}</StatusLine> : null}
        {ready && !compact ? <Button ref={startRef} variant="primary" onClick={controller.startPuzzles}>Start puzzles</Button> : null}
      </> : null}
      {state.status === 'cancelled' ? <StatusLine ref={statusRef} tabIndex={-1}>Import cancelled.</StatusLine> : null}
      {state.status === 'failed' ? <StatusLine ref={statusRef} tabIndex={-1} kind="error">{state.error ?? 'Could not import puzzles. Try again.'}</StatusLine> : null}
      <Button variant={ready ? 'secondary' : 'primary'} aria-disabled={pending} onClick={controller.download}>{compact ? 'Get puzzles' : 'Download puzzles'}</Button>
      <span className="meta">About 310 MB</span>
      {!compact ? <Button aria-disabled={pending} onClick={controller.chooseFile}>Choose a file…</Button> : null}
    </>}
    {error ? <StatusLine ref={errorRef} tabIndex={-1} kind="error">{error}</StatusLine> : null}
    {controller.reconnect ? <Button onClick={() => {
      cancelRef.current?.focus();
      controller.reconnect?.();
    }}>Reconnect to import progress</Button> : null}
  </div>;
}
function BrowserPuzzleRow() {
  const [status, setStatus] = useState<ReactNode>('Checking your puzzle library…');
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let current = true;
    void ApiClient.getPuzzleLibrary().then(({ puzzles }) => {
      if (current) setStatus(puzzles ? `${puzzles.toLocaleString()} ${puzzles === 1 ? 'puzzle' : 'puzzles'} installed.` : 'Ask whoever runs Spot64 to add puzzles.');
    }).catch(failure => {
      if (current) { setError(true); setStatus(errorNotice(failure, 'check your puzzle library')); }
    });
    return () => { current = false; };
  }, [attempt]);
  return <SettingRow id="puzzle-library" title="Puzzle library" className="settings-download" note={<StatusLine kind={error ? 'error' : 'status'}>{status}</StatusLine>} control={error ?
    <Button onClick={() => { setError(false); setStatus('Checking your puzzle library…'); setAttempt(value => value + 1); }}>Try again</Button> : null} />;
}

function DesktopPuzzleLibraryRows({ controller }: { controller: Controller }) {
  const action = useRef<HTMLButtonElement>(null);
  const file = useRef<HTMLButtonElement>(null);
  const statusLine = useRef<HTMLParagraphElement>(null);
  const { state, pending, error, reconnect } = controller;
  const jobStatus = state.status;
  const previousStatus = useRef(jobStatus);
  useEffect(() => {
    if (previousStatus.current === jobStatus) return;
    previousStatus.current = jobStatus;
    const focused = document.activeElement;
    if (focused !== document.body && focused !== action.current && focused !== file.current && !statusLine.current?.contains(focused)) return;
    if (jobStatus === 'running') action.current?.focus();
    else if (jobStatus === 'cancelled' || jobStatus === 'failed' || jobStatus === 'succeeded') statusLine.current?.focus();
  }, [jobStatus]);
  const running = activeJob(state);
  const ready = state.status === 'succeeded' && (state.summary?.accepted ?? 0) > 0;
  const failed = state.status === 'failed' || error !== null;
  let status: ReactNode = 'About 310 MB. No games are sent.';
  if (error) status = error;
  else if (running) status = importProgressText(state);
  else if (state.status === 'succeeded') status = ready ? `${state.summary?.inserted.toLocaleString()} added. Another download is about 310 MB.` : 'No puzzles matched. Try another file or download again (about 310 MB).';
  else if (state.status === 'cancelled') status = 'Cancelled. Your library is unchanged. Download again (about 310 MB).';
  else if (state.status === 'failed') status = state.error
    ? errorNotice(new Error(state.error), 'import puzzles', 'Choose another file or download again.')
    : 'Could not import puzzles. Choose another file or download again.';

  return <>
    <SettingRow id="puzzle-library" title="Puzzle library" className="settings-download" note={<>
      <StatusLine ref={statusLine} tabIndex={-1} kind={failed ? 'error' : 'status'}>{status}</StatusLine>
      {!running ? <p>Lichess puzzles, CC0.</p> : null}
    </>} control={
      <div className="settings-download-action">
        {running ? <progress aria-label="Puzzle import progress" max={state.total ?? undefined} value={state.total === null ? undefined : state.done} /> : null}
        <Button ref={action} aria-disabled={pending || state.status === 'cancelling'} onClick={running ? controller.cancel : controller.download}>
          {running ? 'Cancel' : 'Download puzzles'}
        </Button>
      </div>
    } />
    <SettingRow title="Import a puzzle file" note="Use a puzzle file from your computer." control={
      <Button ref={file} disabled={pending || running} onClick={controller.chooseFile}>Choose a file…</Button>
    } />
    {reconnect ? <SettingRow title="Puzzle import progress" control={
      <Button onClick={() => { action.current?.focus(); reconnect(); }}>Reconnect to import progress</Button>
    } /> : null}
  </>;
}

export function PuzzleLibraryPanel() {
  const controller = usePuzzleImport();
  return controller?.desktop ? <DesktopPuzzleLibraryRows controller={controller} /> : <BrowserPuzzleRow />;
}
