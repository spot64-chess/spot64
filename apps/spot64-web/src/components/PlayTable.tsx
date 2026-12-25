import { createElement, useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { Chess, type Color, type Move, type PieceSymbol } from 'chess.js';
import type { BotRead, PlayClockRead } from '../api/types';
import { San } from './San';
import './PlayScreen.css';

type Side = 'white' | 'black';
const NAMES: Record<PieceSymbol, string> = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' };
const VALUES: Record<PieceSymbol, number> = { p: 1, n: 3, b: 3, r: 5, q: 9, k: 0 };
const CAPTURE_ORDER: PieceSymbol[] = ['q', 'r', 'b', 'n', 'p'];
/** The bot ladder climbs from a pawn to the king. */
const LADDER: PieceSymbol[] = ['p', 'p', 'n', 'b', 'r', 'r', 'q', 'k'];

/** A picture of one piece, in the piece set that the player chose. The board's own rules in pieces.css draw it. */
function PieceIcon({ color, piece }: { color: Side; piece: PieceSymbol }) {
  return <span className="cg-wrap play-piece" aria-hidden="true">
    {createElement('piece', { className: `${NAMES[piece]} ${color}` })}
  </span>;
}

/** The moves of a game as CoachBoard reads them. The starting position comes from the PGN. */
export function gameMoves({ fen, pgn }: { fen: string; pgn: string }): Move[] {
  const game = new Chess(fen);
  if (pgn) game.loadPgn(pgn);
  return game.history({ verbose: true });
}

/** The pieces that one side took, and its lead in material. */
function Captured({ side, moves, fen }: { side: Side; moves: Move[]; fen: string }) {
  const color: Color = side === 'white' ? 'w' : 'b';
  const taken = moves.filter(move => move.color === color && move.captured).map(move => move.captured!)
    .sort((a, b) => CAPTURE_ORDER.indexOf(a) - CAPTURE_ORDER.indexOf(b));
  const lead = useMemo(() => new Chess(fen).board().flat()
    .reduce((sum, piece) => sum + (piece ? (piece.color === color ? 1 : -1) * VALUES[piece.type] : 0), 0), [fen, color]);
  if (!taken.length && lead <= 0) return null;
  const counts = CAPTURE_ORDER.map(type => [taken.filter(piece => piece === type).length, NAMES[type]] as const)
    .filter(([count]) => count > 0).map(([count, name]) => `${count} ${name}${count > 1 ? 's' : ''}`).join(', ');
  return <span className="play-captured">
    {taken.map((piece, index) => <PieceIcon key={index} color={side === 'white' ? 'black' : 'white'} piece={piece} />)}
    {counts ? <span className="visually-hidden">Captured: {counts}. </span> : null}
    {lead > 0 ? <span><span className="visually-hidden">Material lead: </span>+{lead}</span> : null}
  </span>;
}

function PlayClock({ color, clock, snapshotAt, onDeadline }: {
  color: Side; clock: PlayClockRead; snapshotAt: number; onDeadline: (version: number) => void;
}) {
  const active = clock.active_color === color;
  const balance = color === 'white' ? clock.white_remaining_ms : clock.black_remaining_ms;
  const [elapsed, setElapsed] = useState(() => Math.max(0, performance.now() - snapshotAt));
  useEffect(() => {
    let frame = 0;
    let deadline: number | undefined;
    setElapsed(Math.max(0, performance.now() - snapshotAt));
    if (active && clock.deadline_at && !clock.terminal_reason) {
      const tick = () => {
        const nextElapsed = Math.max(0, performance.now() - snapshotAt);
        setElapsed(nextElapsed);
        if (nextElapsed < balance) frame = requestAnimationFrame(tick);
      };
      frame = requestAnimationFrame(tick);
      deadline = window.setTimeout(() => onDeadline(clock.version),
        Math.max(0, balance - (performance.now() - snapshotAt)));
    }
    return () => {
      cancelAnimationFrame(frame);
      window.clearTimeout(deadline);
    };
  }, [active, balance, clock, snapshotAt, onDeadline]);
  const left = Math.max(0, balance - (active ? elapsed : 0));
  // The last ten seconds show tenths.
  const tenths = Math.ceil(left / 100);
  const seconds = Math.ceil(left / 1000);
  const precise = left < 10_000 && left > 0;
  // The warning starts at an eighth of the time, between 10 and 60 seconds.
  const low = left <= Math.min(60, Math.max(10, clock.initial_seconds / 8)) * 1000;
  const label = color === 'white' ? 'White' : 'Black';
  return <div className="play-clock" role="group" aria-label={`${label} clock${active ? ', active' : ''}`} data-testid={`${color}-clock`}
    data-active={active || undefined} data-low={low || undefined} data-last={precise || undefined}
    style={{ '--clock-left': Math.min(1, left / (clock.initial_seconds * 1000)) } as CSSProperties}>
    <time>{precise
      ? <>{Math.floor(tenths / 600)}:{String(Math.floor(tenths / 10) % 60).padStart(2, '0')}<small>.{tenths % 10}</small></>
      : <>{Math.floor(seconds / 60)}:{String(seconds % 60).padStart(2, '0')}</>}</time>
  </div>;
}

/** The two players, with their captures and clocks. PlayScreen.css sets them above and below the moves. */
export function PlayerStrips({ bottom, player, bot, thinking, active, moves, fen, turn, clock, snapshotAt, onDeadline }: {
  bottom: Side; player: Side; bot?: BotRead; thinking: boolean; active: boolean; moves: Move[]; fen: string; turn: Color;
  clock?: PlayClockRead | null; snapshotAt: number; onDeadline: (version: number) => void;
}) {
  const strip = (side: Side) => {
    const mine = side === player;
    const toMove = active && turn === (side === 'white' ? 'w' : 'b');
    return <div className="play-strip on-wood" data-place={side === bottom ? 'bottom' : 'top'} data-to-move={toMove || undefined}
      data-thinking={(!mine && thinking) || undefined}>
      <PieceIcon color={side} piece="k" />
      <div className="play-strip__who">
        <span className="play-strip__name">{mine ? 'You' : bot?.name ?? 'Spot64'}
          {!mine && bot ? <span className="play-strip__level">Level {bot.level}</span> : null}</span>
        <Captured side={side} moves={moves} fen={fen} />
      </div>
      {clock ? <PlayClock key={`${clock.version}:${clock.server_now}`} color={side} clock={clock}
        snapshotAt={snapshotAt} onDeadline={onDeadline} /> : null}
    </div>;
  };
  return <section className="play-strips" aria-label={clock ? 'Game clocks' : 'Players'}>
    {strip(bottom === 'white' ? 'black' : 'white')}
    {strip(bottom)}
  </section>;
}

const ICONS = {
  first: 'M6 5v14M18 5l-9 7 9 7z', previous: 'M16 5l-9 7 9 7z', next: 'M8 5l9 7-9 7z', last: 'M18 5v14M6 5l9 7-9 7z',
  flip: 'M7 20V5M3.5 8.5 7 5l3.5 3.5M17 4v15M13.5 15.5 17 19l3.5-3.5',
  takeback: 'M9 5 4 10l5 5M4 10h10a5.5 5.5 0 0 1 0 11h-3',
  resign: 'M6 21V4M6 5h12l-3 4 3 4H6',
};
export function PlayIcon({ name }: { name: keyof typeof ICONS }) {
  return <svg className="play-icon" viewBox="0 0 24 24" aria-hidden="true"><path d={ICONS[name]} /></svg>;
}

/** The score sheet: White and Black side by side. It follows the move on the board. */
export function MoveSheet({ moves, current, onSelect, testId }: {
  moves: Move[]; current: number; onSelect: (ply: number) => void; testId: string;
}) {
  const list = useRef<HTMLOListElement>(null);
  useEffect(() => {
    const element = list.current;
    if (!element) return;
    const follow = () => {
      const item = element.children[current - 1];
      const box = element.getBoundingClientRect();
      const place = item?.getBoundingClientRect() ?? box;
      // Only the list scrolls. The page stays where the player left it.
      element.scrollTop += Math.min(0, place.top - box.top) + Math.max(0, place.bottom - box.bottom);
      element.scrollLeft += Math.min(0, place.left - box.left) + Math.max(0, place.right - box.right);
      if (!item) element.scrollTo?.(0, 0);
    };
    follow();
    // Keyboard focus goes with the selected move.
    const focused = document.activeElement;
    if (focused instanceof HTMLElement && element.contains(focused)) {
      element.querySelector<HTMLElement>('[tabindex="0"]')?.focus({ preventScroll: true });
    }
    // The board sets the height of the list after the first layout.
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(follow);
    observer?.observe(element);
    return () => observer?.disconnect();
  }, [moves, current]);
  return <ol ref={list} className="play-moves" aria-label="Moves" data-testid={testId}>
    {moves.map((move, index) => {
      const number = `${move.before.split(' ')[5]}${move.color === 'w' ? '.' : '...'}`;
      return <li key={index} data-color={move.color} data-opens={(move.color === 'b' && index === 0) || undefined}>
        <span className="play-moves__number" aria-hidden="true">{number}</span>
        {' '}<button type="button" className="play-moves__san" aria-label={`${number} ${move.san}`}
          aria-current={current === index + 1 ? 'step' : undefined}
          tabIndex={index === Math.max(0, current - 1) ? 0 : -1} onClick={() => onSelect(index + 1)}><San>{move.san}</San></button>
      </li>;
    })}
  </ol>;
}

/** Step through the game. */
export function MoveSteps({ count, current, onSelect }: { count: number; current: number; onSelect: (ply: number) => void }) {
  const step = (icon: 'first' | 'previous' | 'next' | 'last', label: string, ply: number) => <button type="button"
    aria-label={label} title={label} disabled={ply < 0 || ply > count || ply === current} onClick={() => onSelect(ply)}><PlayIcon name={icon} /></button>;
  return <div className="play-steps" role="group" aria-label="Step through the game">
    {step('first', 'First position', 0)}
    {step('previous', 'Previous move', current - 1)}
    {step('next', 'Next move', current + 1)}
    {step('last', 'Last move', count)}
    <input type="range" className="replay-rail__slider" aria-label="Move on the board" min={0} max={Math.max(1, count)} value={current} disabled={count === 0}
      style={{ '--share': `${100 * current / Math.max(1, count)}%` } as CSSProperties} onChange={event => onSelect(Number(event.target.value))} />
  </div>;
}

/** The end of the game: the score between the kings. The king that lost lies on the felt. */
export function ResultBoard({ score, player, moves }: { score: string; player: Side; moves: number }) {
  const winner = score === '1-0' ? 'white' : score === '0-1' ? 'black' : null;
  const king = (side: Side) => <span data-fallen={(winner !== null && winner !== side) || undefined} className="play-result__king">
    <PieceIcon color={side} piece="k" /></span>;
  return <>
    {score !== '*' ? <p className="play-result__outcome">{winner === null ? 'Drawn game' : winner === player ? 'You won' : 'You lost'}
      {moves > 0 ? ` · ${moves} ${moves === 1 ? 'move' : 'moves'}` : null}</p> : null}
    <div className="play-result__score" aria-hidden="true">
      {king('white')}<span>{score.replaceAll('1/2', '½').replace('-', '–')}</span>{king('black')}
    </div>
  </>;
}

const SHORTCUTS: [string[], string][] = [
  [['←', '→'], 'Previous and next move'], [['Home', 'End'], 'First and last position'],
];
const LETTER_SHORTCUTS: [string[], string][] = [[['/'], 'Go to the move field'], [['F'], 'Flip the board']];
export function KeyboardHelp({ letters, onLettersChange }: { letters: boolean; onLettersChange: (on: boolean) => void }) {
  return <details className="play-keys">
    <summary>Keyboard and draws</summary>
    <dl>{[...SHORTCUTS, ...(letters ? LETTER_SHORTCUTS : [])].map(([keys, action]) => <div key={action}>
      <dt>{keys.map(key => <kbd key={key}>{key}</kbd>)}</dt><dd>{action}</dd>
    </div>)}</dl>
    <label><input type="checkbox" checked={letters} onChange={event => onLettersChange(event.target.checked)} />
      Single-key shortcuts</label>
    <p>Type a move such as e4, Nf3, O-O or e2e4, then press Enter. Check signs are optional.</p>
    <p>Spot64 ends a drawn game by itself: stalemate, too few pieces to mate, a fivefold repetition, or 75 moves without a capture or a pawn move. The bot takes no draw offers.</p>
  </details>;
}

const BACK_RANK: PieceSymbol[] = ['r', 'n', 'b', 'q', 'k', 'b', 'n', 'r'];
/** A picture of the set, ready for the first move. The real board replaces it when the game starts. */
export function SetupBoard({ bottom }: { bottom: Side }) {
  const top: Side = bottom === 'white' ? 'black' : 'white';
  const files = bottom === 'white' ? BACK_RANK : [...BACK_RANK].reverse();
  const row = (color: Side, rank: number, pieces: PieceSymbol[]) => pieces.map((piece, file) =>
    createElement('piece', { key: `${rank}${file}`, className: `${NAMES[piece]} ${color}`,
      style: { transform: `translate(${file * 100}%, ${rank * 100}%)` } }));
  const pawns = Array<PieceSymbol>(8).fill('p');
  return <div className="coach-board play-setup__board" aria-hidden="true">
    <div className="coach-board__frame"><div className="cg-wrap coach-board__ground">{createElement('cg-container', null,
      createElement('cg-board', null, row(top, 0, files), row(top, 1, pawns), row(bottom, 6, pawns), row(bottom, 7, files)))}
    </div></div>
  </div>;
}

/** The opponent across the board: the piece, the name and the place on the bot ladder. */
export function OpponentCard({ bot, total }: { bot: BotRead; total: number }) {
  return <div className="play-opponent felt on-wood">
    <PieceIcon color="white" piece={LADDER[bot.level - 1] ?? 'k'} />
    <div>
      <p className="play-opponent__level">Level {bot.level} of {total}</p>
      <p className="play-opponent__name">{bot.name}</p>
      <p>{bot.description}</p>
      <div className="play-opponent__ladder" aria-hidden="true">
        {Array.from({ length: total }, (_, index) => <span key={index} data-on={index < bot.level || undefined} />)}
      </div>
    </div>
  </div>;
}
