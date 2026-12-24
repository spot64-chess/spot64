import { useEffect, useRef, useState } from 'react';
import { FoundationsApi } from '../api/foundations';
import { LessonPacksApi } from '../api/lessonPacks';
import { savePackFile } from '../utils/savePackFile';
import type { LessonRead, PathRead, ProsePageRead, UnitRead } from '../api/types';
import { FOUNDATIONS_ROUTE, foundationsAttemptPath, foundationsUnitPath } from '../foundationsRoute';
import { FOUNDATIONS_TITLE, foundationsCheckState, foundationsUnitState } from '../labels';
import { AppLink } from './AppLink';
import { ErrorNotice } from './ErrorNotice';
import { FoundationsCheckpoint } from './FoundationsCheckpoint';
import { FoundationsPractice, RetryDate, type OpenPuzzleLibrary } from './FoundationsPractice';
import { Column } from './Layout';
import { PackLessonPlayer } from './PackLessonPlayer';
import type { PackPageLink } from './PackPageDetails';
import { PackProsePage } from './PackProsePage';
import { Button, EmptyState, LoadingLine, Panel, ProgressBar } from './Primitives';
import { mistakeName, ProvisionalNote } from './provisional';
import { Rules } from './Study';
import './Foundations.css';

const checking = (state: string) => state === 'pending' || state === 'verifying';
const canOpen = (page: UnitRead['pages'][number]) => page.kind === 'prose' || page.state === 'verified';

type Navigate = (path: string) => void;

export function FoundationsScreen({ search, onNavigate, onOpenPuzzleLibrary }: {
  search: string;
  onNavigate: Navigate;
  onOpenPuzzleLibrary: OpenPuzzleLibrary;
}) {
  const query = new URLSearchParams(search);
  const attemptId = query.get('attempt');
  return attemptId
    ? <FoundationsCheckpoint key={attemptId} attemptId={attemptId} onNavigate={onNavigate} onOpenPuzzleLibrary={onOpenPuzzleLibrary} />
    : <FoundationsPath unitId={query.get('unit')} pageId={query.get('page')} onNavigate={onNavigate} onOpenPuzzleLibrary={onOpenPuzzleLibrary} />;
}

function FoundationsPath({ unitId, pageId, onNavigate, onOpenPuzzleLibrary }: {
  unitId: string | null; pageId: string | null; onNavigate: Navigate; onOpenPuzzleLibrary: OpenPuzzleLibrary;
}) {
  const [path, setPath] = useState<PathRead>();
  const [error, setError] = useState<unknown>();
  const [unsaved, setUnsaved] = useState<unknown>();
  const [refresh, setRefresh] = useState(0);
  const reload = () => { setError(undefined); setRefresh(value => value + 1); };
  useEffect(() => {
    let current = true;
    let timer: ReturnType<typeof setTimeout> | undefined;
    // Opening installs or updates the path and re-checks a check that did not finish; while it is checked, read it.
    async function load(open: boolean) {
      try {
        const data = await (open ? FoundationsApi.open() : FoundationsApi.path());
        if (!current) return;
        setPath(data);
        const retryAt = Math.min(...data.units.flatMap(unit => unit.state === 'waiting' && unit.retry_from ? [Date.parse(unit.retry_from)] : []));
        if (checking(data.state)) timer = setTimeout(() => void load(false), 1500);
        else if (Number.isFinite(retryAt)) timer = setTimeout(() => void load(false), Math.max(1500, retryAt - Date.now()));
      } catch (failure) {
        if (current) setError(failure);
      }
    }
    void load(true);
    return () => { current = false; clearTimeout(timer); };
  }, [refresh]);

  const unit = unitId === null ? undefined : path?.units.find(item => item.id === unitId);
  const openedId = unit?.id;
  useEffect(() => {
    if (openedId === undefined) return;
    let current = true;
    FoundationsApi.openUnit(openedId).catch((failure: unknown) => { if (current) setUnsaved(failure); });
    // The notice belongs to this unit, so leaving it takes the notice away.
    return () => { current = false; setUnsaved(undefined); };
  }, [openedId, refresh]);
  return <Column className="foundations">
    {error !== undefined && <div><ErrorNotice error={error} action="load the foundations path" />
      <Button onClick={reload}>Try again</Button></div>}
    {unsaved !== undefined && <div><ErrorNotice error={unsaved} action="save that you opened this unit" />
      <Button onClick={reload}>Try again</Button></div>}
    {!path ? <>
      <h1>{FOUNDATIONS_TITLE}</h1>
      {error === undefined && <LoadingLine>Loading the foundations path…</LoadingLine>}
    </> : unitId === null ? <PathOutline path={path} onNavigate={onNavigate} /> : !unit ?
      <EmptyState title="Unit not found" action={<AppLink className="study-link" path={FOUNDATIONS_ROUTE} onNavigate={onNavigate}>Back to Foundations</AppLink>}>
        <p>Choose a unit from the current path.</p>
      </EmptyState>
      : pageId === null ? <UnitOverview key={unit.id} unit={unit} packState={path.state} onNavigate={onNavigate} onOpenPuzzleLibrary={onOpenPuzzleLibrary} />
        : <UnitPage key={`${path.sha256}:${unit.id}:${pageId}`} packId={path.pack_id} packState={path.state} unit={unit} pageId={pageId} onNavigate={onNavigate} />}
  </Column>;
}

