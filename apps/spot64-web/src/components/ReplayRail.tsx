import { useEffect, useMemo, useRef, useState, type ComponentPropsWithoutRef, type CSSProperties } from 'react';
import { readReplaySpeed, REPLAY_SPEED_OPTIONS, saveReplaySpeed, type ReplaySpeed } from '../boardAppearance';
import { analysisLineEnd, analysisMoveLabel, analysisReplay, type AnalysisTree } from './analysisTree';
import { BoardIcon, type BoardIconName } from './BoardIcon';
import { Button } from './Primitives';

const speedOf = (value: ReplaySpeed) => REPLAY_SPEED_OPTIONS.find(option => option.value === value)!;

interface Props extends Omit<ComponentPropsWithoutRef<'div'>, 'onSelect'> {
  tree: AnalysisTree;
  selected: number;
  onSelect: (id: number) => void;
  flipped: boolean;
  onFlip: () => void;
  engineOn: boolean;
  onEngine: () => void;
  moreOpen: boolean;
  onMore: () => void;
  /** A review's turning points, as node ids on the game's line. Without them there is no Auto speed. */
  turns?: readonly number[];
  /** The turning points either side of the selected move. */
  turn?: { previous: number | null; next: number | null };
}

/** The slim bar right under the board. At phone width it is the toolbar at the foot of the window. */
export function ReplayRail({ tree, selected, onSelect, flipped, onFlip, engineOn, onEngine, moreOpen, onMore, turns, turn, ...group }: Props) {
  const { parent, children } = tree.nodes[selected];
  const { path, selectedPly } = useMemo(() => analysisReplay(tree, selected), [tree, selected]);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(readReplaySpeed);
  // Auto needs turning points to stop at; without them it plays at 2×.
  const pace = speed === 'auto' && !turns ? '2x' : speed;
  const stops = useMemo(() => new Set(turns), [turns]);
  const next = children[0];
  const step = useRef(onSelect);
  useEffect(() => { step.current = onSelect; });
  useEffect(() => {
    if (!playing) return;
    if (next === undefined) { setPlaying(false); return; }
    // Auto slows down for the move that reaches a turning point, and stops there.
    const stop = pace === 'auto' && stops.has(next);
    const timer = window.setTimeout(() => {
      step.current(next);
      if (stop) setPlaying(false);
    }, speedOf(stop ? '1x' : pace).ms);
    return () => window.clearTimeout(timer);
  }, [playing, next, pace, stops]);
  const changeSpeed = () => {
    const choices = REPLAY_SPEED_OPTIONS.map(option => option.value).filter(value => turns || value !== 'auto');
    const chosen = choices[(choices.indexOf(pace) + 1) % choices.length];
    setSpeed(chosen);
    // If storage is denied, the choice lasts for this visit.
    saveReplaySpeed(chosen);
  };
  const go = (to: number) => { setPlaying(false); onSelect(to); };
  const key = (name: BoardIconName & ('First' | 'Previous' | 'Next' | 'Last'), shortcut: string, to: number | null | undefined) =>
    <Button data-step={name} disabled={to === null || to === undefined} title={`${name} (${shortcut})`} onClick={() => go(to!)}>
      <BoardIcon name={name} /><span className="visually-hidden">{name}</span>
    </Button>;
  const turnKey = (side: 'previous' | 'next', to: number | null | undefined) => {
    const name = `${side === 'previous' ? 'Previous' : 'Next'} turning point`;
    return <Button data-turn={side} className="replay-rail__tool" disabled={to === null || to === undefined} title={`${name} (${side === 'previous' ? 'P' : 'N'})`} onClick={() => go(to!)}>
      <BoardIcon name={side === 'previous' ? 'previousTurn' : 'nextTurn'} /><span className="visually-hidden">{name}</span>
    </Button>;
  };
  const last = Math.max(1, path.length - 1);
  // A mark on the slider for each turning point on the line shown; the thumb's centre travels 9px in from each end.
  const marks = (turns ?? []).filter(id => path[id] === id).map(id => id / last)
    .map(share => `linear-gradient(var(--brass-2), var(--brass-2)) calc(${8 - 16 * share}px + ${100 * share}%) 50% / 2px 12px no-repeat`);
  return <div role="group" {...group} className="replay-rail" data-turns={turns ? '' : undefined}>
    {key('First', 'Home', parent === null ? null : 0)}
    {key('Previous', '←', parent)}
    {key('Next', '→', next)}
    {key('Last', 'End', children.length ? analysisLineEnd(tree, selected) : null)}
    <input type="range" className="replay-rail__slider" aria-label="Move on the board" min={0} max={last} value={selectedPly}
      disabled={path.length < 2} aria-valuetext={analysisMoveLabel(tree, selected)}
      style={{ '--share': `${100 * selectedPly / last}%`, '--marks': marks.join(', ') || undefined } as CSSProperties}
      onChange={event => go(path[Number(event.target.value)])} />
    {turns && turnKey('previous', turn?.previous)}
    {turns && turnKey('next', turn?.next)}
    <Button data-tool="flip" className="replay-rail__tool" aria-pressed={flipped} aria-label="Flip board" title="Flip board" onClick={onFlip}><BoardIcon name="flip" /></Button>
    <Button data-tool="play" className="replay-rail__tool" aria-pressed={playing} aria-label="Autoplay" title="Autoplay" disabled={!playing && next === undefined}
      onClick={() => setPlaying(on => !on)}><BoardIcon name={playing ? 'pause' : 'play'} /></Button>
    <Button data-tool="speed" className="replay-rail__tool" aria-label={`Replay speed ${speedOf(pace).label}`} title="Replay speed" onClick={changeSpeed}>
      {speedOf(pace).label}
    </Button>
    <Button className="replay-rail__phone" aria-pressed={engineOn} aria-label="Engine lines" onClick={onEngine}><BoardIcon name="engine" /></Button>
    <Button className="replay-rail__phone" aria-expanded={moreOpen} aria-label="More" onClick={onMore}><BoardIcon name="more" /></Button>
  </div>;
}
