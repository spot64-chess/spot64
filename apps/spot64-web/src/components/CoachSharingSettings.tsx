import { errorNotice } from './ErrorNotice';
import { playerDisplayName } from '../labels';
import type { ReactNode } from 'react';
import { useEffect, useId, useRef, useState } from 'react';
import { ApiClient, getActivePlayerId } from '../api/client';
import type { SharedCoachRead } from '../api/types';
import { isDesktop, saveCoachPacket } from '../platform';
import { Button, Field, ListRow, LoadingLine, Panel, StatusLine } from './Primitives';

function readPlayer(): string | null {
  try { return getActivePlayerId(); } catch { return null; }
}

function sharedDateText(value: string): string {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
}

export function CoachSharingSettings() {
  const [playerId, setPlayerId] = useState(readPlayer);
  useEffect(() => {
    const refresh = () => setPlayerId(readPlayer());
    window.addEventListener('storage', refresh);
    window.addEventListener('focus', refresh);
    return () => {
      window.removeEventListener('storage', refresh);
      window.removeEventListener('focus', refresh);
    };
  }, []);

  return <Panel id="settings-coach-sharing" className="coach-sharing" tabIndex={-1} title="Share with a coach">
    <p>Your coach sees your skills, recurring mistakes, ratings and progress. They cannot open or replay your games.</p>
    {playerId ? <PlayerCoachSharing key={playerId} playerId={playerId} />
      : <StatusLine>No player is open.</StatusLine>}
  </Panel>;
}

function CoachPacketDownload({ playerId }: { playerId: string }) {
  const [downloading, setDownloading] = useState(false);
  const [downloadError, setDownloadError] = useState<ReactNode>(null);
  const downloadRequest = useRef<AbortController | null>(null);

  useEffect(() => () => { downloadRequest.current?.abort(); }, []);

  async function downloadPacket() {
    if (readPlayer() !== playerId) return;
    const controller = new AbortController();
    downloadRequest.current = controller;
    setDownloading(true);
    setDownloadError(null);
    try {
      const blob = await ApiClient.getCoachPacket(playerId, controller.signal);
      if (controller.signal.aborted) return;
      if (isDesktop()) {
        const packet = await blob.arrayBuffer();
        if (!controller.signal.aborted) await saveCoachPacket(packet);
        return;
      }
      const url = URL.createObjectURL(blob);
      try {
        const link = document.createElement('a');
        link.href = url;
        link.download = 'spot64-coach-packet.zip';
        document.body.append(link);
        try {
          link.click();
        } finally {
          link.remove();
        }
      } finally {
        URL.revokeObjectURL(url);
      }
    } catch (cause) {
      if (!controller.signal.aborted) {
        setDownloadError(errorNotice(cause, 'download the coach packet'));
      }
    } finally {
      if (!controller.signal.aborted) setDownloading(false);
    }
  }

  return <>
    <p>Save your recurring mistakes and game positions. Anyone you send the file to can see those positions.</p>
    <Button onClick={() => void downloadPacket()} disabled={downloading}>
      {downloading ? 'Preparing…' : 'Download for your coach'}
    </Button>
    {downloading ? <LoadingLine>Preparing your download…</LoadingLine> : null}
    {downloadError ? <StatusLine kind="error">Coach packet unavailable: {downloadError}</StatusLine> : null}
  </>;
}

