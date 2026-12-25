import { useLineKeys } from './useLineKeys';
import { useEffect, useId, useMemo, useRef, useState, useSyncExternalStore, type RefObject } from 'react';
import { activeLinePlayback, claimLinePlayback, releaseLinePlayback, subscribeLinePlayback } from './activeLinePlayback';
import { playbackFrames, type PlaybackFrame } from './playbackFrames';
import { Button } from './Primitives';
import './LinePlayback.css';

/** How long the start position and each move stay on the board while an example plays. */
export const PLAYBACK_START_MS = 800;
export const PLAYBACK_STEP_MS = 1300;

interface Props {
  /** The position the example starts from. The player's own position is never changed. */
  fen: string;
  /** The example's moves, UCI or SAN. */
  moves: string[];
  /** The words the example illustrates: the squares they name choose what the board points at. */
  explanation?: string;
  /** What the example is, for its controls, such as "Candidate 1". */
  label: string;
  /** Mark each move's squares, for a board that shows only a position and no move history. */
  markMove?: boolean;
  /** Open at this step, paused, as a preview button does. */
  initialStep?: number;
  /** Leave the reader at the words when the example opens, but show the board when they step. */
  keepPlaceOnOpen?: boolean;
  returnControl?: { label: string; onReturn: () => void };
  /** With reduced motion, offer only manual stepping (sentence evidence); other examples keep Play. */
  stepOnlyWhenReducedMotion?: boolean;
  /** False once the board shows something else: the example stops and forgets its step. */
  active: boolean;
  /** The board this example drives. On a phone each step brings it into view; with no board nothing scrolls. */
  board?: RefObject<HTMLElement | null>;
  onFrame: (frame: PlaybackFrame) => void;
  /** Another example on the page started, so this one stopped: the caller takes its board back. */
  onStop?: () => void;
}

/** Room the example's own bar and the phone's bottom bar take at the foot of the window. */
const BAR_ROOM = 220;
const PHONE = '(max-width: 959px)';
const REDUCED_MOTION = '(prefers-reduced-motion: reduce)';

export const prefersReducedMotion = () => window.matchMedia?.(REDUCED_MOTION).matches ?? false;
function subscribeReducedMotion(onChange: () => void) {
  const query = window.matchMedia?.(REDUCED_MOTION);
  query?.addEventListener?.('change', onChange);
  return () => query?.removeEventListener?.('change', onChange);
}
/** The page's bottom room for the fixed bar, set while an example is active on a phone. */
export const ROOM = '--line-playback-room';

function bringBoardIntoView(board: HTMLElement | null | undefined) {
  // On a phone the board sits above the explanation; show it, and the fixed bar keeps the words beside it.
  if (!board || !window.matchMedia?.(PHONE).matches || typeof board.scrollIntoView !== 'function') return;
  const box = board.getBoundingClientRect();
  const header = document.querySelector<HTMLElement>('.app-header');
  // A phone's board page keeps its header at the top of the window; the board goes just below it.
  const top = header && getComputedStyle(header).position === 'sticky' ? header.getBoundingClientRect().bottom : 0;
  if (box.top >= top && box.bottom <= window.innerHeight - BAR_ROOM) return;
  board.scrollIntoView({ block: 'start' });
  const hidden = top - board.getBoundingClientRect().top;
  if (hidden > 0) window.scrollBy(0, -hidden);
}

