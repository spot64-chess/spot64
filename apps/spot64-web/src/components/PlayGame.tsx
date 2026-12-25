import type { RefObject } from 'react';
import { Button } from './Primitives';
import { Icon } from './Icon';
import { MoveSteps } from './PlayTable';

export function PlayGameControls({ active, coach, moveCount, currentPly, showPly, confirmingResign,
  setConfirmingResign, keepPlayingButton, resigning, resign, actionBlocked, flipped, flip, takeback, takebackBlocked,
  takingBack, resignButton }: {
  active: boolean; coach: boolean; moveCount: number; currentPly: number; showPly: (ply: number) => void;
  confirmingResign: boolean; setConfirmingResign: (confirming: boolean) => void;
  keepPlayingButton: RefObject<HTMLButtonElement | null>; resigning: boolean; resign: () => void;
  actionBlocked: boolean; flipped: boolean; flip: () => void; takeback: () => void;
  takebackBlocked: boolean; takingBack: boolean; resignButton: RefObject<HTMLButtonElement | null>;
}) {
  return <div className="play-dock">
    <MoveSteps count={moveCount} current={currentPly} onSelect={showPly} />
    {active && confirmingResign ? <div className="play-confirm" role="group" aria-label="Confirm resignation"
      onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); setConfirmingResign(false); } }}>
      <p>Resign this game?</p>
      <Button ref={keepPlayingButton} type="button" onClick={() => setConfirmingResign(false)} disabled={resigning}>Keep playing</Button>
      <Button type="button" className="play-confirm__resign" onClick={() => void resign()}
        disabled={actionBlocked}>
        {resigning ? 'Resigning…' : 'Resign game'}
      </Button>
    </div> : <div className="play-controls">
      <Button type="button" title="Flip board" aria-pressed={flipped} onClick={flip}><Icon name="flip" /><span>Flip board</span></Button>
      {active && !coach && <Button type="button"
        data-testid="takeback-btn" onClick={() => void takeback()}
        disabled={takebackBlocked}>
        <Icon name="takeback" /><span>{takingBack ? 'Taking back…' : 'Take back'}</span>
      </Button>}
      {active && <Button ref={resignButton} type="button" onClick={() => setConfirmingResign(true)}
        disabled={actionBlocked}>
        <Icon name="resign" /><span>{resigning ? 'Resigning…' : 'Resign'}</span>
      </Button>}
    </div>}
    </div>;
}