function PlayerCoachSharing({ playerId }: { playerId: string }) {
  const [code, setCode] = useState('');
  const [fieldError, setFieldError] = useState<string>();
  const [coaches, setCoaches] = useState<SharedCoachRead[] | null>(null);
  const [loadError, setLoadError] = useState<ReactNode>(null);
  const [loadRequest, setLoadRequest] = useState<{ sharedCode?: string }>({});
  const [confirming, setConfirming] = useState<string | null>(null);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState<{ kind: 'status' | 'error'; message: ReactNode } | null>(null);
  const locked = useRef(false);
  const codeField = useRef<HTMLInputElement>(null);
  const listHeading = useRef<HTMLHeadingElement>(null);
  const confirmButton = useRef<HTMLButtonElement>(null);
  const listHeadingId = useId();
  const loading = coaches === null && loadError === null;
  const busy = pending || loading;

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const result = await ApiClient.getSharedCoaches(playerId);
        if (cancelled) return;
        setCoaches(result.coaches);
        if (loadRequest.sharedCode) {
          const coach = result.coaches.find(entry => entry.coach_id === loadRequest.sharedCode);
          setNotice({ kind: 'status', message: `Now sharing with ${playerDisplayName(coach?.display_name) ?? 'this coach'}.` });
        }
      } catch (cause) {
        if (cancelled) return;
        setLoadError(errorNotice(cause, 'load your coaches'));
        if (loadRequest.sharedCode) setNotice({ kind: 'status', message: 'Now sharing with this coach.' });
      }
    };
    void load();
    return () => { cancelled = true; };
  }, [playerId, loadRequest]);

  function refresh(sharedCode?: string) {
    setCoaches(null);
    setLoadError(null);
    setLoadRequest({ sharedCode });
  }

  async function share() {
    if (busy || locked.current || readPlayer() !== playerId) return;
    setNotice(null);
    const trimmed = code.trim();
    if (!trimmed) {
      setFieldError('Enter a coach code.');
      codeField.current?.focus();
      return;
    }
    locked.current = true;
    setPending(true);
    setConfirming(null);
    try {
      await ApiClient.shareWithCoach(playerId, trimmed);
      setCode('');
      refresh(trimmed);
    } catch (cause) {
      setNotice({ kind: 'error', message: errorNotice(cause, 'share with this coach') });
    } finally {
      setPending(false);
      locked.current = false;
    }
  }

  async function stopSharing(coach: SharedCoachRead) {
    if (busy || locked.current || confirming !== coach.coach_id || readPlayer() !== playerId) return;
    locked.current = true;
    setPending(true);
    setNotice(null);
    try {
      await ApiClient.stopSharingWithCoach(playerId, coach.coach_id);
      listHeading.current?.focus();
      setCoaches(current => current?.filter(entry => entry.coach_id !== coach.coach_id) ?? null);
      setConfirming(null);
      setNotice({ kind: 'status', message: `Stopped sharing with ${playerDisplayName(coach.display_name) ?? 'Unnamed coach'}.` });
    } catch (cause) {
      setNotice({ kind: 'error', message: errorNotice(cause, 'stop sharing your progress') });
    } finally {
      setPending(false);
      locked.current = false;
    }
  }

  return <>
    <form className="settings-stack" noValidate onSubmit={event => { event.preventDefault(); void share(); }}>
      <Field ref={codeField} label="Coach code" type="text" required autoComplete="off" spellCheck={false}
        value={code} disabled={pending} error={fieldError} onChange={event => { setCode(event.target.value); setFieldError(undefined); }} />
      <Button type="submit" variant="primary" disabled={busy}>Share</Button>
    </form>
    <h3 id={listHeadingId} ref={listHeading} tabIndex={-1}>Coaches you share with</h3>
    {loading ? <LoadingLine>Loading coaches…</LoadingLine> : null}
    {loadError ? <>
      <StatusLine kind="error">{loadError}</StatusLine>
      <Button disabled={pending} onClick={() => refresh()}>Try again</Button>
    </> : null}
    {coaches?.length === 0 ? <p>You do not share with a coach.</p> : null}
    {coaches && coaches.length > 0 ? <ul className="settings-coaches" aria-labelledby={listHeadingId}>
      {coaches.map(coach => {
        const name = playerDisplayName(coach.display_name) ?? 'Unnamed coach';
        const isConfirming = confirming === coach.coach_id;
        return <ListRow key={coach.coach_id} label={name} description={<>Shared <time dateTime={coach.linked_at}>{sharedDateText(coach.linked_at)}</time></>}
          trailing={<div className="settings-stack">
            <Button ref={isConfirming ? confirmButton : undefined} disabled={busy} aria-label={isConfirming ? undefined : `Stop sharing with ${name}`} onClick={() => {
              if (isConfirming) void stopSharing(coach);
              else { setConfirming(coach.coach_id); setNotice(null); }
            }}>{isConfirming ? `Stop sharing with ${name} — confirm` : 'Stop sharing'}</Button>
            {isConfirming ? <Button disabled={busy} onClick={() => { confirmButton.current?.focus(); setConfirming(null); }}>Cancel</Button> : null}
          </div>} />;
      })}
    </ul> : null}
    {notice ? <StatusLine kind={notice.kind}>{notice.message}</StatusLine> : null}
    <CoachPacketDownload playerId={playerId} />
  </>;
}
