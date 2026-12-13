import type { ReactNode } from 'react';
import { errorNotice } from './ErrorNotice';
import { useEffect, useMemo, useRef, useState } from 'react';
import { ApiRequestError, getStoredPlayerId } from '../api/client';
import { RepertoireApi } from '../api/repertoire';
import type { RepertoireAttemptInput, RepertoireRead } from '../api/types';
import { analysisEntries, analysisMoveLabel } from './analysisTree';
import { CoachBoard } from './CoachBoard';
import { Button, Panel } from './Primitives';
import { RepertoireDeviations } from './RepertoireDeviations';

const MAX_PGN_BYTES = 256 * 1024;
const MAX_TIMEOUT_MS = 2_147_483_647;

export function RepertoireStudy() {
  const [repertoires, setRepertoires] = useState<RepertoireRead[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [nodeId, setNodeId] = useState(0);
  const [pgn, setPgn] = useState('');
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [drilling, setDrilling] = useState(false);
  const [error, setError] = useState<ReactNode>('');
  const [status, setStatus] = useState('');
  const [retry, setRetry] = useState<RepertoireAttemptInput | null>(null);
  const pending = useRef(false);
  const mutationVersion = useRef(0);
  const [refreshRequested, setRefreshRequested] = useState(true);
  const writing = busy || retry !== null;
  const blocked = loading || writing;
  const nextDueAt = useMemo(() => {
    let earliest = Infinity;
    for (const { decisions } of repertoires) {
      for (const decision of decisions) {
        if (decision.due || decision.next_review_at === null) continue;
        const dueAt = Date.parse(decision.next_review_at);
        if (dueAt < earliest) earliest = dueAt;
      }
    }
    return earliest;
  }, [repertoires]);
  const selected = repertoires.find(item => item.id === selectedId);
  const node = selected?.tree.nodes[nodeId];
  const decision = selected?.decisions.find(item => item.node_id === nodeId);

  useEffect(() => {
    if (writing) return;
    let active = true;
    let refreshing = false;
    let refreshAtDeadline = false;
    let timer: number | undefined;
    const refresh = async () => {
      if (!active || refreshing || pending.current) return;
      refreshing = true;
      const version = mutationVersion.current;
      const request = RepertoireApi.list();
      const owner = getStoredPlayerId();
      const current = () => active && version === mutationVersion.current;
      try {
        const items = await request;
        if (current() && owner === getStoredPlayerId()) setRepertoires(items);
      } catch (caught) {
        if (current() && owner === getStoredPlayerId()) {
          setError(errorNotice(caught, 'load your repertoires'));
        }
      } finally {
        refreshing = false;
        if (current()) {
          setLoading(false);
          setRefreshRequested(false);
        }
        if (refreshAtDeadline && current()) {
          refreshAtDeadline = false;
          void refresh();
        }
      }
    };
    const onVisible = () => {
      if (document.visibilityState === 'visible') void refresh();
    };
    const armDueRefresh = () => {
      const wait = nextDueAt - Date.now();
      timer = window.setTimeout(() => {
        if (Date.now() < nextDueAt) {
          armDueRefresh();
        } else if (document.visibilityState === 'visible') {
          if (refreshing) refreshAtDeadline = true;
          else void refresh();
        }
      }, Math.min(MAX_TIMEOUT_MS, Math.max(0, wait)));
    };
    if (refreshRequested) void refresh();
    else if (Number.isFinite(nextDueAt)) armDueRefresh();
    document.addEventListener('visibilitychange', onVisible);
    return () => {
      active = false;
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisible);
    };
  }, [nextDueAt, refreshRequested, writing]);

  const select = (id: string, position = 0, drill = false) => {
    setSelectedId(id);
    setNodeId(position);
    setDrilling(drill);
    setStatus('');
    setError('');
  };

  const importPgn = async () => {
    if (pending.current) return;
    pending.current = true;
    mutationVersion.current++;
    setBusy(true);
    setError('');
    try {
      const imported = await RepertoireApi.importPgn(pgn);
      setRepertoires(items => [...items, ...imported]);
      select(imported[0].id);
      setStatus(`Added ${imported.length} ${imported.length === 1 ? 'repertoire' : 'repertoires'} with all ${imported.length === 1 ? 'its' : 'their'} lines.`);
      setPgn('');
    } catch (caught) {
      setError(errorNotice(caught, 'import the repertoire'));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  const submit = async (attempt: RepertoireAttemptInput) => {
    if (!selected || pending.current) return;
    pending.current = true;
    mutationVersion.current++;
    setBusy(true);
    setError('');
    setRetry(attempt);
    try {
      const result = await RepertoireApi.review(selected.id, attempt);
      setRepertoires(items => items.map(item => item.id === selected.id ? result.repertoire : item));
      setStatus(`${result.success ? 'That is one of your saved moves.' : 'Not one of your saved moves, so this position comes back sooner.'} Next practice ${new Date(result.next_review_at).toLocaleString()}.`);
      setRetry(null);
      setDrilling(false);
    } catch (caught) {
      // These responses reject this submission before any new review is
      // committed. Network and server errors may have lost a committed reply.
      if (caught instanceof ApiRequestError && [401, 403, 404, 409, 422].includes(caught.status)) {
        setRetry(null);
        setDrilling(false);
        if (caught.status === 404) {
          setRepertoires(items => items.filter(item => item.id !== selected.id));
          setSelectedId(null);
        }
        setRefreshRequested(true);
      }
      setError(errorNotice(caught, 'save this practice move'));
    } finally {
      pending.current = false;
      setBusy(false);
    }
  };

  const importForm = <Panel className="repertoire-import" aria-labelledby="repertoire-import-title">
    <h2 id="repertoire-import-title">Add a repertoire</h2>
    <p>Paste the lines you play as PGN, or choose a PGN file. Side lines (variations) are kept.</p>
    <label htmlFor="repertoire-pgn">Paste PGN</label>
    <textarea id="repertoire-pgn" value={pgn} onChange={event => setPgn(event.target.value)} maxLength={MAX_PGN_BYTES} disabled={blocked} />
    <label htmlFor="repertoire-file">Or choose a PGN file (up to 256 KB)</label>
    <input id="repertoire-file" type="file" accept=".pgn,text/plain,application/x-chess-pgn" disabled={blocked} onChange={event => {
      const file = event.target.files?.[0];
      if (!file) return;
      if (file.size > MAX_PGN_BYTES) { setError('The PGN file must be at most 256 KB.'); return; }
      void file.text().then(text => { setPgn(text); setError(''); }).catch(() => setError('Could not read the PGN file.'));
    }} />
    <Button variant={repertoires.length ? 'secondary' : 'primary'} disabled={blocked || !pgn.trim()} onClick={() => void importPgn()}>Add repertoire</Button>
  </Panel>;

  return <section className="repertoires-screen working-screen" aria-labelledby="repertoires-title" data-testid="repertoires">
    <header>
      <p className="eyebrow">Library</p>
      <h1 id="repertoires-title">Your repertoires</h1>
      <p>Save the openings you play, then practise them move by move. Spot64 checks your moves against your saved lines; there are no ratings or engine answers here.</p>
    </header>
    {loading && <p role="status">Loading your repertoires…</p>}
    {error && <p role="alert">{error}</p>}
    {!selected && status && <p role="status">{status}</p>}
    {!loading && !repertoires.length && <p>You have no repertoires yet. Add one below.</p>}
    {!!repertoires.length && <ul className="repertoire-list" aria-label="Saved repertoires">
      {repertoires.map(item => <li key={item.id}>
        <Button disabled={blocked} aria-pressed={selectedId === item.id} onClick={() => select(item.id)}>{item.title}</Button>
        <span> {practised(item)}</span>
      </li>)}
    </ul>}
    {selected && node && <section className="repertoire-study" aria-labelledby="repertoire-title">
      <h2 id="repertoire-title">{selected.title}</h2>
      <div className="board-workspace">
      <div className="board-workspace__board"><CoachBoard key={`${selected.id}:${nodeId}:${drilling}`} fen={node.fen}
        orientation={node.fen.split(' ')[1] === 'w' ? 'white' : 'black'} flippable
        disabled={!drilling || blocked} deferMoveToParent resetAfterAttempt
        testId="repertoire-board"
        onMove={uci => submit({ attempt_id: crypto.randomUUID(), node_id: nodeId, submitted_move: uci })} /></div>
      <Panel className="board-workspace__side working-controls" aria-label="Repertoire practice">
      <p>{node.fen.split(' ')[1] === 'w' ? 'White' : 'Black'} to move. {decision ? `${decision.reviewed ? 'Practised' : 'Not practised yet'} · ${decision.due ? 'Due now' : `Next practice ${new Date(decision.next_review_at!).toLocaleString()}`}` : 'End of this line: nothing to practise here.'}</p>
      {status && <p role="status">{status}</p>}
      {retry && !busy && <Button onClick={() => void submit(retry)}>Send the move again</Button>}
      {drilling ? <p>Play one of your saved moves. A different legal move counts as a miss, and the position comes back sooner.</p> : <Button variant="primary" disabled={blocked || !decision} onClick={() => { setDrilling(true); setStatus(''); }}>Practise this position</Button>}
      <Button disabled={blocked || !selected.due_decisions} onClick={() => {
        const due = selected.decisions.find(item => item.due);
        if (due) select(selected.id, due.node_id, true);
      }}>Practise next due</Button>
      <div className="working-actions" role="group" aria-label="Move through your lines">
        <Button disabled={blocked || node.parent === null} onClick={() => select(selected.id, 0)}>First position</Button>
        <Button disabled={blocked || node.parent === null} onClick={() => select(selected.id, node.parent!)}>Previous position</Button>
        <Button disabled={blocked || !node.children.length} onClick={() => select(selected.id, node.children[0])}>Next position</Button>
      </div>
      {!drilling && <ol className="repertoire-moves" aria-label="Your lines">
        {analysisEntries(selected.tree).map(({ id, depth }) => <li key={id} style={{ paddingInlineStart: `${Math.min(depth, 4) * 0.75}rem` }}>
          <Button disabled={blocked} aria-current={nodeId === id ? 'step' : undefined} onClick={() => select(selected.id, id)}>
            {depth ? 'Variation: ' : ''}{analysisMoveLabel(selected.tree, id)}
          </Button>
        </li>)}
      </ol>}
      </Panel>
      </div>
      <RepertoireDeviations key={selected.id} repertoireId={selected.id} blocked={blocked}
        practise={position => select(selected.id, position, true)} />
    </section>}
    {importForm}
  </section>;
}

/** "3 of 6 positions practised, 2 due now." Positions at the end of a line are not counted: there is nothing to play there. */
function practised(item: RepertoireRead): string {
  return `${item.reviewed_decisions} of ${item.total_decisions} ${item.total_decisions === 1 ? 'position' : 'positions'} practised, ${item.due_decisions} due now.`;
}
