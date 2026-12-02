import { useCallback, useRef, useState } from 'react';
import { ApiClient } from '../api/client';
import type { AssistanceMode } from '../api/types';
import { readPlayHealth, readPlayHealthCounts, savePlayHealth, savePlayHealthCounts } from '../healthPanel';
import { PositionHealthPanel } from './PositionHealthPanel';
import { Panel, StatusLine } from './Primitives';

/**
 * Health meters during play: a level of help below the first hint.
 * The meters show factor health and its change, never a move or a square.
 * Reading them counts as the first hint level only when the learner turns
 * that on. Then, with the learner to move, the meters show only after the
 * server has recorded the position, and a position whose reading fails is
 * not recorded.
 */
export function PlayHealth({ playerId, sessionId, fen, previousFen, learner, learnerToMove, browsing = false, onAssistance }: {
  playerId: string;
  sessionId: string;
  fen: string;
  previousFen: string | null;
  learner: 'white' | 'black' | undefined;
  learnerToMove: boolean;
  /** An earlier position is on the board; the meters keep reading the live one. */
  browsing?: boolean;
  onAssistance: (sessionId: string, modes: AssistanceMode[]) => void;
}) {
  const [shown, setShown] = useState(readPlayHealth);
  const [counted, setCounted] = useState(readPlayHealthCounts);
  const [saveError, setSaveError] = useState(false);
  // One write per position: a write still running, or done, is shared. A failed one can run again.
  const writes = useRef(new Map<string, Promise<void>>());

  // Runs when the reading for this position has arrived, before its meters show.
  const countReading = useCallback((): Promise<void> => {
    const key = `${sessionId}:${fen}`;
    const started = writes.current.get(key);
    if (started) return started;
    const write = ApiClient.recordHealthHint(sessionId, playerId, fen).then(
      read => { onAssistance(sessionId, read.assistance_modes); },
      (error: unknown) => {
        writes.current.delete(key);
        throw new Error('The meters stay hidden because this position could not be counted as a hint.', { cause: error });
      });
    writes.current.set(key, write);
    return write;
  }, [sessionId, playerId, fen, onAssistance]);

  return <Panel title="Health meters" aria-label="Health meters" className="play-health">
    <label><input type="checkbox" checked={shown} data-testid="play-health-setting" onChange={event => {
      setShown(event.target.checked);
      setSaveError(!savePlayHealth(event.target.checked));
    }} /> Show health meters</label>
    <label><input type="checkbox" checked={counted} data-testid="play-health-counts" onChange={event => {
      setCounted(event.target.checked);
      setSaveError(!savePlayHealthCounts(event.target.checked));
    }} /> Count the meters as a hint</label>
    {saveError ? <StatusLine kind="error">Changed for this session. Your browser did not allow saving the preference.</StatusLine> : null}
    {shown && browsing ? <p role="status">The meters read the live position, not the earlier one on the board.</p> : null}
    {/* The key drops a reading from before counting was turned on, or from another game. */}
    {shown && <PositionHealthPanel key={`${sessionId}:${counted}`} fen={fen} previousFen={previousFen} learner={learner}
      beforeReveal={counted && learnerToMove ? countReading : undefined} />}
    <details className="play-how">
      <summary>How this works</summary>
      <p>Subtler than a hint: how each side's king safety, material and other factors stand, and whether they rose or fell. The meters never name a move or a square.</p>
      <p>Off by default: the meters do not count as a hint. When on, every position you see them on your move counts as the first hint level.</p>
    </details>
  </Panel>;
}
