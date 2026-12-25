import { useCallback, useRef, useState } from 'react';
import { ApiClient } from '../api/client';
import { readPlayHealth, readPlayHealthCounts, savePlayHealth, savePlayHealthCounts } from '../healthPanel';
import { HealthHintRecordingError } from '../errorWords';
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
export function PlayHealth({ playerId, sessionId, fen, previousFen, learner, learnerToMove, browsing = false, open = true }: {
  playerId: string;
  sessionId: string;
  fen: string;
  previousFen: string | null;
  learner: 'white' | 'black' | undefined;
  learnerToMove: boolean;
  /** An earlier position is on the board; the meters keep reading the live one. */
  browsing?: boolean;
  open?: boolean;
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
    const write = (async () => {
      try {
        await ApiClient.recordHealthHint(sessionId, playerId, fen);
      } catch (error) {
        writes.current.delete(key);
        throw new HealthHintRecordingError(error);
      }
    })();
    writes.current.set(key, write);
    return write;
  }, [sessionId, playerId, fen]);

  return <Panel title="Position meters" aria-label="Position meters" className="play-health">
    <label><input type="checkbox" checked={shown} data-testid="play-health-setting" onChange={event => {
      setShown(event.target.checked);
      setSaveError(!savePlayHealth(event.target.checked));
    }} /> Show position meters</label>
    <label><input type="checkbox" checked={counted} data-testid="play-health-counts" onChange={event => {
      setCounted(event.target.checked);
      setSaveError(!savePlayHealthCounts(event.target.checked));
    }} /> Count the meters as a hint</label>
    {saveError ? <StatusLine kind="error">Your choice lasts until you leave Play.</StatusLine> : null}
    {shown && open && browsing ? <p role="status">The meters show the latest position.</p> : null}
    {/* The key drops a reading from before counting was turned on, or from another game. */}
    {shown && open && <PositionHealthPanel key={`${sessionId}:${counted}`} fen={fen} previousFen={previousFen} learner={learner}
      beforeReveal={counted && learnerToMove ? countReading : undefined} />}
  </Panel>;
}
