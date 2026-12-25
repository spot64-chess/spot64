import type { Dispatch, ReactNode, RefObject, SetStateAction } from 'react';
import type { PlayAssistanceMode, PlayAssistanceRead } from '../api/types';
import { Button, Panel } from './Primitives';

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

export function PlayMoveChecks({ guardToggle, guardCancel, guardEnabled, setGuardEnabled, movePending,
  resigning, takingBack, clearAssistance, browsing, online, assistanceBlocked, assistance, candidateMoves,
  setCandidateMoves, legalCandidates, gradeMoves, assistanceError, commitProtectedMove, moveNumber, timed }: {
  guardToggle: RefObject<HTMLInputElement | null>; guardCancel: RefObject<HTMLButtonElement | null>;
  guardEnabled: boolean; setGuardEnabled: (enabled: boolean) => void; movePending: boolean; resigning: boolean;
  takingBack: boolean; clearAssistance: () => void; browsing: boolean; online: boolean; assistanceBlocked: boolean;
  assistance: AssistanceState | null; candidateMoves: string[]; setCandidateMoves: Dispatch<SetStateAction<string[]>>;
  legalCandidates: { move: string; san: string }[]; gradeMoves: (mode: PlayAssistanceMode, moves: string[]) => void;
  assistanceError: ReactNode; commitProtectedMove: (move: string, state: AssistanceState) => void;
  moveNumber: string; timed: boolean;
}) {
  return <Panel title="Move assistance" aria-label="Move assistance" className="play-assist">
    <label>
      <input ref={guardToggle} type="checkbox" checked={guardEnabled} disabled={movePending || resigning || takingBack}
        onChange={event => { clearAssistance(); setGuardEnabled(event.target.checked); }} />
      Blunder guard
    </label>
    {browsing ? <p role="status">Go to the latest move to ask for help.</p> : null}
    {!online && guardEnabled ? <p role="status">Turn off blunder guard to move offline.</p> : null}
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
    {assistance?.pending ? <p role="status" aria-live="polite">
      Checking your {assistance.mode === 'guard' ? 'move' : 'moves'}…
    </p> : null}
    {assistanceError ? <p role="alert">{assistanceError}</p> : null}
    {assistance && !assistance.pending && assistance.mode === 'candidates' ? <ul aria-label="Candidate grades">
      {assistance.result.grades.map(grade => <li key={grade.move}>
        <strong>{moveNumber}{grade.san}: {grade.band === 'sound' ? 'good move' : grade.band}</strong>
        {' '}<Button type="button" disabled={assistanceBlocked}
          onClick={() => void commitProtectedMove(grade.move, assistance)}>Play {grade.san}</Button>
      </li>)}
    </ul> : null}
    {assistance && !assistance.pending && assistance.mode === 'guard' ? <div role="alertdialog" className="play-warning"
      aria-label="Blunder warning" aria-describedby="play-blunder-warning" onKeyDown={event => {
        if (event.key === 'Escape') { clearAssistance(); guardToggle.current?.focus(); }
      }}>
      <p id="play-blunder-warning"><strong>{moveNumber}{assistance.result.grades[0].san} is a blunder.</strong></p>
      <Button ref={guardCancel} type="button" variant="primary" onClick={() => { clearAssistance(); guardToggle.current?.focus(); }}>Cancel</Button>
      <Button type="button" disabled={assistanceBlocked}
        onClick={() => void commitProtectedMove(assistance.result.grades[0].move, assistance)}>Play anyway</Button>
    </div> : null}
    <details className="play-how">
      <summary>How this works</summary>
      {timed ? <p>In a timed game, you cannot take back, and asking for help does not stop your clock.</p> : null}
      <p>Moves you check or play with a hint don’t count as good moves, even after a take back.</p>
      <p>Blunder guard asks before you play a blunder.</p>
      <p>Choose up to three moves to check before you play.</p>
      <p>Turn on “Count the meters as a hint” to count a reading on your turn.</p>
    </details>
  </Panel>;
}
