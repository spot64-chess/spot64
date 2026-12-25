import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { Chess } from 'chess.js';
import { ApiClient, ApiRequestError, EngineUnavailableError, ensurePlayerAuthorization, getOrCreatePlayerId } from '../api/client';
import { DEFAULT_BOT_LEVEL } from '../api/opponent';
import type { PlaySessionRead, PositionExplanationClaim, SentenceEvidence, VariantName, Visualization } from '../api/types';
import { VARIANT_NAMES } from '../variants';
import { VariantAnalysisBoard } from './VariantAnalysisBoard';
import { OwnedGameReview } from './OwnedGameReview';
import { CoachBoard } from './CoachBoard';
import { PositionHealthPanel } from './PositionHealthPanel';
import { readHealthPanel } from '../healthPanel';
import { ANNOTATION_SYMBOLS, analysisMoveLabel, analysisReplay, annotateMove, commitAnalysisMoves, createAnalysisTree, deleteMove, exportAnalysisPgn, promoteVariation, type AnalysisTree } from './analysisTree';
import { loadAnalysis, saveAnalysis } from './analysisStorage';
import { AnalysisDesk } from './AnalysisDesk';
import { AnalysisKeyboard, useAnalysisControls } from './AnalysisKeyboard';
import { downloadGame } from './analysisFiles';
import { EnginePane } from './EnginePane';
import { EvaluationGraph } from './EvaluationGraph';
import { NotationFrame, NotationPane } from './NotationPane';
import { evaluationLabel, evaluationVerdict, finishedProbability, lineProbability } from './evaluation';
import { evaluationError, useEngine, type Evaluation } from './useEngine';
import { useLineKeys } from './useLineKeys';
import { Button, Dialog, Field, LoadingLine, Menu } from './Primitives';
import './WorkingScreens.css';
import './AnalysisScreen.css';

interface AnalysisScreenProps {
  gameId?: string;
  initialPly?: number;
  onPlayFromHere?: (session: PlaySessionRead, fen: string) => void;
  onGameDeleted?: (gameIds: string[]) => void;
}

/** Whether the annotation tools are open: closed until the player opens them, then remembered. */
const ANNOTATE_KEY = 'spot64-analysis-annotate';
function readAnnotateOpen(): boolean {
  try { return localStorage.getItem(ANNOTATE_KEY) === 'true'; } catch { return false; }
}
function saveAnnotateOpen(open: boolean): void {
  try { localStorage.setItem(ANNOTATE_KEY, String(open)); } catch { /* Refused storage keeps the choice for this visit only. */ }
}

async function startPlayFromPosition(fen: string): Promise<PlaySessionRead> {
  const playerId = await ensurePlayerAuthorization(getOrCreatePlayerId());
  const game = await ApiClient.createGame({
    pgn: `[FEN "${fen}"]\n[SetUp "1"]\n\n`,
    player_id: playerId,
    owner_color: fen.split(' ')[1] === 'b' ? 'black' : 'white',
  });
  return ApiClient.createPlaySession({
    player_id: playerId,
    game_id: game.id,
    opponent_config: { provider: 'stockfish', bot_level: DEFAULT_BOT_LEVEL },
  });
}

export function AnalysisScreen({ gameId, initialPly, onPlayFromHere, onGameDeleted }: AnalysisScreenProps) {
  return gameId
    ? <OwnedGameReview key={gameId} gameId={gameId} initialPly={initialPly} onPlayFromHere={onPlayFromHere} onGameDeleted={onGameDeleted} startPlayFromPosition={startPlayFromPosition} />
    : <FreeAnalysis onPlayFromHere={onPlayFromHere} />;
}

/**
 * Standard chess keeps the variation tree, and keeps it while a variant board
 * is open; a variant board takes its rules from the server and starts from the
 * variant's start position each time it is opened.
 */
