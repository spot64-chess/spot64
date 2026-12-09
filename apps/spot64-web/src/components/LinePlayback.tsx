import { useEffect, useMemo, useRef, useState, type RefObject } from 'react';
import { playbackFrames, type PlaybackFrame } from './linePlayback';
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
  /** False once the board shows something else: the example stops and forgets its step. */
  active: boolean;
  /** The board this example drives. On a phone each step brings it into view; with no board nothing scrolls. */
  board?: RefObject<HTMLElement | null>;
  onFrame: (frame: PlaybackFrame) => void;
}

/** Room the example's own bar and the phone's bottom bar take at the foot of the window. */
const BAR_ROOM = 220;
const PHONE = '(max-width: 959px)';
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
export function LinePlayback({ fen, moves, explanation = '', label, markMove = false, initialStep, active, board, onFrame }: Props) {
  const frames = useMemo(() => playbackFrames(fen, moves, explanation, markMove), [fen, moves, explanation, markMove]);
  const last = frames.length - 1;
  const [step, setStep] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const bar = useRef<HTMLDivElement>(null);
  const emit = useRef(onFrame);
  emit.current = onFrame;
  const opened = useRef(false);

  const go = (next: number) => {
    bringBoardIntoView(board?.current);
    setStep(next);
    emit.current(frames[next]);
  };
  // A preview button opens the example at its step; the effect runs once per mount.
  useEffect(() => {
    if (opened.current || initialStep === undefined || !active) return;
    opened.current = true;
    const start = Math.min(initialStep, last);
    bringBoardIntoView(board?.current);
    setStep(start);
    emit.current(frames[start]);
  }, [initialStep, active, last, frames, board]);
  useEffect(() => {
    if (active) return;
    setStep(null);
    setPlaying(false);
  }, [active]);
  useEffect(() => {
    if (!playing || step === null || !active) return;
    const timer = window.setTimeout(() => {
      const next = step + 1;
      if (next > last) { setPlaying(false); return; }
      setStep(next);
      emit.current(frames[next]);
      // Stop where the example makes its point, so the player sees it before the line goes on.
      if (frames[next].focus.length || next === last) setPlaying(false);
    }, step === 0 ? PLAYBACK_START_MS : PLAYBACK_STEP_MS);
    return () => window.clearTimeout(timer);
  }, [playing, step, frames, last, active]);

  const shown = active && step !== null ? frames[step] : null;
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
    return () => { observer?.disconnect(); root.style.removeProperty(ROOM); };
  }, [fixed]);

  if (last === 0) return null;
  const atPoint = !playing && shown !== null && shown.focus.length > 0 && shown.step < last;
  const toggle = playing ? 'Pause' : shown === null || shown.step === last ? 'Play example' : 'Continue';
  return <div className="line-playback" role="group" aria-label={`Example: ${label}`} data-active={shown ? 'true' : undefined}>
    <div ref={bar} className="line-playback__bar">
      <p className="line-playback__status" role="status" aria-atomic="true">
        {shown === null ? `${last}-move example.`
          : shown.step === 0 ? `Start of the example. Move 0 of ${last}.`
            : `Move ${shown.step} of ${last}: ${shown.san}.`}
        {shown?.focus.map(item => <span key={item.square} className="line-playback__point"> {item.sentence}</span>)}
        {atPoint ? ' Paused here. Continue to see the rest.' : ''}
      </p>
      <div className="line-playback__controls">
        <Button variant={playing ? 'secondary' : 'primary'} onClick={() => {
          if (playing) { setPlaying(false); return; }
          if (shown === null || shown.step === last) go(0);
          else bringBoardIntoView(board?.current);
          setPlaying(true);
        }}>{toggle}</Button>
        <Button disabled={!shown || shown.step === 0} onClick={() => { setPlaying(false); go(shown!.step - 1); }}>Previous move</Button>
        <Button disabled={shown?.step === last} onClick={() => { setPlaying(false); go((shown?.step ?? 0) + 1); }}>Next move</Button>
        {shown && <Button onClick={() => { go(0); setPlaying(true); }}>Replay</Button>}
      </div>
    </div>
  </div>;
}
