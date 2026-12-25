import type { ReactNode, RefObject } from 'react';
import { Button } from './Primitives';
import { Icon } from './Icon';
import { MoveSheet, MoveSteps } from './PlayTable';
import { BoardWithPanel } from './Layout';
import type { Move } from 'chess.js';

export function PlayGameControls({ coach, timed, hintRef, confirmingResign, setConfirmingResign,
  keepPlayingButton, resigning, resign, actionBlocked, takeback, takebackBlocked, takingBack, resignButton }: {
  coach: boolean; timed: boolean; hintRef: (target: HTMLDivElement | null) => void;
  confirmingResign: boolean; setConfirmingResign: (confirming: boolean) => void;
  keepPlayingButton: RefObject<HTMLButtonElement | null>; resigning: boolean; resign: () => void;
  actionBlocked: boolean; takeback: () => void; takebackBlocked: boolean; takingBack: boolean;
  resignButton: RefObject<HTMLButtonElement | null>;
}) {
  const takebackRule = timed ? 'You can’t take back in a timed game.' : coach ? 'You can’t take back with coach questions on.' : undefined;
  return <div className="play-dock">
    {confirmingResign ? <div className="play-confirm" role="group" aria-label="Confirm resignation"
      onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); setConfirmingResign(false); } }}>
      <p>Resign this game?</p>
      <Button ref={keepPlayingButton} type="button" onClick={() => setConfirmingResign(false)} disabled={resigning}>Keep playing</Button>
      <Button type="button" className="play-confirm__resign" onClick={() => void resign()}
        disabled={actionBlocked}>
        {resigning ? 'Resigning…' : 'Resign game'}
      </Button>
    </div> : <div className="play-controls">
      <div className="play-hint-trigger" ref={hintRef} />
      <Button data-testid="takeback-btn" onClick={takeback} disabled={timed || coach || takebackBlocked}
        title={takebackRule} aria-describedby={takebackRule ? 'play-takeback-rule' : undefined}>
        {takingBack ? 'Taking back…' : 'Take back'}
      </Button>
      {takebackRule ? <span className="visually-hidden" id="play-takeback-rule">{takebackRule}</span> : null}
      <Button ref={resignButton} type="button" onClick={() => setConfirmingResign(true)}
        disabled={actionBlocked}>
        {resigning ? 'Resigning…' : 'Resign'}
      </Button>
    </div>}
    </div>;
}

export function PlayMoveNavigation({ moveCount, currentPly, showPly, flipped, flip }: {
  moveCount: number; currentPly: number; showPly: (ply: number) => void; flipped: boolean; flip: () => void;
}) {
  return <div className="play-move-navigation">
    <MoveSteps count={moveCount} current={currentPly} onSelect={showPly} />
    <Button iconOnly aria-label="Flip board" aria-pressed={flipped} onClick={flip}><Icon name="flip" /></Button>
  </div>;
}

export function PlayBoardLayout({ board, players, beside, panelLabel, hidden, children }: {
  board: ReactNode; players: ReactNode; beside: boolean; panelLabel: string; hidden?: boolean; children: ReactNode;
}) {
  return <BoardWithPanel className="play-game" panelLabel={panelLabel} hidden={hidden} board={<>
    {!beside && players}
    {board}
  </>}>
    <div className="play-side">
      {beside && players}
      {children}
    </div>
  </BoardWithPanel>;
}

export function PlayGame({ board, players, dock, beside, hidden, toolbar, beforeMoves, tools, toolsOpen,
  status, moves, currentPly, showPly, flipped, flip }: {
  board: ReactNode; players: ReactNode; dock: ReactNode; beside: boolean; hidden?: boolean; toolbar: ReactNode;
  beforeMoves: ReactNode; tools: ReactNode; toolsOpen: boolean; status: string; moves: Move[];
  currentPly: number; showPly: (ply: number) => void; flipped: boolean; flip: () => void;
}) {
  return <PlayBoardLayout board={board} players={players} beside={beside} hidden={hidden} panelLabel="Game and tools">
      {toolbar}
      <div className="play-center">
        <div className="play-messages">{beforeMoves}</div>
        <div className="play-score">
          <div className="play-sheet" inert={beside && toolsOpen} aria-hidden={beside && toolsOpen || undefined}>
            <span className="visually-hidden" aria-hidden="true" data-testid="session-info">Status: {status}</span>
            <MoveSheet moves={moves} current={currentPly} onSelect={showPly} testId="chessground-board-san-move-list" />
            <PlayMoveNavigation moveCount={moves.length} currentPly={currentPly} showPly={showPly} flipped={flipped} flip={flip} />
          </div>
          {tools}
        </div>
      </div>
      {beside && dock}
  </PlayBoardLayout>;
}
