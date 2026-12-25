import { useLineKeys } from './useLineKeys';
import { Button } from './Primitives';
import { Icon } from './Icon';
import { useCallback, useEffect, useId, useMemo, useRef, useState, type ReactNode, type RefObject } from 'react';
import { Chess, type Move } from 'chess.js';
import { Chessground } from 'chessground';
import type { Api } from 'chessground/api';
import type { Key } from 'chessground/types';
import type { Visualization } from '../api/types';
import { BoardVisualizations, VisualizationDescriptions } from './BoardVisualizations';
import { DRAWN_COMMANDS } from './boardCommands';
import { LinePlayback } from './LinePlayback';
import { resolveMove } from './moveEntry';
import { playBoardSound, playMoveSound } from '../boardSounds';

import 'chessground/assets/chessground.base.css';
import './Board.css';
import { useBoardFit } from './useBoardFit';
import '../pieces.css';
import { boardAnimation, boardDrawing } from '../boardAppearance';
import { PromotionPicker } from './PromotionPicker';
import { commitAnalysisMoves, createAnalysisTree } from './analysisTree';
import { ReplayRail } from './ReplayRail';

type Promotion = 'q' | 'r' | 'b' | 'n';
const PROMOTIONS: readonly Promotion[] = ['q', 'n', 'r', 'b'];
const EMPTY_VISUALIZATIONS: Visualization[] = [];
interface CoachBoardProps {
  fen: string;
  pgn?: string;
  orientation?: 'white' | 'black';
  flippable?: boolean;
  premoveColor?: 'white' | 'black';
  gameEnded?: boolean;
  disabled?: boolean;
  preview?: boolean;
  /** What the previewed position is, for the status line. */
  previewLabel?: string;
  resetAfterAttempt?: boolean;
  /** Protected Play intents: leave the position unchanged until the parent commits it. */
  deferMoveToParent?: boolean;
  onMove?: (uci: string) => void | Promise<void>;
  /** Browse an otherwise editable PGN without changing the current position. */
  browseLine?: boolean;
  /** A live Play position updated by a move, not by reading a game. */
  liveMove?: boolean;
  selectedPly?: number;
  /** With `selectedPly` and without `controls`, the board shows its own replay bar. */
  onSelectedPlyChange?: (ply: number) => void;
  /** Free analysis only: controlled replay remains read-only unless explicitly enabled. */
  editableReplay?: boolean;
  /** False when the screen shows the moves itself. */
  showMoves?: boolean;
  testId?: string;
  visualizations?: Visualization[];
  /** A bar right under the board, such as the replay controls. */
  controls?: ReactNode;
  /** Screen-specific controls in the board help. */
  help?: ReactNode;
  /** Set when the screen's own bar turns the board. */
  flipped?: boolean;
  /** The displayed move in a controlled replay. */
  positionLabel?: string;
  /** A sentence after the turn, such as the engine's verdict on the position shown. */
  verdict?: string | null;
  /** The move that led to `fen` (UCI), marked when the board has no history of its own, such as a puzzle's setup move. */
  lastMove?: string;
  /** Replaces the turn sentence when the board shows something other than the position to play. */
  statusLabel?: string;
  /** Receives the board's frame, so an example beside the board can bring it into view. */
  frameRef?: RefObject<HTMLDivElement | null>;
}

function position(fen: string, pgn?: string): Chess {
  const chess = new Chess(fen);
  if (pgn) chess.loadPgn(pgn);
  return chess;
}

