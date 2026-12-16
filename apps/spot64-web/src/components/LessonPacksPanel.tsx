import type { ReactNode } from 'react';
import { errorNotice } from './ErrorNotice';
import { useEffect, useId, useRef, useState } from 'react';
import { LessonPacksApi, MAX_PACK_BYTES } from '../api/lessonPacks';
import type { LessonRead, PackRead, ProsePageRead } from '../api/types';
import { Button, Panel } from './Primitives';
import { Rules } from './Study';
import { PackLessonPlayer } from './PackLessonPlayer';
import type { PackPageLink } from './PackPageDetails';
import { PackProsePage } from './PackProsePage';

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

type PackPage = PackRead['chapters'][number]['pages'][number];
type View = { kind: 'lesson'; read: LessonRead } | { kind: 'prose'; read: ProsePageRead };

/** Prose opens once the pack's check has finished; a lesson only when every accepted answer was confirmed. */
function openable(pack: PackRead, page: PackPage): boolean {
  return pack.state === 'verified' && (page.kind === 'prose' || page.state === 'verified');
}

/** Why a lesson cannot be used, naming the accepted answer that failed in a course by the player's move number, as Also accepted does. */
function pageState(page: PackPage): string {
  if (page.kind === 'prose') return 'Text page';
  const where = page.failing_ply === null ? ''
    : page.failing_answer !== null ? `, problem in the answer ${page.failing_answer} at move ${Math.ceil(page.failing_ply / 2)}`
      : `, problem at solution move ${page.failing_ply}`;
  return `${stateLabel(page.state ?? 'pending')}${where}${page.reason ? `. ${page.reason}` : ''}`;
}

/** A unit's checkpoint positions as checked: counts and reasons only, so no position is seen before a checkpoint shows it. */
function CheckpointCheck({ title, check }: { title: string; check: NonNullable<PackRead['chapters'][number]['checkpoint']> }) {
  return <>
    <p>Checkpoint positions: {check.confirmed} of {check.positions} confirmed. They stay hidden until a checkpoint shows them.</p>
    {check.rejected.length > 0 && <ul aria-label={`${title}: checkpoint positions not usable`}>{check.rejected.map(item => <li key={item.id}>
      Position {item.number}: {stateLabel('rejected')}{item.reason ? `. ${item.reason}` : ''}
    </li>)}</ul>}
  </>;
}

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
  const [view, setView] = useState<View | null>(null);
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  const [error, setError] = useState<ReactNode>('');
  const [confirmId, setConfirmId] = useState<string | null>(null);
  const [refresh, setRefresh] = useState(0);
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  // The page whose Open or Read button gets focus back when the page closes, and those buttons by page.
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
    if (view || !returnFocusTo.current) return;
    openButtons.current.get(returnFocusTo.current)?.focus();
    returnFocusTo.current = null;
  }, [view, packs]);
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
  function openPage(pack: PackRead, pageId: string) {
    const page = pack.chapters.flatMap(chapter => chapter.pages).find(item => item.id === pageId);
    if (!page || !openable(pack, page)) return;
    void act(async () => setView(page.kind === 'prose'
      ? { kind: 'prose', read: await LessonPacksApi.page(pack.id, page.id) }
      : { kind: 'lesson', read: await LessonPacksApi.lesson(pack.id, page.id) }), false);
  }
  // An open page takes the place of the list, so it appears where the player is looking.
  if (view) {
    const pack = packs.find(item => item.id === view.read.pack_id);
    const close = () => { returnFocusTo.current = `${view.read.pack_id}/${view.read.id}`; setError(''); setView(null); };
    const pages = pack ? pack.chapters.flatMap(chapter => chapter.pages) : [];
    const canOpen = (page: PackPage) => pack !== undefined && openable(pack, page);
    const link = (page: PackPage | undefined): PackPageLink | null => page && pack && openable(pack, page) ? { title: page.title, open: () => openPage(pack, page.id) } : null;
    const linkTo = (pageId: string) => link(pages.find(page => page.id === pageId));
    const key = `${view.read.pack_id}/${view.read.id}`;
    // A page that cannot open is stepped over, so Previous and Next still reach the pages beyond it.
    const index = pages.findIndex(page => page.id === view.read.id);
    return <>
      {error && <p role="alert">{error}</p>}
      {view.kind === 'lesson'
        ? <PackLessonPlayer key={key} lesson={view.read} onClose={close} linkTo={linkTo} />
        : <PackProsePage key={key} page={view.read} previous={link(pages.slice(0, index).findLast(canOpen))} next={link(pages.slice(index + 1).find(canOpen))} linkTo={linkTo} onClose={close} />}
    </>;
  }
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
      {pack.state !== 'unavailable' && pack.chapters.map(chapter => <section key={chapter.id ?? ''} className="pack-chapter" aria-label={chapter.title ?? undefined}>
        {chapter.title && <h4>{chapter.title}</h4>}
        <ul aria-label={chapter.title ? `${chapter.title}: pages` : `${pack.title} lessons`}>{chapter.pages.map(item => <li key={item.id}>
          <span>{item.title}: {pageState(item)}</span>{' '}
          {openable(pack, item) && <Button ref={button => { const key = `${pack.id}/${item.id}`; if (button) openButtons.current.set(key, button); else openButtons.current.delete(key); }} disabled={busy} onClick={() => openPage(pack, item.id)}>{item.kind === 'prose' ? 'Read' : 'Open'} {item.title}</Button>}
        </li>)}</ul>
        {chapter.checkpoint && <CheckpointCheck title={chapter.title ?? ''} check={chapter.checkpoint} />}
      </section>)}
      <Rules title="Source and installation">
        <p title={pack.sha256}>SHA-256: {pack.sha256.slice(0, 12)} · Installed: {new Date(pack.installed_at).toLocaleString()}</p>
        {pack.attribution && <p>Credit: {pack.attribution}</p>}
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
