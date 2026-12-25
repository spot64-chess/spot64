import type { ReactNode } from 'react';
import { errorNotice } from './ErrorNotice';
import { useEffect, useId, useRef, useState } from 'react';
import { LessonPacksApi, MAX_PACK_BYTES } from '../api/lessonPacks';
import { savePackFile } from '../utils/savePackFile';
import type { LessonRead, PackRead, ProsePageRead } from '../api/types';
import { Button, LoadingLine, Panel } from './Primitives';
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

/** Where and why a lesson failed its check. The pack's author needs both; a move is numbered as the player counts it. */
function problem(page: PackPage): string {
  const { failing_ply: ply, failing_answer: answer } = page;
  const where = ply === null ? '' : answer !== null ? ` Problem in the answer ${answer} at move ${Math.ceil(ply / 2)}` : ` Problem at solution move ${ply}`;
  return page.reason ? `${where && `${where}:`} ${page.reason}` : where;
}

export function LessonPacksPanel() {
  const [packs, setPacks] = useState<PackRead[] | null>(null);
  const [view, setView] = useState<View | null>(null);
  const [expandedPack, setExpandedPack] = useState<string | null>(null);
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
    const pack = packs?.find(item => item.id === view.read.pack_id);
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
    <div className="pack-tools"><label>Add a lesson pack file <input type="file" accept=".json,application/json" disabled={busy} onChange={event => {
      const file = event.target.files?.[0];
      event.target.value = '';
      if (!file) return;
      if (file.size > MAX_PACK_BYTES) { setError('A lesson pack file must be at most 512 KB.'); return; }
      void act(async () => { const pack = await LessonPacksApi.install(file); setExpandedPack(pack.id); });
    }} /></label>
    {packs?.length !== 0 && <Button disabled={busy} onClick={() => { setError(''); setRefresh(value => value + 1); }}>Refresh the list</Button>}</div>
    {error && <p role="alert">{error}</p>}
    {packs === null && !error && <LoadingLine>Loading lesson packs…</LoadingLine>}
    {packs?.length === 0 && <p>You have no lesson packs yet.</p>}
    {!!packs?.length && <ul className="study-rows pack-list" aria-label="Your lesson packs">{packs.map(pack => <li key={pack.id}>
      <details className="pack-outline" open={expandedPack === pack.id}>
        <summary onClick={event => { event.preventDefault(); setExpandedPack(expandedPack === pack.id ? null : pack.id); }}>
          <strong>{pack.title}</strong> <span>By {pack.author}</span>
          {pack.description && <p>{pack.description}</p>}
      {pack.state !== 'verified' ? <span role="status"> · {stateLabel(pack.state)}</span> : null}
        </summary>
        {pack.state !== 'verified' && pack.reason ? <p>{pack.reason}</p> : null}
      {pack.state !== 'unavailable' && pack.chapters.map(chapter => <section key={chapter.id ?? ''} className="pack-chapter" aria-label={chapter.title ?? undefined}>
        {chapter.title && <h4>{chapter.title}</h4>}
        <ul aria-label={chapter.title ? `${chapter.title}: pages` : `${pack.title} lessons`}>{chapter.pages.map(item => <li key={item.id}>
          {openable(pack, item)
            ? <Button ref={button => { const key = `${pack.id}/${item.id}`; if (button) openButtons.current.set(key, button); else openButtons.current.delete(key); }} disabled={busy} onClick={() => openPage(pack, item.id)}>{item.kind === 'prose' ? 'Read' : 'Open'} {item.title}</Button>
            : <span>{item.title}: {item.kind === 'lesson' && item.state === 'rejected' ? `You can’t play this lesson.${problem(item)}` : pack.state === 'pending' || pack.state === 'verifying' ? 'Not ready yet.' : 'Could not be checked.'}</span>}
        </li>)}</ul>
        {/* The number and the reason only: a player must not see a checkpoint position early. */}
        {chapter.checkpoint?.rejected.length ? <ul aria-label={`${chapter.title ?? ''}: checkpoint positions not usable`}>{chapter.checkpoint.rejected.map(item => <li key={item.id}>
          Checkpoint position {item.number}: not usable{item.reason ? `. ${item.reason}` : ''}
        </li>)}</ul> : null}
      </section>)}
      <div className="pack-provenance">
        <p>Licence: {pack.licence} · Version {pack.version}</p>
        {pack.attribution && <p>By {pack.attribution}</p>}
        {pack.source && <p>Source: {pack.source}</p>}
        {pack.file_kept
          ? <Button disabled={busy} aria-label={`Save pack file: ${pack.title}`} onClick={() => { void act(() => savePackFile(pack.id), false); }}>Save pack file</Button>
          : <p>To save this pack, uninstall it and add it again.</p>}
      </div>
      {(pack.state === 'failed' || pack.state === 'unavailable') && <Button disabled={busy} onClick={() => { void act(() => LessonPacksApi.retry(pack.id)); }}>Retry {pack.title}</Button>}
      {confirmId === pack.id ? <div role="group" aria-label={`Confirm uninstall ${pack.title}`}>
        <p>Uninstall {pack.title} and all its lessons?</p>
        <Button disabled={busy} onClick={() => { void act(async () => { await LessonPacksApi.uninstall(pack.id); setConfirmId(null); heading.current?.focus(); }); }}>Confirm uninstall {pack.title}</Button>
        <Button ref={cancelButton} disabled={busy} onClick={() => { cancelledUninstall.current = pack.id; setConfirmId(null); }}>Cancel uninstall</Button>
      </div> : <Button ref={button => { if (button) uninstallButtons.current.set(pack.id, button); else uninstallButtons.current.delete(pack.id); }} disabled={busy} onClick={() => setConfirmId(pack.id)}>Uninstall {pack.title}</Button>}
      </details>
    </li>)}</ul>}
  </Panel>;
}