function UnitNotes({ unit, onNavigate }: { unit: UnitRead; onNavigate: Navigate }) {
  return <>
    {unit.concepts.length > 0 && <p>Concepts: {unit.concepts.map(concept => concept.name).join(', ')}.</p>}
    {unit.builds_on.length > 0 && <p>Builds on {unit.builds_on.map(({ concept, unit_id, unit_title, passed }, index) =>
          <span key={concept.id}>{index > 0 && ', '}{unit_id ? <AppLink path={foundationsUnitPath(unit_id)} onNavigate={onNavigate}>{unit_title}</AppLink> : concept.name}
        {passed && ' (passed)'}</span>)}. You can still start here.</p>}
    {unit.suggested.length > 0 && <div>
      <p><strong>Suggested</strong></p>
      <ul>{unit.suggested.map(suggestion => <li key={suggestion.diagnosis}>
        Recurring in your games: {mistakeName(suggestion.name, suggestion.provisional)}, {suggestion.games} games
      </li>)}</ul>
      {unit.suggested.some(suggestion => suggestion.provisional) ? <ProvisionalNote /> : null}
      <AppLink path="/profile#recurring-pattern" onNavigate={onNavigate}>See your recurring patterns</AppLink>
    </div>}
  </>;
}

function PathOutline({ path, onNavigate }: { path: PathRead; onNavigate: Navigate }) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<unknown>();
  // Coming back from a unit or a checkpoint changes only the query, so the app keeps focus where it was.
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  async function save() {
    setError(undefined);
    setSaving(true);
    try { await savePackFile(path.pack_id); }
    catch (failure) { setError(failure); }
    finally { setSaving(false); }
  }
  return <>
    <header><h1 tabIndex={-1} ref={heading}>{path.title}</h1>
      <p>Read a short introduction, play a guided example, then try a checkpoint without hints. Start with any unit.</p>
      {checking(path.state) && <ProgressBar label="Checking positions with the engine" value={path.pages_checked} max={path.pages_total}
        valueText={`${path.pages_checked} of ${path.pages_total}`} />}
    </header>
    <ol className="foundations-units" aria-label="Units">{path.units.map(unit => <li key={unit.id} className="foundations-unit">
      <h2><AppLink path={foundationsUnitPath(unit.id)} onNavigate={onNavigate}>{unit.title}</AppLink></h2>
      <p><strong>{foundationsUnitState[unit.state]}</strong></p>
      <UnitNotes unit={unit} onNavigate={onNavigate} />
    </li>)}</ol>
    <section aria-label="Path file">
      <p role="status">{foundationsCheckState(path.state)}</p>
      {path.reason && <p>{path.reason}</p>}
      <Button disabled={saving} onClick={() => void save()}>{saving ? 'Saving the path file…' : 'Save the path file'}</Button>
      {error !== undefined && <ErrorNotice error={error} action="save the path file" />}
      <Rules>
        <p>Spot64 checks the positions before you can play them. Reading an introduction or practising an example does not count toward your checkpoint.</p>
        <p>Path version: {path.version}. Licence: {path.licence}.{path.attribution && ` ${path.attribution}.`}</p>
      </Rules>
    </section>
  </>;
}