function FreeAnalysis({ onPlayFromHere }: Pick<AnalysisScreenProps, 'onPlayFromHere'>) {
  const [variant, setVariant] = useState<VariantName>('chess');
  const [pending, setPending] = useState<VariantName>('chess');
  const [variantsOpen, setVariantsOpen] = useState(false);
  // Opening a board disables its button; focus goes to the board opened, not the page.
  const title = useRef<HTMLHeadingElement>(null);
  const boardHeading = useRef<HTMLHeadingElement>(null);
  const shown = useRef(variant);
  useEffect(() => {
    if (shown.current === variant) return;
    shown.current = variant;
    (variant === 'chess' ? title : boardHeading).current?.focus();
  }, [variant]);
  const openVariants = () => { setPending(variant); setVariantsOpen(true); };
  return <div className="analysis-screen working-screen">
    <FreeAnalysisBoard onPlayFromHere={onPlayFromHere} hidden={variant !== 'chess'} openVariants={openVariants} title={title} />
    {variant !== 'chess' && <>
      <header className="analysis-header">
        <div className="analysis-header__title"><h2 ref={boardHeading} tabIndex={-1}>{VARIANT_NAMES[variant]} board</h2></div>
        <Menu label="Analysis tools" actions={[{ label: 'Choose variant', onSelect: openVariants }]} />
      </header>
      <VariantAnalysisBoard key={variant} variant={variant} />
    </>}
    {variantsOpen && <Dialog open title="Choose variant" onClose={() => setVariantsOpen(false)}>
      <form className="analysis-tool-form" onSubmit={event => {
        event.preventDefault(); setVariantsOpen(false); setVariant(pending);
      }}>
        <label htmlFor="analysis-board-variant">Variant</label>
        <select id="analysis-board-variant" value={pending} onChange={event => setPending(event.target.value as VariantName)}>
          {(Object.keys(VARIANT_NAMES) as VariantName[]).map(name => <option key={name} value={name}>{VARIANT_NAMES[name]}</option>)}
        </select>
        <Button variant="primary" type="submit" disabled={pending === variant}>Open {VARIANT_NAMES[pending]} board</Button>
      </form>
    </Dialog>}
  </div>;
}

