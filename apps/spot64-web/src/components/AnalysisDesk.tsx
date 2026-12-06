import { useMemo, useRef, useState, type ReactNode } from 'react';
import { analysisReplay, type AnalysisTree } from './analysisTree';
import { EvaluationBar } from './EvaluationBar';
import { Panel } from './Primitives';
import { ReplayRail } from './ReplayRail';
import { useDeskHeight } from './useDeskHeight';
import { useBoardChrome } from '../boardChrome';
import { useShortcuts } from './useShortcuts';
import { turningPointSteps } from './turningPoints';
import './AnalysisDesk.css';

interface Props {
  /** The name of the game or the screen, for the slim header at phone width. */
  title: string;
  /** The board, with the bar that belongs under it. */
  board: (bar: ReactNode, flipped: boolean) => ReactNode;
  boardLabel?: string;
  probability: number | null;
  score: string | null;
  /** The panes beside the board, from top to bottom. */
  panes: ReactNode;
  panesLabel: string;
  replayLabel: string;
  replayRole?: 'group' | 'navigation';
  tree: AnalysisTree;
  selected: number;
  onSelect: (id: number) => void;
  engineOn: boolean;
  onEngine: () => void;
  /** The panel on the left: what the player reads beside the game. */
  panel?: ReactNode;
  /** Tools of the position. At phone width they open from More. */
  tools: ReactNode;
  hidden?: boolean;
  /** A short panel that follows the panes beside the board, so the board can take the window's height. */
  panelBeside?: boolean;
  /** A review's turning points, as node ids on the game's line. */
  turns?: readonly number[];
}

/** One layout for review and analysis: the panel, the board with its bars, and the notation with the engine. */
export function AnalysisDesk({ title, board, boardLabel, probability, score, panes, panesLabel, replayLabel, replayRole = 'group',
  tree, selected, onSelect, engineOn, onEngine, panel, tools, hidden = false, panelBeside = false, turns }: Props) {
  const desk = useRef<HTMLDivElement>(null);
  const [flipped, setFlipped] = useState(false);
  const [more, setMore] = useState(false);
  useDeskHeight(desk);
  const turn = useMemo(() => turns && turningPointSteps(turns, selected, analysisReplay(tree, selected).selectedPly), [turns, tree, selected]);
  const shortcuts = useShortcuts([
    { key: 'f', run: () => setFlipped(value => !value), disabled: hidden },
    { key: 'e', run: onEngine, disabled: hidden },
    { key: '/', run: () => desk.current?.querySelector<HTMLElement>('[aria-label="Type a move"]')?.click(), disabled: hidden },
    { key: 'p', run: () => onSelect(turn!.previous!), disabled: hidden || turn?.previous == null },
    { key: 'n', run: () => onSelect(turn!.next!), disabled: hidden || turn?.next == null },
  ]);
  useBoardChrome(hidden ? null : { title, desk: true });
  const deskPanel = <div className="analysis-desk__panel">
    {panel}
    <div className="analysis-desk__tools">{tools}<KeyHelp letters={shortcuts.enabled} onLettersChange={shortcuts.change} turns={turns !== undefined} /></div>
  </div>;
  return <div className="board-workspace analysis-desk" ref={desk} data-more={more || undefined} data-panel={panelBeside ? 'beside' : undefined} onKeyDown={event => {
    if (event.key !== 'Escape' || !more) return;
    setMore(false);
    desk.current?.querySelector<HTMLElement>('[aria-label="More"]')?.focus();
  }}>
    <div className="analysis-desk__table">
      <section className="board-workspace__board" aria-label={boardLabel}>
        <EvaluationBar probability={probability} label={score} />
        {board(<ReplayRail role={replayRole} aria-label={replayLabel} tree={tree} selected={selected} onSelect={onSelect}
          flipped={flipped} onFlip={() => setFlipped(value => !value)} engineOn={engineOn} onEngine={onEngine}
          moreOpen={more} onMore={() => setMore(open => !open)} turns={turns} turn={turn} />, flipped)}
      </section>
      <div className="board-workspace__side">
        <Panel className="analysis-table" aria-label={panesLabel}>{panes}</Panel>
        {panelBeside && deskPanel}
      </div>
    </div>
    {!panelBeside && deskPanel}
  </div>;
}

/** The keys of the screen, folded behind one line. */
function KeyHelp({ letters, onLettersChange, turns }: { letters: boolean; onLettersChange: (on: boolean) => void; turns: boolean }) {
  return <details className="review-rules key-help">
    <summary>Keyboard</summary>
    <dl>
      <div><dt><kbd>←</kbd> <kbd>→</kbd></dt><dd>previous and next move</dd></div>
      <div><dt><kbd>Home</kbd> <kbd>End</kbd></dt><dd>start and end of the line</dd></div>
      <div><dt><kbd>↓</kbd> <kbd>↑</kbd></dt><dd>into and out of a variation</dd></div>
      {letters && <>
        <div><dt><kbd>F</kbd></dt><dd>flip the board</dd></div>
        <div><dt><kbd>E</kbd></dt><dd>engine on or off</dd></div>
        <div><dt><kbd>/</kbd></dt><dd>type a move</dd></div>
        {turns && <div><dt><kbd>P</kbd> <kbd>N</kbd></dt><dd>previous and next turning point</dd></div>}
      </>}
    </dl>
    <label><input type="checkbox" checked={letters} onChange={event => onLettersChange(event.target.checked)} /> Single-key shortcuts</label>
  </details>;
}
