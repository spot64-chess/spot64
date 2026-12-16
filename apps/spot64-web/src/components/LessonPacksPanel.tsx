import type { ReactNode } from 'react';
import { errorNotice } from './ErrorNotice';
import { useEffect, useId, useRef, useState } from 'react';
import { LessonPacksApi, MAX_PACK_BYTES } from '../api/lessonPacks';
import type { LessonRead, PackRead } from '../api/types';
import { Button, Panel } from './Primitives';
import { Rules } from './Study';
import { PackLessonPlayer } from './PackLessonPlayer';

/** What a pack's or lesson's check state means for the player. */
const STATE_LABELS: Record<string, string> = {
  pending: 'Waiting to be checked',
  verifying: 'Checking…',
  verified: 'Ready',
  rejected: 'Not usable',
  failed: 'Check failed',
  unavailable: 'Could not be checked',
};
const stateLabel = (state: string) => STATE_LABELS[state] ?? state;

/** Save the pack's kept file under its pack id, byte for byte as it was added. */
async function savePackFile(pack: PackRead) {
  const url = URL.createObjectURL(await LessonPacksApi.file(pack.id));
  try {
    const link = document.createElement('a');
    link.href = url;
    link.download = `${pack.id}.json`;
    document.body.append(link);
    try { link.click(); } finally { link.remove(); }
  } finally {
    URL.revokeObjectURL(url);
  }
}

export function LessonPacksPanel() {
  const [packs, setPacks] = useState<PackRead[]>([]);
  const [lesson, setLesson] = useState<LessonRead | null>(null);
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const [error, setError] = useState<ReactNode>('');
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  // The lesson whose Open button gets focus back when the lesson closes, and those buttons by lesson.
  const returnFocusTo = useRef<string | null>(null);
  const openButtons = useRef(new Map<string, HTMLButtonElement>());
  const uninstallButtons = useRef(new Map<string, HTMLButtonElement>());
  const cancelButton = useRef<HTMLButtonElement>(null);
  const cancelledUninstall = useRef<string | null>(null);
  useEffect(() => {
    if (confirmId) cancelButton.current?.focus();
    else if (cancelledUninstall.current) {
      uninstallButtons.current.get(cancelledUninstall.current)?.focus();
      cancelledUninstall.current = null;
    }
  }, [confirmId]);
  useEffect(() => {
    if (lesson || !returnFocusTo.current) return;
    openButtons.current.get(returnFocusTo.current)?.focus();
    returnFocusTo.current = null;
  }, [lesson, packs]);
  useEffect(() => {
    let active = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    async function load() {
      try {
        const result = await LessonPacksApi.list();
        if (!active) return;
        setPacks(result);
        if (result.some(pack => pack.state === 'pending' || pack.state === 'verifying')) timer = setTimeout(() => { void load(); }, 1500);
      } catch (cause) { if (active) setError(errorNotice(cause, 'load lesson packs')); }
    }
    void load();
    return () => { active = false; clearTimeout(timer); };
  }, [refresh]);
  async function act(action: () => Promise<unknown>, reload = true) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError('');
    try { await action(); if (reload) setRefresh(value => value + 1); }
    catch (cause) { setError(errorNotice(cause, 'update lesson packs')); }
    finally { locked.current = false; setBusy(false); }
  }
  // An open lesson takes the place of the list, so it appears where the player is looking.
  if (lesson) return <PackLessonPlayer key={`${lesson.pack_id}/${lesson.id}`} lesson={lesson} onClose={() => {
    returnFocusTo.current = `${lesson.pack_id}/${lesson.id}`;
    setLesson(null);
  }} />;
  return <Panel aria-labelledby={headingId}>
    <h2 id={headingId} ref={heading} tabIndex={-1}>Community lesson packs</h2>
    <p>Add lesson packs that other players share as a file. Spot64 checks every lesson before you can play it. Pack lessons are practice only: they do not change your progress or skills.</p>
    <div className="pack-tools"><label>Add a lesson pack file <input type="file" accept=".json,application/json" disabled={busy} onChange={event => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (!file) return;
      if (file.size > MAX_PACK_BYTES) { setError('A lesson pack file must be at most 512 KB.'); return; }
      void act(() => LessonPacksApi.install(file));
    }} /></label>
    <Button disabled={busy} onClick={() => setRefresh(value => value + 1)}>Refresh the list</Button></div>
    {error && <p role="alert">{error}</p>}
    {packs.length === 0 && <p>You have no lesson packs yet.</p>}
    <ul className="pack-list" aria-label="Your lesson packs">{packs.map(pack => <li key={pack.id}>
      <h3>{pack.title}</h3>
      <p className="meta">By {pack.author} · Licence: {pack.licence} · Version {pack.version}</p>
      {pack.description && <p>{pack.description}</p>}
      <p role="status">{stateLabel(pack.state)}{pack.reason ? `: ${pack.reason}` : ''}</p>
      {pack.state !== 'unavailable' && <ul aria-label={`${pack.title} lessons`}>{pack.chapters.flatMap(chapter => chapter.pages).filter(page => page.kind === 'lesson').map(item => <li key={item.id}>
        <span>{item.title}: {stateLabel(item.state ?? 'pending')}{item.failing_ply !== null ? `, problem at solution move ${item.failing_ply}` : ''}{item.reason ? `. ${item.reason}` : ''}</span>{' '}
        {pack.state === 'verified' && item.state === 'verified' && <Button ref={button => { const key = `${pack.id}/${item.id}`; if (button) openButtons.current.set(key, button); else openButtons.current.delete(key); }} disabled={busy} onClick={() => { void act(async () => setLesson(await LessonPacksApi.lesson(pack.id, item.id)), false); }}>Open {item.title}</Button>}
      </li>)}</ul>}
      <Rules title="Source and installation">
        <p title={pack.sha256}>SHA-256: {pack.sha256.slice(0, 12)} · Installed: {new Date(pack.installed_at).toLocaleString()}</p>
        {pack.source && <p>Source: {pack.source}</p>}
        {pack.file_kept
          ? <Button disabled={busy} aria-label={`Save pack file: ${pack.title}`} onClick={() => { void act(() => savePackFile(pack), false); }}>Save pack file</Button>
          : <p>Spot64 did not keep a copy of this file when it was added. To be able to save it, uninstall the pack and add it again from your file.</p>}
      </Rules>
      {(pack.state === 'failed' || pack.state === 'unavailable') && <Button disabled={busy} onClick={() => { void act(() => LessonPacksApi.retry(pack.id)); }}>Retry {pack.title}</Button>}
      {confirmId === pack.id ? <div role="group" aria-label={`Confirm uninstall ${pack.title}`}>
        <p>Uninstall {pack.title} and all its lessons? Keep your file: you can add it again later, and Spot64 checks it again.</p>
        <Button disabled={busy} onClick={() => { void act(async () => { await LessonPacksApi.uninstall(pack.id); setConfirmId(null); heading.current?.focus(); }); }}>Confirm uninstall {pack.title}</Button>
        <Button ref={cancelButton} disabled={busy} onClick={() => { cancelledUninstall.current = pack.id; setConfirmId(null); }}>Cancel uninstall</Button>
      </div> : <Button ref={button => { if (button) uninstallButtons.current.set(pack.id, button); else uninstallButtons.current.delete(pack.id); }} disabled={busy} onClick={() => setConfirmId(pack.id)}>Uninstall {pack.title}</Button>}
    </li>)}</ul>
  </Panel>;
}
