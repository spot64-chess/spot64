import type { ReactNode, RefObject } from 'react';
import type { AnalysisTree } from './analysisTree';
import { EvaluationBar } from './EvaluationBar';
import { BoardWithPanel } from './Layout';
import { ReplayRail } from './ReplayRail';
import { useDeskHeight } from './useDeskHeight';
import { useBoardChrome } from '../boardChrome';
import './AnalysisDesk.css';

interface Props {
  /** Omitted when the app frame already follows the route. */
  chromeTitle?: string;
  desk: RefObject<HTMLDivElement | null>;
  board: (bar: ReactNode) => ReactNode;
  boardLabel?: string;
  probability: number | null;
  score: string | null;
  panes: ReactNode;
  panesLabel: string;
  replayLabel: string;
  replayRole?: 'group' | 'navigation';
  tree: AnalysisTree;
  selected: number;
  onSelect: (id: number) => void;
  flipped: boolean;
  onFlip: () => void;
  hidden?: boolean;
  paused?: boolean;
  turns?: readonly number[];
}

export function AnalysisDesk({ chromeTitle, desk, board, boardLabel, probability, score, panes, panesLabel, replayLabel, replayRole = 'group',
  tree, selected, onSelect, flipped, onFlip, hidden = false, paused = false, turns }: Props) {
  useDeskHeight(desk);
  useBoardChrome(hidden || !chromeTitle ? null : { title: chromeTitle, desk: true });
  return <BoardWithPanel ref={desk} className="analysis-desk" panelLabel={panesLabel} board={<>
    <EvaluationBar probability={probability} label={score} />
    <div className="analysis-desk__position" role={boardLabel ? 'region' : undefined} aria-label={boardLabel}>
      {board(<ReplayRail role={replayRole} aria-label={replayLabel} tree={tree} selected={selected} onSelect={onSelect}
        flipped={flipped} onFlip={onFlip} paused={paused} turns={turns} />)}
    </div>
  </>}>
    <div className="analysis-table">{panes}</div>
  </BoardWithPanel>;
}