function FreeAnalysisBoard({ onPlayFromHere, hidden, openVariants, title }: Pick<AnalysisScreenProps, 'onPlayFromHere'> & {
  hidden: boolean;
  openVariants: () => void;
  title: React.RefObject<HTMLHeadingElement | null>;
}) {
  const fenField = useRef<HTMLInputElement>(null);
  const boardFrame = useRef<HTMLDivElement>(null);
  const revision = useRef(0);
  const loadGeneration = useRef(0);
  const [study, setStudy] = useState(() => {
    const restored = loadAnalysis();
    return { tree: restored?.tree ?? createAnalysisTree(), selected: restored?.selected ?? 0, revision: 0 };
  });
  const { tree, selected } = study;
  const fen = tree.nodes[selected].fen;
  const replay = useMemo(() => analysisReplay(tree, selected), [tree, selected]);
  const [status, setStatus] = useState<'loaded' | 'copied' | null>(null);
  const [tool, setTool] = useState<'position' | 'health' | 'keyboard' | null>(null);
  const [showGraph, setShowGraph] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  const [lineError, setLineError] = useState<ReactNode>(null);
  const [annotating, setAnnotating] = useState(readAnnotateOpen);
  const [fenInput, setFenInput] = useState(fen);
  const [preview, setPreview] = useState<{ revision: number; moves: string[]; claim?: PositionExplanationClaim; marks?: Visualization[]; sentence?: SentenceEvidence } | null>(null);
  useEffect(() => {
    if (hidden) setPreview(null);
  }, [hidden]);
  const engine = useEngine(fen, study.revision);
  const { evaluation } = engine;
  // White's chances of every position seen so far, for the graph. Positions not seen yet stay open.
  const [chances, setChances] = useState<Record<string, number | null>>({});
  const best = evaluation.state === 'ready' ? evaluation.lines[0] : undefined;
  const ended = useMemo(() => finishedProbability(fen), [fen]);
  useEffect(() => {
    if (best) setChances(known => ({ ...known, [fen]: lineProbability(best) }));
  }, [best, fen]);
  const shownLine = useMemo(() => {
    if (preview?.revision !== study.revision) return null;
    try {
      const line = commitAnalysisMoves(tree, selected, preview.moves);
      return analysisReplay(line.tree, line.selected);
    } catch { return null; }
  }, [preview, study.revision, tree, selected]);

  // Invalidate in the interaction itself, not just effect cleanup: A → B → A
  // must not allow the first A response to become current again.
  const selectPosition = (nextTree: AnalysisTree, next: number) => {
    revision.current += 1;
    loadGeneration.current += 1;
    setPreview(null);
    setStudy({ tree: nextTree, selected: next, revision: revision.current });
    setFenInput(nextTree.nodes[next].fen);
    setError(null);
    setLineError(null);
    setStatus(null);
  };
  // Symbols, comments and the order of variations change the sheet, not the position.
  const editTree = (change: (tree: AnalysisTree) => AnalysisTree) => setStudy(current => ({ ...current, tree: change(current.tree) }));
  useLineKeys(tree, selected, id => selectPosition(tree, id), !hidden && !loading && !shownLine, boardFrame);

  useEffect(() => () => {
    loadGeneration.current += 1;
  }, []);
  useEffect(() => { saveAnalysis(tree, selected); }, [tree, selected]);

  const handleMoves = (moves: string[]) => {
    const next = commitAnalysisMoves(tree, selected, moves);
    selectPosition(next.tree, next.selected);
  };

  const handleLoadFen = async () => {
    const generation = ++loadGeneration.current;
    let nextTree: AnalysisTree;
    try {
      nextTree = createAnalysisTree(fenInput);
    } catch {
      setError('Invalid FEN');
      setStatus(null);
      fenField.current?.focus();
      return;
    }
    const candidateFen = nextTree.nodes[0].fen;
    setError(null);
    setStatus(null);
    setTool(null);
    const accept = (result: Extract<Evaluation, { state: 'ready' | 'error' }>) => {
      selectPosition(nextTree, 0);
      engine.accept(revision.current, result);
      setStatus('loaded');
      setTool(null);
    };
    try {
      const playerId = await ensurePlayerAuthorization(getOrCreatePlayerId());
      if (loadGeneration.current !== generation) return;
      const result = await ApiClient.analyzePosition({ player_id: playerId, fen: candidateFen });
      if (loadGeneration.current !== generation) return;
      if (new Chess(result.fen).fen() !== candidateFen) throw new Error('Engine returned a different position. Try loading the FEN again.');
      accept({ state: 'ready', lines: result.lines });
    } catch (caught) {
      if (loadGeneration.current !== generation) return;
      // The endpoint validates the position before any pool/search 503.
      if (caught instanceof EngineUnavailableError) {
        accept(evaluationError(caught, false));
      } else if (caught instanceof ApiRequestError && caught.status === 503) {
        // A busy engine: load the position and let the board ask the engine again, as after a move.
        selectPosition(nextTree, 0);
        setStatus('loaded');
        setTool(null);
      } else {
        setStatus(null);
        setError(caught instanceof ApiRequestError && caught.status === 422
          ? errorNotice(caught, 'check this FEN', 'Invalid FEN.')
          : errorNotice(caught, 'check this FEN'));
        setTool('position');
      }
    }
  };

  const playFromHere = async () => {
    if (!onPlayFromHere) return;
    loadGeneration.current += 1;
    setLoading(true);
    setError(null);
    try {
      onPlayFromHere(await startPlayFromPosition(fen), fen);
    } catch (caught) {
      setError(errorNotice(caught, 'start the game'));
    } finally { setLoading(false); }
  };

  const controls = useAnalysisControls(() => { setPreview(null); engine.toggle(); }, hidden);
  const openTool = (next: typeof tool) => { setError(null); setTool(next); };
  const node = tree.nodes[selected];
  const board = shownLine ?? replay;
  const probability = ended ?? (best ? lineProbability(best) : chances[fen] ?? null);
  const score = ended === null ? best ? evaluationLabel(best) : null : ended === 1 ? '1-0' : ended === 0 ? '0-1' : '½-½';
  const points = replay.path.map(id => ({
    id, label: analysisMoveLabel(tree, id), probability: finishedProbability(tree.nodes[id].fen) ?? chances[tree.nodes[id].fen] ?? null,
  }));
  const canGraph = points.filter(point => point.probability !== null).length > 1;
  // `display: contents` keeps the board's parts direct children of the screen's grid.
  return <div data-testid="standard-analysis" style={{ display: hidden ? 'none' : 'contents' }}>
    <header className="analysis-header">
      <div className="analysis-header__title"><h2 ref={title} tabIndex={-1}>Analysis board</h2></div>
      <Menu label="Analysis tools" actions={[
        { label: 'Load position', onSelect: () => openTool('position') },
        { label: 'Copy position (FEN)', onSelect: () => {
          void navigator.clipboard.writeText(fen).then(() => setStatus('copied'))
            .catch(cause => setError(errorNotice(cause, 'copy this position')));
        } },
        { label: 'Download game (PGN)', onSelect: () => downloadGame(exportAnalysisPgn(tree)) },
        { label: 'Choose variant', onSelect: openVariants },
        ...(readHealthPanel() ? [{ label: 'Position health', onSelect: () => openTool('health') }] : []),
        { label: 'Play from here', disabled: loading || !onPlayFromHere, onSelect: () => void playFromHere() },
        { label: showGraph ? 'Hide win graph' : 'Show win graph', disabled: !canGraph && !showGraph, onSelect: () => setShowGraph(show => !show) },
        { label: 'Keyboard', onSelect: () => openTool('keyboard') },
      ]} />
    </header>
    {(lineError || (error && tool !== 'position')) && <div className="analysis-tool-error" role="alert">{lineError || error}</div>}
    <AnalysisDesk chromeTitle="Analysis board" hidden={hidden} probability={probability} score={score} panesLabel="Analysis controls"
      desk={controls.desk} flipped={controls.flipped} onFlip={controls.flip}
      replayLabel="Replay navigation" tree={tree} selected={selected} onSelect={id => selectPosition(tree, id)}
      board={bar => <CoachBoard controls={bar} flipped={controls.flipped} editableReplay fen={tree.nodes[0].fen} pgn={board.pgn} preview={shownLine !== null}
        selectedPly={board.selectedPly} onSelectedPlyChange={ply => selectPosition(tree, replay.path[ply])}
        positionLabel={selected === 0 ? 'Start position.' : `After ${analysisMoveLabel(tree, selected)}.`}
        verdict={ended === null && best ? evaluationVerdict(best) : null}
        visualizations={shownLine ? preview?.marks : undefined}
        onMove={uci => handleMoves([uci])} disabled={loading} testId="free-analysis-board" frameRef={boardFrame} />}
      panes={<>
        <EnginePane engine={engine} fen={fen} selectedClaim={preview?.claim} pinnedSentence={preview?.sentence} board={boardFrame}
          onPreview={(moves, claim, marks, sentence) => setPreview(moves && { revision: study.revision, moves, claim, marks, sentence })}
          onPlay={moves => {
            if (study.revision !== revision.current) return;
            try { handleMoves(moves); }
            catch { setLineError('The engine line is not legal in this position. Retry analysis.'); }
          }} />
        <section className="analysis-notation" aria-label="Variation tree">
          <h3 className="visually-hidden">Variations</h3>
          <NotationFrame fen={fen} foot={<details className="analysis-annotate" open={annotating}
            onToggle={event => { const open = event.currentTarget.open; setAnnotating(open); saveAnnotateOpen(open); }}>
            <summary>Annotate</summary>
            <div className="notation-tools">
              <div className="notation-symbols" role="group" aria-label="Annotation symbol">
                {ANNOTATION_SYMBOLS.map(([symbol, name]) => <Button iconOnly key={symbol} type="button" data-symbol={symbol} aria-label={name} title={name}
                  aria-pressed={node.symbol === symbol} disabled={selected === 0}
                  onClick={() => editTree(current => annotateMove(current, selected, { symbol: node.symbol === symbol ? undefined : symbol }))}>{symbol}</Button>)}
              </div>
              <Button type="button" disabled={promoteVariation(tree, selected) === tree} title="Make this variation the main line"
                onClick={() => editTree(current => promoteVariation(current, selected))}>Promote</Button>
              <Button type="button" disabled={selected === 0} title="Delete this move and the moves after it"
                onClick={() => { const cut = deleteMove(tree, selected); selectPosition(cut.tree, cut.selected); }}>Delete</Button>
              <input type="text" aria-label="Comment on this move" placeholder={selected === 0 ? 'Select a move to add a comment' : `Comment on ${node.san}`}
                disabled={selected === 0} value={node.comment ?? ''} autoComplete="off"
                onChange={event => { const comment = event.target.value; editTree(current => annotateMove(current, selected, { comment: comment || undefined })); }} />
            </div>
          </details>}>
            <NotationPane tree={tree} selected={selected} onSelect={id => selectPosition(tree, id)} initial aria-label="Retained variations" />
          </NotationFrame>
        </section>
        {showGraph && canGraph && <EvaluationGraph title="White win probability" testId="analysis-graph-ply"
          selected={selected} onSelect={id => selectPosition(tree, id)} points={points} />}
      </>} />
    {tool === 'health' && <Dialog open title="Position health" onClose={() => openTool(null)}>
      <PositionHealthPanel summary fen={fen} previousFen={node.parent === null ? null : tree.nodes[node.parent].fen} />
    </Dialog>}
    {tool === 'keyboard' && <AnalysisKeyboard onClose={() => openTool(null)} enabled={controls.enabled} onChange={controls.change} />}
    {tool === 'position' && <Dialog open title="Load position" onClose={() => {
      loadGeneration.current += 1; setLoading(false); openTool(null);
    }} description="Loading a position replaces these moves.">
      <form className="analysis-tool-form" onSubmit={event => { event.preventDefault(); void handleLoadFen(); }}>
        <Field ref={fenField} autoFocus label="FEN" id="analysis-fen" type="text" value={fenInput} onChange={event => setFenInput(event.target.value)} placeholder="Paste FEN here" />
        {error && <div role="alert">{error}</div>}
        <Button variant="primary" type="submit" disabled={loading}>Load FEN</Button>
        {loading && <LoadingLine>Loading position…</LoadingLine>}
      </form>
    </Dialog>}
    <p role="status" className="visually-hidden">
      {status === 'loaded' ? `New position. ${fen.split(' ')[1] === 'w' ? 'White' : 'Black'} to move.` : status === 'copied' ? 'Position copied.' : null}
    </p>
  </div>;
}