/** Start, pause, step through and replay an example line beside the words that explain it. */
export function LinePlayback({ fen, moves, explanation = '', label, markMove = false, initialStep, keepPlaceOnOpen = false,
  returnControl, stepOnlyWhenReducedMotion = false, active, board, onFrame, onStop }: Props) {
  const frames = useMemo(() => playbackFrames(fen, moves, explanation, markMove), [fen, moves, explanation, markMove]);
  const last = frames.length - 1;
  const [step, setStep] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const prefersReduced = useSyncExternalStore(subscribeReducedMotion, prefersReducedMotion);
  const reducedMotion = stepOnlyWhenReducedMotion && prefersReduced;
  const bar = useRef<HTMLDivElement>(null);
  const emit = useRef(onFrame);
  emit.current = onFrame;
  const opened = useRef(false);
  // One example plays per page: the shared store names it, and only it shows a bar and owns the page room.
  const id = useId();
  const owner = useSyncExternalStore(subscribeLinePlayback, activeLinePlayback, activeLinePlayback);
  const mine = owner === id;
  const stopped = useRef(onStop);
  stopped.current = onStop;
  // True while this example holds the store, so a remount (React's StrictMode check) takes it back.
  const held = useRef(false);
  const stop = useRef(() => { held.current = false; setStep(null); setPlaying(false); stopped.current?.(); }).current;
  const claim = () => { held.current = true; claimLinePlayback(id, stop); };

  const go = (next: number) => {
    claim();
    bringBoardIntoView(board?.current);
    setStep(next);
    emit.current(frames[next]);
  };
  // A preview button opens the example at its step; the effect runs once per mount.
  useEffect(() => {
    if (opened.current || initialStep === undefined || !active) return;
    opened.current = true;
    const start = Math.min(initialStep, last);
    held.current = true;
    claimLinePlayback(id, stop);
    if (!keepPlaceOnOpen) bringBoardIntoView(board?.current);
    setStep(start);
    emit.current(frames[start]);
  }, [initialStep, active, last, frames, board, id, stop, keepPlaceOnOpen]);
  useEffect(() => {
    if (active) return;
    setStep(null);
    setPlaying(false);
    held.current = false;
    releaseLinePlayback(id);
  }, [active, id]);
  useEffect(() => {
    if (held.current) claimLinePlayback(id, stop);
    return () => releaseLinePlayback(id);
  }, [id, stop]);
  useEffect(() => {
    if (reducedMotion) { setPlaying(false); return; }
    if (!playing || step === null || !active || !mine) return;
    const timer = window.setTimeout(() => {
      const next = step + 1;
      if (next > last) { setPlaying(false); return; }
      setStep(next);
      emit.current(frames[next]);
      // Stop where the example makes its point, so the player sees it before the line goes on.
      if (frames[next].focus.length || next === last) setPlaying(false);
    }, step === 0 ? PLAYBACK_START_MS : PLAYBACK_STEP_MS);
    return () => window.clearTimeout(timer);
  }, [playing, step, frames, last, active, mine, reducedMotion]);

  const shown = active && mine && step !== null ? frames[step] : null;
  useLineKeys(last, shown?.step ?? 0, next => { setPlaying(false); go(next); }, shown !== null && !!board, board);
  const fixed = shown !== null;
  // On a phone the active bar is fixed at the foot of the window: the page gets the same room at its end,
  // so the bar never covers the page's last controls.
  useEffect(() => {
    const element = bar.current;
    if (!fixed || !element || !window.matchMedia?.(PHONE).matches) return;
    const root = document.documentElement;
    const measure = () => root.style.setProperty(ROOM, `${element.getBoundingClientRect().height}px`);
    measure();
    const observer = typeof ResizeObserver === 'function' ? new ResizeObserver(measure) : null;
    observer?.observe(element);
    return () => {
      observer?.disconnect();
      // The example that took over sets its own room; only the last example to stop removes it.
      if (activeLinePlayback() === null || activeLinePlayback() === id) root.style.removeProperty(ROOM);
    };
  }, [fixed, id]);

  if (last === 0) return null;
  const atPoint = !playing && shown !== null && shown.focus.length > 0 && shown.step < last;
  const toggle = playing ? 'Pause' : shown === null || shown.step === last || (returnControl && shown.step === 0) ? 'Play example' : 'Continue';
  return <div className="line-playback" role="group" aria-label={`Example: ${label}`} data-active={shown ? 'true' : undefined}>
    <div ref={bar} className="line-playback__bar">
      <p className="line-playback__status" role="status" aria-atomic="true">
        {shown === null ? `${last}-move example.`
          : shown.step === 0 ? `Start of the example. Move 0 of ${last}.`
            : `Move ${shown.step} of ${last}: ${shown.san}.`}
        {shown?.focus.map(item => <span key={item.square} className="line-playback__point"> {item.sentence}</span>)}
        {atPoint && !reducedMotion ? ' Paused here. Continue to see the rest.' : ''}
      </p>
      <div className="line-playback__controls">
        {!reducedMotion && <Button variant={playing ? 'secondary' : 'primary'} onClick={() => {
          if (playing) { setPlaying(false); return; }
          if (shown === null || shown.step === last) go(0);
          else { claim(); bringBoardIntoView(board?.current); }
          setPlaying(true);
        }}>{toggle}</Button>}
        <Button disabled={!shown || shown.step === 0} onClick={() => { setPlaying(false); go(shown!.step - 1); }}>Previous move</Button>
        <Button disabled={shown?.step === last} onClick={() => { setPlaying(false); go((shown?.step ?? 0) + 1); }}>Next move</Button>
        {shown && !returnControl && !reducedMotion && <Button onClick={() => { go(0); setPlaying(true); }}>Replay</Button>}
        {returnControl && <Button onClick={returnControl.onReturn}>{returnControl.label}</Button>}
      </div>
    </div>
  </div>;
}