function UnitOverview({ unit, packState, onNavigate, onOpenPuzzleLibrary }: {
  unit: UnitRead; packState: string; onNavigate: Navigate; onOpenPuzzleLibrary: OpenPuzzleLibrary;
}) {
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<unknown>();
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus(); }, []);
  async function start() {
    setError(undefined);
    setStarting(true);
    try {
      const attempt = await FoundationsApi.start(unit.id);
      onNavigate(foundationsAttemptPath(attempt.id));
    } catch (failure) { setError(failure); }
    finally { setStarting(false); }
  }
  return <>
    <header>
      <AppLink path={FOUNDATIONS_ROUTE} onNavigate={onNavigate}>Back to Foundations</AppLink>
      <h1 tabIndex={-1} ref={heading}>{unit.title}</h1>
      <UnitNotes unit={unit} onNavigate={onNavigate} />
    </header>
    <Panel title="Learn and practise">
      <ol className="foundations-pages">{unit.pages.map(page => <li key={page.id}>
        <span className="meta">{page.kind === 'prose' ? 'Introduction' : 'Guided example'}</span>
        {packState === 'verified' && canOpen(page) ? <AppLink path={foundationsUnitPath(unit.id, page.id)} onNavigate={onNavigate}>{page.title}</AppLink>
          : <span>{page.title}{!checking(packState) && ' (unavailable)'}</span>}
      </li>)}</ol>
      {checking(packState) && <LoadingLine>Checking the path before the pages can open…</LoadingLine>}
    </Panel>
    <Panel title="Checkpoint">
      <p><strong>{foundationsUnitState[unit.state]}</strong></p>
      {unit.state === 'passed' && unit.passed_version && <p>Passed on path version {unit.passed_version}.</p>}
      {unit.state !== 'checking' && unit.reason && <p>{unit.reason}</p>}
      <RetryDate date={unit.retry_from} />
      {unit.open_attempt ? <AppLink className="btn btn--primary" path={foundationsAttemptPath(unit.open_attempt)} onNavigate={onNavigate}>Resume checkpoint</AppLink>
        : unit.state === 'ready' ? <Button variant="primary" disabled={starting} onClick={() => void start()}>{starting ? 'Opening checkpoint…' : 'Start checkpoint'}</Button> : null}
      {error !== undefined && <ErrorNotice error={error} action="start the checkpoint" />}
      <Rules>
        <p>Find a move in each of {unit.checkpoint.positions} positions without hints. Get {unit.checkpoint.pass_mark} right to pass.
          {unit.checkpoint.review > 0 && ` ${unit.checkpoint.review} positions review earlier ideas.`}</p>
        <p>Your first move in each position counts. If you do not pass, you can try again later while there are unseen positions.</p>
      </Rules>
    </Panel>
    {(unit.state === 'waiting' || unit.state === 'used_up') && <FoundationsPractice unitId={unit.id} links={unit.practice} onNavigate={onNavigate} onOpenPuzzleLibrary={onOpenPuzzleLibrary} />}
  </>;
}

function UnitPage({ packId, packState, unit, pageId, onNavigate }: { packId: string; packState: string; unit: UnitRead; pageId: string; onNavigate: Navigate }) {
  const pages = unit.pages;
  const index = pages.findIndex(item => item.id === pageId);
  const page = pages[index];
  const kind = page && packState === 'verified' && canOpen(page) ? page.kind : undefined;
  const [content, setContent] = useState<{ kind: 'prose'; data: ProsePageRead } | { kind: 'lesson'; data: LessonRead }>();
  const [error, setError] = useState<unknown>();
  const [refresh, setRefresh] = useState(0);
  useEffect(() => {
    let current = true;
    async function load() {
      try {
        const result = kind === 'prose' ? { kind, data: await LessonPacksApi.page(packId, pageId) } as const
          : kind === 'lesson' ? { kind, data: await LessonPacksApi.lesson(packId, pageId) } as const : undefined;
        if (current) setContent(result);
      } catch (failure) { if (current) setError(failure); }
    }
    if (kind) void load();
    return () => { current = false; };
  }, [kind, packId, pageId, refresh]);

  const onClose = () => onNavigate(foundationsUnitPath(unit.id));
  const link = (item: UnitRead['pages'][number] | undefined): PackPageLink | null => item && canOpen(item)
    ? { title: item.title, open: () => onNavigate(foundationsUnitPath(unit.id, item.id)) } : null;
  const navigation = {
    onClose, previous: link(pages.slice(0, index).findLast(canOpen)), next: link(pages.slice(index + 1).find(canOpen)),
    linkTo: (id: string) => link(pages.find(item => item.id === id)),
  };
  return <>
    <header><h1>{unit.title}</h1></header>
    {!page ? <EmptyState title="Page not found" action={<Button onClick={onClose}>Back to the unit</Button>}>
      <p>Choose a page from the current unit.</p>
    </EmptyState>
      : !kind ? <>
        {checking(packState) ? <LoadingLine>Checking the path before this page can open…</LoadingLine>
          : <p>This page cannot open because its check did not finish successfully.</p>}
        <Button onClick={onClose}>Back to the unit</Button>
      </>
        : content?.kind === 'prose' ? <PackProsePage page={content.data} {...navigation} />
          : content?.kind === 'lesson' ? <PackLessonPlayer lesson={content.data} {...navigation} />
            : error !== undefined ? <>
              <div role="alert"><ErrorNotice error={error} action="open the unit page" /></div>
              <div className="study-next">
                <Button onClick={() => { setError(undefined); setRefresh(value => value + 1); }}>Try again</Button>
                <Button onClick={onClose}>Back to the unit</Button>
              </div>
            </>
              : <LoadingLine>Loading the unit page…</LoadingLine>}
  </>;
}
