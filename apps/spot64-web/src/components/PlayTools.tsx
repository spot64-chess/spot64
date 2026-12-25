import { useSyncExternalStore, type Dispatch, type ReactNode, type RefObject, type SetStateAction } from 'react';
import { isDesktop } from '../platform';
import type { PlayAssistanceMode, PlayAssistanceRead } from '../api/types';
import { Button, Dialog } from './Primitives';
import { Rules } from './Study';

export interface AssistanceSource {
  sessionId: string;
  playerId: string;
  fen: string;
  revision: number;
  clockVersion?: number;
}

export type AssistanceState = {
  source: AssistanceSource;
  mode: PlayAssistanceMode;
} & ({ pending: true } | { pending: false; result: PlayAssistanceRead });

export function PlayMoveChecks({ guardToggle, guardEnabled, setGuardEnabled, movePending,
  resigning, takingBack, clearAssistance, browsing, assistanceBlocked, assistance, candidateMoves,
  setCandidateMoves, legalCandidates, gradeMoves, assistanceError, commitProtectedMove, moveNumber }: {
  guardToggle: RefObject<HTMLInputElement | null>;
  guardEnabled: boolean; setGuardEnabled: (enabled: boolean) => void; movePending: boolean; resigning: boolean;
  takingBack: boolean; clearAssistance: () => void; browsing: boolean; assistanceBlocked: boolean;
  assistance: AssistanceState | null; candidateMoves: string[]; setCandidateMoves: Dispatch<SetStateAction<string[]>>;
  legalCandidates: { move: string; san: string }[]; gradeMoves: (mode: PlayAssistanceMode, moves: string[]) => void;
  assistanceError: ReactNode; commitProtectedMove: (move: string, state: AssistanceState) => void;
  moveNumber: string;
}) {
  return <section className="play-assist" aria-labelledby="play-check-title">
    <label>
      <input ref={guardToggle} type="checkbox" checked={guardEnabled} disabled={movePending || resigning || takingBack}
        onChange={event => { clearAssistance(); setGuardEnabled(event.target.checked); }} />
      Blunder guard
    </label>
    {browsing ? <p role="status">Go to the latest move to ask for help.</p> : null}
    <h3 id="play-check-title">Check my moves</h3>
    <label>Add candidate move
      <select aria-label="Add candidate move" value="" disabled={assistanceBlocked || assistance?.pending || candidateMoves.length >= 3}
        onChange={event => {
          const move = event.target.value;
          if (!move || candidateMoves.includes(move) || candidateMoves.length >= 3) return;
          clearAssistance();
          setCandidateMoves(previous => [...previous, move]);
        }}>
        <option value="">Choose…</option>
        {legalCandidates.filter(candidate => !candidateMoves.includes(candidate.move)).map(candidate =>
          <option key={candidate.move} value={candidate.move}>{candidate.san}</option>)}
      </select>
    </label>
    {candidateMoves.length > 0 ? <ul aria-label="Selected candidates">
      {candidateMoves.map(move => <li key={move}>
        {legalCandidates.find(candidate => candidate.move === move)?.san}
        {' '}<Button type="button" disabled={movePending || assistance?.pending}
          onClick={() => { clearAssistance(); setCandidateMoves(previous => previous.filter(value => value !== move)); }}>
          Remove {legalCandidates.find(candidate => candidate.move === move)?.san}
        </Button>
      </li>)}
    </ul> : null}
    <Button type="button" disabled={assistanceBlocked || assistance?.pending || candidateMoves.length === 0}
      onClick={() => void gradeMoves('candidates', candidateMoves)}>Check moves</Button>
    {candidateMoves.length > 0 || assistance ? <Button type="button" disabled={movePending}
      onClick={() => { clearAssistance(); setCandidateMoves([]); }}>
      {assistance?.pending ? 'Cancel check' : 'Clear moves'}
    </Button> : null}
    {assistance?.pending && assistance.mode === 'candidates' ? <p role="status" aria-live="polite">
      Checking your moves…
    </p> : null}
    {assistanceError ? <p role="alert">{assistanceError}</p> : null}
    {assistance && !assistance.pending && assistance.mode === 'candidates' ? <ul aria-label="Candidate grades">
      {assistance.result.grades.map(grade => <li key={grade.move}>
        <strong>{moveNumber}{grade.san}: {grade.band === 'sound' ? 'good move' : grade.band}</strong>
        {' '}<Button type="button" disabled={assistanceBlocked}
          onClick={() => void commitProtectedMove(grade.move, assistance)}>Play {grade.san}</Button>
      </li>)}
    </ul> : null}
  </section>;
}

export function PlayGuardWarning({ assistance, moveNumber, guardCancel, blocked, onPlay, onCancel }: {
  assistance: Extract<AssistanceState, { pending: false }>; moveNumber: string;
  guardCancel: RefObject<HTMLButtonElement | null>; blocked: boolean;
  onPlay: (move: string, assistance: AssistanceState) => void; onCancel: () => void;
}) {
  const grade = assistance.result.grades[0];
  return <div role="alertdialog" className="play-warning" aria-label="Blunder warning" aria-describedby="play-blunder-warning"
    onKeyDown={event => { if (event.key === 'Escape') onCancel(); }}>
    <p id="play-blunder-warning"><strong>{moveNumber}{grade.san} is a blunder.</strong></p>
    <Button ref={guardCancel} variant="primary" onClick={onCancel}>Cancel</Button>
    <Button disabled={blocked} onClick={() => onPlay(grade.move, assistance)}>Play anyway</Button>
  </div>;
}

/** On a phone the tools are a sheet over the board, so a new game never starts with them open. */
export const toolsCoverBoard = () => !isDesktop() && window.innerWidth < 768;
function watchViewport(change: () => void) {
  window.addEventListener('resize', change);
  return () => window.removeEventListener('resize', change);
}

export function PlayTools({ id, open, timed, onClose, children }: {
  id: string; open: boolean; timed: boolean; onClose: () => void; children: ReactNode;
}) {
  const sheet = useSyncExternalStore(watchViewport, toolsCoverBoard);
  const contents = <div className="play-tools__body">
    {children}
    <Rules>
      {timed && <p>Asking for help does not stop your clock.</p>}
      <p>Moves you check or play with a hint don’t count as good moves, even after a take back.</p>
      <p>Blunder guard asks before you play a blunder.</p>
      <p>Choose up to three moves to check before you play.</p>
      <p>Turn on “Count the meters as a hint” to count a reading on your turn.</p>
    </Rules>
  </div>;
  return sheet ? <Dialog id={id} title="Tools" className="play-tools-sheet" open={open} onClose={onClose}>{contents}</Dialog>
    : <section id={id} aria-label="Tools" className="play-tools" hidden={!open}
      onKeyDown={event => { if (event.key === 'Escape') onClose(); }}>
      {contents}
    </section>;
}
