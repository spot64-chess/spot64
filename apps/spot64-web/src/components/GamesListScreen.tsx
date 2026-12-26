import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useCallback, useEffect, useMemo, useRef, useState, type KeyboardEvent, type MouseEvent } from 'react';
import { ApiClient, ensurePlayerAuthorization, getOrCreatePlayerId } from '../api/client';
import type { PlayerGameRead } from '../api/types';
import { resultText } from './gameLabel';
import { filterRows, gameRow, NO_FILTER, sortRows, type GameColumn, type GameFilter, type GameOrder, type GameRow } from './gameTable';
import { variantLabel } from '../variants';
import { Button, EmptyState, LoadingLine } from './Primitives';
import { GameDeletionDialog } from './GameDeletionDialog';
import { Key } from './useShortcuts';
import { AppLink } from './AppLink';
import './Study.css';
import './GamesTable.css';

const DEFAULT_ORDER: GameOrder = { column: 'number', descending: false };
/** Rows on the page at one time. The table stays fast with thousands of games. */
const CHUNK = 200;
const OUTCOMES = { won: 'You won', lost: 'You lost', drawn: 'You drew', open: 'Unfinished' } as const;

function Row({ row, variants, selected, onSelect, onOpen }: { row: GameRow; variants: boolean; selected: boolean; onSelect: () => void; onOpen: () => void }) {
  const { game, outcome } = row;
  // The whole row opens the game. A click handler, not a stretched button: some
  // engines (WebKitGTK in the Linux app) do not position inside a table row, so
  // an overlay there covered the whole page with the last row's button.
  const openRow = (event: MouseEvent<HTMLTableRowElement>) => {
    if (!(event.target as Element).closest('button, input, .games-table__select')) onOpen();
  };
  return <tr role="row" onClick={openRow}>
    <td role="cell" className="games-table__select"><input type="checkbox" aria-label={`Select game ${row.number}: ${row.white} vs ${row.black}`} checked={selected} onChange={onSelect} /></td>
    <td role="cell" className="games-table__number">{row.number}</td>
    <td role="cell" className="games-table__date">{row.day || <span aria-label="Unknown date">–</span>}</td>
    <td role="cell" className="games-table__white">
      <Button type="button" aria-label={`${row.white} vs ${row.black}`} onClick={onOpen}>{row.white}</Button>
    </td>
    <td role="cell" className="games-table__result"><span data-outcome={outcome}>
      {game.result === '*' ? '–' : resultText(game.result)}
      {outcome ? <span className="visually-hidden"> {OUTCOMES[outcome].toLowerCase()}</span> : null}
    </span></td>
    <td role="cell" className="games-table__black">{row.black}</td>
    {variants ? <td role="cell" className="games-table__variant">{variantLabel(game.variant)}</td> : null}
    <td role="cell" className="games-table__lessons" data-found={game.diagnosis_count > 0 || undefined}>{row.lessons}</td>
  </tr>;
}

function deletionDescription(rows: GameRow[]): string {
  if (rows.length === 1) return `${rows[0].white} vs ${rows[0].black}${rows[0].day ? ` · ${rows[0].day}` : ''}`;
  const dates = sortRows(rows, { column: 'date', descending: false }).filter(row => row.day);
  const first = dates[0]?.day;
  const last = dates.at(-1)?.day;
  const unknown = rows.length - dates.length;
  const range = first ? `Dates: ${first === last ? first : `${first} to ${last}`}.` : 'Dates unavailable.';
  return `${rows.length} games selected. ${range}${first && unknown ? ` Date unavailable for ${unknown} of them.` : ''}`;
}

interface GamesListScreenProps {
  onOpenGame: (gameId: string) => void;
  onAnalysePosition?: () => void;
  onImportGames: () => void;
  onPlay?: () => void;
  onGamesDeleted?: (gameIds: string[]) => void;
}