export function CoachBoard({ fen, pgn, orientation = 'white', disabled = false, preview = false, previewLabel = 'Line preview.',
  resetAfterAttempt = false, deferMoveToParent = false, onMove, browseLine = false, liveMove = false, selectedPly: controlledPly, onSelectedPlyChange, editableReplay = false, flippable = false, premoveColor, gameEnded = false, showMoves = true,
  testId = 'coach-board', visualizations = EMPTY_VISUALIZATIONS, controls, help, flipped: turned, positionLabel, verdict, lastMove, statusLabel, frameRef }: CoachBoardProps) {
  const ownFrame = useRef<HTMLDivElement>(null);
  const frame = frameRef ?? ownFrame;
  const [ownFlipped, setFlipped] = useState(false);
  const flipped = turned ?? ownFlipped;
  const [helpOpen, setHelpOpen] = useState(false);
  const [entryOpen, setEntryOpen] = useState(false);
  const viewOrientation = flipped ? orientation === 'white' ? 'black' : 'white' : orientation;
  const [premove, setPremove] = useState<string | null>(null);
  const premoveSource = useRef<{ initialFen: string; history: Move[] } | null>(null);
  const element = useRef<HTMLDivElement>(null);
  const board = useRef<Api | null>(null);
  const entry = useRef<HTMLInputElement>(null);
  const promotionOrigin = useRef<HTMLElement | null>(null);
  const entryButton = useRef<HTMLButtonElement>(null);
  const entryId = useId();
  const [moveText, setMoveText] = useState('');
  const [entryError, setEntryError] = useState('');
  const [pendingPromotion, setPendingPromotion] = useState<{ from: Key; to: Key } | null>(null);
  const [animation, setAnimation] = useState<{ line: number; fen: string; step: number; marks: Visualization[] } | null>(null);
  const [browsed, setBrowsed] = useState<{ pgn: string | undefined; ply: number }>();
  const hasControlledPly = controlledPly !== undefined;
  const line = useMemo(() => {
    if (!hasControlledPly && !browseLine) return null;
    const game = position(fen, pgn);
    const moves = game.history({ verbose: true });
    return { moves, initialFen: moves[0]?.before ?? game.fen() };
  }, [fen, pgn, hasControlledPly, browseLine]);
  const selectedPly = controlledPly ?? (browseLine && browsed && browsed.pgn === pgn && browsed.ply < (line?.moves.length ?? 0) ? browsed.ply : undefined);
  const controlled = selectedPly !== undefined;
  const replay = controlled ? line : null;
  const selectPly = onSelectedPlyChange ?? (browseLine ? (ply: number) => setBrowsed(ply === line?.moves.length ? undefined : { pgn, ply }) : undefined);
  // In a line without variations, a move's id is its ply.
  const ownRail = browseLine || (hasControlledPly && onSelectedPlyChange !== undefined && controls === undefined);
  const lineTree = useMemo(() => ownRail && line
    ? commitAnalysisMoves(createAnalysisTree(line.initialFen), 0, line.moves.map(move => `${move.from}${move.to}${move.promotion ?? ''}`)).tree : null, [ownRail, line]);
  useLineKeys(line?.moves.length ?? null, selectedPly ?? line?.moves.length ?? 0, selectPly,
    !!line && !editableReplay && !preview && animation === null && pendingPromotion === null, frame);
  const selectedPosition = useMemo(() => {
    if (!replay) return null;
    const game = new Chess(replay.initialFen);
    const ply = Math.max(0, Math.min(selectedPly ?? 0, replay.moves.length));
    for (let index = 0; index < ply; index++) game.move(replay.moves[index]);
    return game;
  }, [replay, selectedPly]);
  const selectedFen = selectedPosition?.fen();
  const [initialPosition] = useState(() => position(fen, pgn));
  const chess = useRef(initialPosition);
  const latest = useRef({ fen, pgn, orientation: viewOrientation, disabled, preview, resetAfterAttempt, deferMoveToParent, onMove, selectedPly, replay, editableReplay, premoveColor, lastMove });
  latest.current = { fen, pgn, orientation: viewOrientation, disabled, preview, resetAfterAttempt, deferMoveToParent, onMove, selectedPly, replay, editableReplay, premoveColor, lastMove };
  const moving = useRef(false);
  const promotion = useRef<{ from: Key; to: Key } | null>(null);
  const [moves, setMoves] = useState<Move[]>(() => chess.current.history({ verbose: true }));
  const committedHistory = useRef(moves);
  const committedFen = useRef(initialPosition.fen());
  const [announcement, setAnnouncement] = useState('');
  const announcedFen = useRef('');
  const ended = useRef(gameEnded);
  const submittedMove = useRef<Move | null>(null);
  const [ready, setReady] = useState(false);
  const animationFen = animation?.fen;
  const animationRef = useRef<string | undefined>(undefined);
  animationRef.current = animationFen;

  const drawnFen = useRef<string | undefined>(undefined);
  const draw = useCallback(() => {
    const game = chess.current;
    const replay = latest.current.replay;
    const history = replay?.moves ?? game.history({ verbose: true });
    const last = replay ? history[(latest.current.selectedPly ?? 0) - 1] : history.at(-1);
    const blocked = latest.current.disabled || latest.current.preview || latest.current.onMove === undefined || (replay !== null && !latest.current.editableReplay)
      || moving.current || promotion.current !== null || animationRef.current !== undefined;
    const dests = new Map<Key, Key[]>();
    if (!blocked) {
      for (const move of game.moves({ verbose: true })) {
        const from = move.from as Key;
        const destinations = dests.get(from) ?? [];
        if (!destinations.includes(move.to as Key)) destinations.push(move.to as Key);
        dests.set(from, destinations);
      }
    }
    const color = game.turn() === 'w' ? 'white' : 'black';
    const pending = promotion.current;
    const canPremove = !!latest.current.premoveColor && !latest.current.preview && !replay && navigator.onLine
      && promotion.current === null && animationRef.current === undefined;
    const waitingForOpponent = canPremove && color !== latest.current.premoveColor;
    const renderedFen = animationRef.current ?? game.fen();
    const shapes = drawnFen.current === renderedFen ? board.current?.state?.drawable.shapes : undefined;
    drawnFen.current = renderedFen;
    board.current?.set({
      fen: renderedFen, orientation: latest.current.orientation, turnColor: color,
      check: animationRef.current === undefined && game.isCheck(),
      // An example line marks its own moves; the game's last move would point at the wrong squares.
      lastMove: animationRef.current !== undefined ? [] : pending ? [pending.from, pending.to] : last ? [last.from as Key, last.to as Key]
        : !replay && latest.current.lastMove ? [latest.current.lastMove.slice(0, 2) as Key, latest.current.lastMove.slice(2, 4) as Key] : [],
      movable: { color: waitingForOpponent ? latest.current.premoveColor : blocked ? undefined : color, dests: blocked ? undefined : dests },
      premovable: { enabled: canPremove },
      // Reconfiguring the same position (e.g. flipping) must not erase local drawings.
      drawable: { shapes: shapes ?? [] },
    });
    if (!canPremove) board.current?.cancelPremove?.();
    // The pawn waits on the promotion square while its piece is chosen.
    if (pending && animationRef.current === undefined) board.current?.setPieces(new Map([[pending.from, undefined], [pending.to, { role: 'pawn', color }]]));
    setMoves(history);
  }, []);

  const restore = useCallback(() => {
    const { replay, selectedPly } = latest.current;
    chess.current = replay
      ? new Chess(replay.moves[Math.max(0, Math.min(selectedPly ?? 0, replay.moves.length)) - 1]?.after ?? replay.initialFen)
      : position(latest.current.fen, latest.current.pgn);
    promotion.current = null;
    setPendingPromotion(null);
    draw();
  }, [draw]);

  const applyMove = useCallback(async (from: Key, to: Key, piece?: Promotion) => {
    if (latest.current.disabled || latest.current.preview || !latest.current.onMove || (latest.current.replay !== null && !latest.current.editableReplay)
      || moving.current || promotion.current || animationRef.current !== undefined) return;
    let played: Move;
    try {
      played = chess.current.move({ from, to, promotion: piece });
    } catch {
      setEntryError('That move is not legal in the current position.');
      draw();
      return;
    }
    if (latest.current.deferMoveToParent) chess.current.undo();
    moving.current = true;
    setEntryError('');
    setAnnouncement('');
    submittedMove.current = played;
    draw();
    try {
      await latest.current.onMove?.(`${played.from}${played.to}${played.promotion ?? ''}`);
      if (latest.current.replay && latest.current.editableReplay) {
        playMoveSound(played.san);
        announcedFen.current = played.after;
        setAnnouncement(`${played.color === 'w' ? 'White' : 'Black'} played ${played.san}.`);
      }
      setMoveText('');
    } catch {
      setEntryError('The move could not be committed. Check the game status and try again.');
    } finally {
      moving.current = false;
      restore();
    }
  }, [draw, restore]);

  useEffect(() => {
    restore();
  }, [fen, pgn, selectedPly, lastMove, restore]);
  useEffect(() => {
    if (controlled || moving.current) return;
    if (preview || animationFen) { setAnnouncement(''); return; }
    const history = chess.current.history({ verbose: true });
    const previous = committedHistory.current;
    const prefixMatches = previous.every((move, index) => history[index]?.after === move.after);
    const committed = prefixMatches ? history.slice(previous.length) : [];
    if (committed.length) {
      const played = submittedMove.current || (liveMove && committed.length <= 2);
      if (played) committed.forEach((move, index) => playMoveSound(move.san, index * 0.18));
      const announced = played ? committed : committed.slice(-1);
      setAnnouncement(`${!played && committed.length > 1 ? 'Last move: ' : ''}${announced.map(
        move => `${move.color === 'w' ? 'White' : 'Black'} played ${move.san}.`,
      ).join(' ')}`);
    } else if (previous.length && !prefixMatches) setAnnouncement('Position changed.');
    const nextFen = chess.current.fen();
    if (!committed.length && submittedMove.current && nextFen !== committedFen.current) {
      // Without a PGN the reply arrives in the same position as the move it answers.
      const sent = submittedMove.current;
      const reply = sent.after === nextFen ? undefined : new Chess(sent.after).moves({ verbose: true }).find(move => move.after === nextFen);
      if (sent.after === nextFen || reply) playMoveSound(sent.san);
      if (reply) playMoveSound(reply.san, 0.18);
    }
    committedFen.current = nextFen;
    submittedMove.current = null;
    committedHistory.current = history;
  }, [moves, controlled, preview, animationFen, liveMove]);
  useEffect(() => {
    if (gameEnded && !ended.current) playBoardSound('end', 0.36);
    ended.current = gameEnded;
  }, [gameEnded]);
  useEffect(() => { setAnimation(null); }, [fen, pgn, selectedPly, visualizations]);
  useEffect(() => { draw(); }, [animationFen, draw]);

  useEffect(() => {
    if (resetAfterAttempt && !disabled && !moving.current) restore();
    else draw();
  }, [disabled, viewOrientation, premoveColor, resetAfterAttempt, editableReplay, draw, restore]);

  const requestMove = useCallback((from: Key, to: Key, piece?: Promotion) => {
    if (latest.current.disabled || latest.current.preview || !latest.current.onMove || (latest.current.replay !== null && !latest.current.editableReplay)
      || moving.current || promotion.current || animationRef.current !== undefined) return;
    const promotes = !piece && chess.current.moves({ verbose: true }).some(
      move => move.from === from && move.to === to && move.promotion !== undefined,
    );
    if (promotes) {
      promotionOrigin.current = entry.current;
      promotion.current = { from, to };
      setPendingPromotion({ from, to });
      setEntryError('');
      draw();
    } else void applyMove(from, to, piece);
  }, [applyMove, draw]);

  const cancelPremove = useCallback(() => {
    board.current?.cancelPremove?.();
    premoveSource.current = null;
    setPremove(null);
  }, []);
  useEffect(() => {
    const pending = board.current?.state?.premovable.current;
    if (!pending) return;
    if (!premoveColor || !navigator.onLine || preview || controlled || animationFen) { cancelPremove(); return; }
    const source = premoveSource.current;
    const history = chess.current.history({ verbose: true });
    const initialFen = history[0]?.before ?? chess.current.fen();
    if (!source || source.initialFen !== initialFen ||
      !source.history.every((move, index) => history[index]?.after === move.after)) {
      cancelPremove();
      return;
    }
    if (disabled || moving.current || (chess.current.turn() === 'w' ? 'white' : 'black') !== premoveColor) return;
    const [from, to] = pending;
    const replyArrived = history.length > source.history.length;
    cancelPremove();
    // A rejected player move rolls back to our turn without an opponent reply.
    if (replyArrived && chess.current.moves({ verbose: true }).some(move => move.from === from && move.to === to)) requestMove(from, to);
  }, [moves, disabled, premoveColor, preview, controlled, animationFen, requestMove, cancelPremove]);
  useEffect(() => {
    window.addEventListener('offline', cancelPremove);
    return () => window.removeEventListener('offline', cancelPremove);
  }, [cancelPremove]);

  const cancelPromotion = (keyboard: boolean) => {
    promotion.current = null;
    setPendingPromotion(null);
    draw();
    if (keyboard) (promotionOrigin.current ?? entry.current)?.focus();
  };

  const choosePromotion = (piece: Promotion) => {
    const pending = promotion.current;
    if (!pending || latest.current.disabled) return;
    promotion.current = null;
    setPendingPromotion(null);
    void applyMove(pending.from, pending.to, piece);
    (promotionOrigin.current ?? entry.current)?.focus();
  };

  useBoardFit(element, board);

  useEffect(() => {
    if (!element.current) return;
    const motion = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const updateMotion = () => board.current?.set({ animation: boardAnimation(motion?.matches) });
    board.current = Chessground(element.current, {
      fen: chess.current.fen(), orientation: latest.current.orientation,
      animation: boardAnimation(motion?.matches),
      disableContextMenu: true,
      drawable: boardDrawing,
      premovable: { enabled: false, events: {
        set: (from, to) => {
          const history = chess.current.history({ verbose: true });
          premoveSource.current = { initialFen: history[0]?.before ?? chess.current.fen(), history };
          setPremove(`${from}${to}`);
        },
        unset: () => { premoveSource.current = null; setPremove(null); },
      } },
      movable: {
        color: latest.current.disabled ? undefined : chess.current.turn() === 'w' ? 'white' : 'black',
        free: false,
        events: { after: (from, to) => requestMove(from, to) },
      },
    });
    motion?.addEventListener('change', updateMotion);
    draw();
    setReady(true);
    return () => {
      drawnFen.current = undefined;
      motion?.removeEventListener('change', updateMotion);
      board.current?.destroy(); board.current = null;
    };
  }, [requestMove, draw]);

  // Parse the game only when a lesson line needs its start: a rerender must not reparse the PGN.
  const hasLine = visualizations.some(visualization => visualization.command === 'animate_line');
  const lineStart = useMemo(() => hasLine ? selectedFen ?? position(fen, pgn).fen() : '', [hasLine, selectedFen, fen, pgn]);
  const shownVisualizations = useMemo(() => animation?.marks.length ? [...visualizations, ...animation.marks]
    : browseLine && controlled ? EMPTY_VISUALIZATIONS : visualizations, [animation, browseLine, controlled, visualizations]);
  const displayed = useMemo(() => {
    return animationFen ? new Chess(animationFen) : selectedPosition;
  }, [animationFen, selectedPosition]) ?? chess.current;
  const blocked = disabled || preview || !onMove || (controlled && !editableReplay) || moving.current || pendingPromotion !== null || animationFen !== undefined;
  // Arrows supplied with an example refer to its source position; its own steps mark the new squares.
  const marksFen = shownVisualizations.length ? selectedFen ?? chess.current.fen() : '';
  const earlier = browseLine && controlled;
  const side = displayed.turn() === 'w' ? 'White' : 'Black';
  const result = displayed.isCheckmate() ? `Checkmate. ${side === 'White' ? 'Black' : 'White'} wins.`
    : displayed.isStalemate() ? 'Draw by stalemate.' : displayed.isDraw() ? 'Draw.' : gameEnded && !preview ? 'Game over.'
      : `${side} to move.${displayed.isCheck() ? ' Check.' : ''}`;
  const typed = onMove !== undefined && (!controlled || editableReplay);
  const names = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' } as const;

  return <div className="coach-board" onKeyDown={event => {
    if (event.key === 'Escape' && premove) { event.preventDefault(); cancelPremove(); }
  }}>
    <div ref={frame} className="coach-board__frame">
      <div ref={element} data-testid={testId}
        aria-hidden="true"
        aria-busy={!ready || disabled || moving.current || pendingPromotion !== null}
        className="coach-board__ground" />
      <BoardVisualizations visualizations={shownVisualizations} orientation={viewOrientation} fen={marksFen} />
      {pendingPromotion !== null && <PromotionPicker square={pendingPromotion.to} orientation={viewOrientation}
        colour={chess.current.turn() === 'w' ? 'white' : 'black'} pieces={PROMOTIONS} onChoose={choosePromotion} onCancel={cancelPromotion} />}
    </div>
    {controls}
    {lineTree && line && selectPly && <ReplayRail aria-label="Replay controls" tree={lineTree} selected={selectedPly ?? line.moves.length}
      onSelect={selectPly} paused={preview || animation !== null || pendingPromotion !== null} />}
    {premove && <div role="status">Premove {premove.slice(0, 2)} to {premove.slice(2)} queued.
      <Button type="button" onClick={cancelPremove}>Cancel premove</Button>
    </div>}
    <VisualizationDescriptions visualizations={shownVisualizations} fen={marksFen} />
    <div className="coach-board__foot">
    <p role="status" aria-atomic="true">{moving.current ? 'Submitting move.' : <>
      {animationFen || preview ? `${animationFen ? 'Line preview.' : previewLabel} ` : earlier ? 'Earlier position. ' : controlled && positionLabel ? `${positionLabel} ` : ''}
      {(!controlled || (editableReplay && positionLabel === undefined && announcedFen.current === selectedFen)) && !animationFen && !preview && announcement ? `${announcement} ` : ''}{earlier ? result : statusLabel ?? result}
      {verdict && !animationFen && !preview ? ` ${verdict}` : ''}
    </>}</p>
      {flippable && turned === undefined && <Button iconOnly className="coach-board__tool" type="button" aria-pressed={flipped} aria-label="Flip board" title="Flip board"
        onClick={() => setFlipped(value => !value)}><Icon name="flip" /></Button>}
      {typed && <Button ref={entryButton} iconOnly className="coach-board__tool" type="button" aria-label="Type a move" title="Type a move" aria-expanded={entryOpen}
        onClick={() => { setEntryOpen(true); entry.current?.focus(); }}><Icon name="keyboard" /></Button>}
      <Button iconOnly className="coach-board__tool" type="button" aria-label="Board help" title="Board help" aria-expanded={helpOpen} aria-controls={`${entryId}-board-help`}
        onClick={() => setHelpOpen(open => !open)}><Icon name="help" /></Button>
      {typed && <form className="coach-board__entry" data-open={entryOpen || undefined} onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) setEntryOpen(false);
    }} onKeyDown={event => {
      if (event.key === 'Escape' && pendingPromotion === null) entryButton.current?.focus();
    }} aria-label="Enter chess move" onSubmit={event => {
      event.preventDefault();
      if (blocked) return;
      const resolved = resolveMove(chess.current, moveText);
      if (resolved.kind === 'error') {
        setEntryError(resolved.message);
        entry.current?.focus();
      } else if (resolved.kind === 'promotion') requestMove(resolved.from, resolved.to);
      else requestMove(resolved.move.from as Key, resolved.move.to as Key, resolved.move.promotion as Promotion | undefined);
    }}>
      <label htmlFor={entryId}>Move (UCI or SAN)</label>
      <input id={entryId} ref={entry} value={moveText} readOnly={blocked}
        autoComplete="off" autoCapitalize="none" spellCheck={false}
        aria-describedby={`${entryId}-help`} aria-invalid={entryError ? true : undefined}
        onChange={event => { setMoveText(event.target.value); setEntryError(''); }} />
      <p id={`${entryId}-help`} className="visually-hidden">For example e2e4 or Nf3. Tap two squares or enter a move; dragging is optional.</p>
      <Button type="submit" disabled={blocked}>Make move</Button>
    </form>}
    </div>
    <div className="coach-board__help" onFocus={() => setHelpOpen(true)} id={`${entryId}-board-help`} data-open={helpOpen || undefined}>
    {help}
    <details>
      <summary>Read board position</summary>
      <p>Coordinates identify each occupied square. Board viewed from {viewOrientation === 'white' ? 'White' : 'Black'}.</p>
      <ul aria-label="Pieces by square">
        {displayed.board().flat().filter(piece => piece !== null).map(piece => <li key={piece.square}>
          {piece.square}: {piece.color === 'w' ? 'White' : 'Black'} {names[piece.type]}
        </li>)}
      </ul>
    </details>
    <details>
      <summary>Legal moves</summary>
      <p>UCI uses source and destination squares, with q, r, b or n for promotion. English SAN is case-sensitive and includes disambiguation. Check signs are optional. Castling is O-O or O-O-O.</p>
      <p>{displayed.moves().join(', ') || 'No legal moves.'}</p>
    </details>
    </div>
    {entryError && <p role="alert">{entryError}</p>}
    {visualizations.filter(visualization => visualization.command === 'animate_line'
      || !DRAWN_COMMANDS.includes(visualization.command)).map((visualization, index) => <div key={index}>
      <p className="board-visualization-description">{visualization.description}</p>
      {visualization.command === 'animate_line' && visualization.moves?.length ? <LinePlayback fen={lineStart} moves={visualization.moves}
        explanation={visualization.description} label={visualization.description} markMove active={animation?.line === index} board={frame}
        onFrame={frame => setAnimation({ line: index, fen: frame.fen, step: frame.step, marks: frame.marks })}
        onStop={() => setAnimation(current => current?.line === index ? null : current)} /> : null}
      {visualization.command === 'animate_line' && animation?.line === index && <Button type="button" onClick={() => setAnimation(null)}>Return to original position</Button>}
    </div>)}
    {showMoves && <ol aria-label="Moves" data-testid={`${testId}-san-move-list`} className="coach-board__moves">
      {controlled && <li><Button type="button" aria-current={selectedPly === 0 ? 'step' : undefined}
        disabled={selectPly === undefined} onClick={() => selectPly?.(0)}>Initial position</Button></li>}
      {moves.map((move, index) => <li key={index}>
        {controlled ? <Button type="button" aria-current={selectedPly === index + 1 ? 'step' : undefined}
          disabled={selectPly === undefined} onClick={() => selectPly?.(index + 1)}>
          {move.before.split(' ')[5]}{move.color === 'w' ? '.' : '...'} {move.san}
        </Button> : <>{move.before.split(' ')[5]}{move.color === 'w' ? '.' : '...'} {move.san}</>}
      </li>)}
    </ol>}
  </div>;
}