export function GamesListScreen({ onOpenGame, onAnalysePosition, onImportGames, onPlay, onGamesDeleted }: GamesListScreenProps) {
  const [games, setGames] = useState<PlayerGameRead[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [loading, setLoading] = useState(true);
  const [order, setOrder] = useState(DEFAULT_ORDER);
  const [filter, setFilter] = useState<GameFilter>(NO_FILTER);
  const [limit, setLimit] = useState(CHUNK);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [deleting, setDeleting] = useState<GameRow[] | null>(null);
  const [deletedCount, setDeletedCount] = useState(0);
  const search = useRef<HTMLInputElement>(null);
  const body = useRef<HTMLTableSectionElement>(null);
  const alive = useRef(true);
  const playerId = getOrCreatePlayerId();

  const loadGames = useCallback(async (cursor?: string): Promise<void> => {
    setLoading(true); setError(null);
    try {
      const owner = await ensurePlayerAuthorization(getOrCreatePlayerId());
      const page = cursor === undefined
        ? await ApiClient.getPlayerGames(owner)
        : await ApiClient.getPlayerGames(owner, cursor);
      if (!alive.current) return;
      setGames(current => cursor ? [...current, ...page.items] : page.items);
      setNextCursor(page.next_cursor);
    } catch (caught) {
      if (alive.current) setError(errorNotice(caught, 'load your games'));
    } finally {
      if (alive.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    alive.current = true;
    void loadGames();
    return () => { alive.current = false; };
  }, [loadGames]);

  const filtered = filter.text.trim() !== '' || filter.result !== 'all' || filter.lessons !== 'all' || filter.variant !== 'all';
  // An order or a filter speaks for every game, so it needs every page.
  const needsAll = filtered || order.column !== 'number' || order.descending;
  useEffect(() => {
    if (needsAll && nextCursor && !loading && !error) void loadGames(nextCursor);
  }, [needsAll, nextCursor, loading, error, loadGames]);

  useEffect(() => {
    const focusSearch = (event: globalThis.KeyboardEvent) => {
      if (event.key !== '/' || event.ctrlKey || event.metaKey || event.altKey || event.defaultPrevented) return;
      if (event.target instanceof Element && event.target.closest('input, select, textarea, dialog[open]')) return;
      if (!search.current) return;
      event.preventDefault();
      search.current.focus();
    };
    document.addEventListener('keydown', focusSearch);
    return () => document.removeEventListener('keydown', focusSearch);
  }, []);

  const rows = useMemo(() => games.map((game, index) => gameRow(game, index, playerId)), [games, playerId]);
  const shown = useMemo(() => sortRows(filterRows(rows, filter), order), [rows, filter, order]);
  const visible = shown.slice(0, limit);
  const selectable = filtered ? shown : visible;
  const allSelected = selectable.length > 0 && selectable.every(row => selected.has(row.game.id));
  const toggle = (id: string) => setSelected(current => {
    const next = new Set(current);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const selectAll = () => setSelected(current => {
    const next = new Set(current);
    selectable.forEach(row => { if (allSelected) next.delete(row.game.id); else next.add(row.game.id); });
    return next;
  });
  const finishDeletion = (ids: string[]) => {
    onGamesDeleted?.(ids);
    if (!alive.current) return;
    const removed = new Set(ids);
    setGames(current => current.filter(game => !removed.has(game.id)));
    setSelected(current => new Set([...current].filter(id => !removed.has(id))));
    setNextCursor(null);
    setDeleting(null);
    setDeletedCount(ids.length);
    void loadGames();
  };
  const variants = useMemo(() => [...new Set(games.map(game => game.variant))], [games]);
  const manyVariants = variants.length > 1;
  const outcomes = (['won', 'lost', 'drawn'] as const).filter(outcome => rows.some(row => row.outcome === outcome));

  const change = (next: Partial<GameFilter>) => { setSelected(new Set()); setFilter(current => ({ ...current, ...next })); setLimit(CHUNK); };
  const sort = (column: GameColumn) => {
    setLimit(CHUNK);
    setSelected(new Set());
    setOrder(current => current.column === column ? { column, descending: !current.descending }
      : { column, descending: column === 'date' || column === 'lessons' });
  };
  const buttons = () => [...body.current?.querySelectorAll<HTMLButtonElement>('button') ?? []];
  const move = (event: KeyboardEvent<HTMLTableSectionElement>) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
    const all = buttons();
    const at = all.indexOf(document.activeElement as HTMLButtonElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, PageDown: at + 10, PageUp: at - 10, Home: 0, End: all.length - 1 }[event.key];
    if (at < 0 || to === undefined) return;
    event.preventDefault();
    if (to < 0 && event.key === 'ArrowUp') search.current?.focus();
    else all[Math.max(0, Math.min(all.length - 1, to))].focus();
  };

  const header = (column: GameColumn, label: string) => <th role="columnheader" scope="col" className={`games-table__${column}`}
    aria-sort={order.column === column ? order.descending ? 'descending' : 'ascending' : undefined}>
    <Button type="button" onClick={() => sort(column)}>{label}<span className="games-table__arrow" aria-hidden="true">{order.column !== column ? '' : order.descending ? '▼' : '▲'}</span></Button>
  </th>;
  const count = filtered ? `${shown.length} of ${games.length}${nextCursor ? '+' : ''} games`
    : `${games.length}${nextCursor ? '+' : ''} ${games.length === 1 && !nextCursor ? 'game' : 'games'}`;

  return (
    <section className="working-screen games-screen" data-testid="games-list-screen">
      <header className="games-heading">
        <h1>Your games</h1>
        <div>
          <AppLink className="btn" path="/analysis" onNavigate={onAnalysePosition}>Analyse a position</AppLink>
          <AppLink className="btn" path="/import" onNavigate={onImportGames}>Import games</AppLink>
        </div>
      </header>
      {loading && games.length === 0 && <LoadingLine>Loading games…</LoadingLine>}
      {error && <div className="error" role="alert"><p>{error}</p>{games.length > 0 && nextCursor ? <Button onClick={() => void loadGames(nextCursor)}>Retry</Button> : null}</div>}
      {!loading && !error && games.length === 0 && (
        <EmptyState title="No games yet" action={<AppLink className="btn btn--primary" path="/play" onNavigate={onPlay}>Play a game</AppLink>}>
          <p>Play a game, or import one, to review your moves.</p>
        </EmptyState>
      )}
      {games.length > 0 && <>
        <div className="games-tools" role="search" aria-label="Find games">
          <label className="games-tools__search"><span>Find <Key>/</Key></span>
            <input ref={search} type="search" value={filter.text} placeholder="Player, year or month" autoComplete="off" spellCheck={false}
              aria-keyshortcuts="/" onChange={event => change({ text: event.target.value })}
              onKeyDown={event => {
                if (event.key === 'Escape' && filter.text) { event.preventDefault(); change({ text: '' }); }
                if (event.key === 'ArrowDown' || event.key === 'Enter') { event.preventDefault(); buttons()[0]?.focus(); }
              }} /></label>
          <label><span>Result</span><select value={filter.result} onChange={event => change({ result: event.target.value })}>
            <option value="all">All results</option>
            {outcomes.map(outcome => <option key={outcome} value={outcome}>{OUTCOMES[outcome]}</option>)}
            <option value="1-0">1–0</option><option value="0-1">0–1</option><option value="1/2-1/2">½–½</option><option value="*">Unfinished</option>
          </select></label>
          <label><span>Lessons</span><select value={filter.lessons} onChange={event => change({ lessons: event.target.value as GameFilter['lessons'] })}>
            <option value="all">All games</option><option value="with">With lessons</option><option value="without">No lessons yet</option>
            {manyVariants ? <option value="unanalysed">Not analysed</option> : null}
          </select></label>
          {manyVariants ? <label><span>Variant</span><select value={filter.variant} onChange={event => change({ variant: event.target.value })}>
            <option value="all">All variants</option>
            {variants.map(variant => <option key={variant} value={variant}>{variantLabel(variant)}</option>)}
          </select></label> : null}
          {needsAll ? <Button onClick={() => { setSelected(new Set()); setFilter(NO_FILTER); setOrder(DEFAULT_ORDER); setLimit(CHUNK); }}>Clear</Button> : null}
          <p role="status" className="games-tools__count">{count}</p>
        </div>
        <div className="games-selection">
          <Button disabled={selectable.length === 0 || (filtered && (loading || nextCursor !== null))} onClick={selectAll}>
            {allSelected ? 'Deselect' : 'Select'} all {filtered ? 'filtered games' : 'shown games'}
          </Button>
          <Button disabled={selected.size === 0 || loading || (needsAll && !error && nextCursor !== null)} onClick={() => setDeleting(rows.filter(row => selected.has(row.game.id)))}>
            Delete selected games{selected.size ? ` (${selected.size})` : ''}…
          </Button>
          <span>{selected.size} selected</span>
        </div>
        <div className="games-sheet">
          <table role="table" className="games-table" aria-label="Your games">
            <thead role="rowgroup"><tr role="row">
              <th role="columnheader" scope="col" className="games-table__select"><span className="visually-hidden">Select games</span></th>
              {header('number', 'No.')}{header('date', 'Date')}{header('white', 'White')}{header('result', 'Result')}{header('black', 'Black')}
              {manyVariants ? header('variant', 'Variant') : null}{header('lessons', 'Lessons')}
            </tr></thead>
            <tbody role="rowgroup" ref={body} onKeyDown={move}>{visible.map(row =>
              <Row key={row.game.id} row={row} variants={manyVariants} selected={selected.has(row.game.id)} onSelect={() => toggle(row.game.id)} onOpen={() => onOpenGame(row.game.id)} />)}</tbody>
          </table>
          {shown.length > 0 ? null : loading ? <LoadingLine>Searching all games…</LoadingLine> : <p className="games-sheet__none">No game matches these filters.</p>}
        </div>
        {shown.length > limit ? <Button onClick={() => setLimit(value => value + CHUNK)}>Show {Math.min(CHUNK, shown.length - limit)} more of {shown.length}</Button>
          : nextCursor && !needsAll ? <Button disabled={loading} onClick={() => { setLimit(value => value + CHUNK); void loadGames(nextCursor); }}>Load more games</Button> : null}
        {loading && <LoadingLine>Loading more games…</LoadingLine>}
      </>}
      {deletedCount > 0 ? <p role="status">{deletedCount} {deletedCount === 1 ? 'game' : 'games'} deleted.</p> : null}
      {deleting ? <GameDeletionDialog
        title={deleting.length === 1 ? 'Delete game?' : `Delete ${deleting.length} games?`}
        description={deletionDescription(deleting)}
        onDelete={() => ApiClient.deleteGames(deleting.map(row => row.game.id))}
        onDeleted={result => finishDeletion(result.deleted_game_ids)}
        onClose={() => setDeleting(null)}
      /> : null}
    </section>
  );
}
