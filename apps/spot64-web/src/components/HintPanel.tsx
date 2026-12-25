import { errorNotice } from './ErrorNotice';
import type { ReactNode, RefObject } from 'react';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { LinePlayback } from './LinePlayback';
import { hintMarks, type PlaybackFrame } from './playbackFrames';
import { ApiClient } from '../api/client';
import type { InsightStep, PositionInsight, Visualization } from '../api/types';
import { Button, Panel } from './Primitives';

export interface HintPreview { sourceFen: string; fen: string; visualizations: Visualization[]; example?: boolean }

export function HintPanel({ playerId, sessionId, fen, disabled = false, onPreview, onRecorded, board, buttonContainer }: {
  playerId: string; sessionId?: string; fen: string; disabled?: boolean;
  /** The game board the candidate examples drive. */
  board?: RefObject<HTMLElement | null>;
  /** Place the trigger with the game controls while keeping the hint beside the board. */
  buttonContainer?: HTMLElement | null;
  onPreview: (preview: HintPreview | null) => void;
  /** The server has recorded a hint for this session, also when its text is no longer shown. */
  onRecorded?: (sessionId: string) => void;
}) {
  const [result, setResult] = useState<InsightStep | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  const [selection, setSelection] = useState<{ candidate: number; step: number } | null>(null);
  const generation = useRef(0);
  /** The marks of the last hint that has any: a later hint in words alone leaves the board as it was. */
  const marks = useRef<Visualization[]>([]);
  const hintButton = useRef<HTMLButtonElement>(null);
  const restoreFocus = useRef(false);
  const requestFocus = useRef(false);
  const hintDetails = useRef<HTMLDivElement>(null);
  // The Hint button is disabled while a request runs, so focus falls to <body>.
  // Restore it before paint: with a passive effect the hint text shows first,
  // and an Escape pressed then reaches <body>, not the panel, and is lost.
  useLayoutEffect(() => {
    if (!busy && requestFocus.current) {
      requestFocus.current = false;
      if (document.activeElement !== document.body && document.activeElement !== hintButton.current) return;
      if (result?.step === 3) hintDetails.current?.focus();
      else hintButton.current?.focus();
    }
  }, [busy, result]);
  const close = () => {
    restoreFocus.current = true;
    marks.current = [];
    setResult(null); setSelection(null); onPreview(null);
  };
  useLayoutEffect(() => {
    if (!result && restoreFocus.current) {
      restoreFocus.current = false;
      hintButton.current?.focus();
    }
  }, [result]);
  useEffect(() => {
    generation.current += 1;
    requestFocus.current = false;
    marks.current = [];
    setResult(null); setSelection(null); setError(null); setBusy(false); onPreview(null);
    return () => { generation.current += 1; };
  }, [fen, sessionId, playerId, disabled, onPreview]);
  const arrows = (insight: PositionInsight): Visualization[] => {
    const visuals: Visualization[] = insight.visualizations.filter(v => v.command !== 'draw_arrow');
    insight.candidates.slice(0, 3).forEach(candidate => {
      visuals.push({ command: 'draw_arrow', description: candidate.san,
        origin: candidate.move.slice(0, 2), target: candidate.move.slice(2, 4) });
    });
    return visuals;
  };
  const request = async () => {
    requestFocus.current = document.activeElement === hintButton.current;
    const requestGeneration = ++generation.current;
    const step = Math.min((result?.step ?? 0) + 1, 3) as 1 | 2 | 3;
    setBusy(true); setError(null);
    try {
      const insight = await ApiClient.getPositionInsight(sessionId
        ? { player_id: playerId, play_session_id: sessionId, step } : { player_id: playerId, fen, step });
      if (sessionId) onRecorded?.(sessionId);
      if (requestGeneration !== generation.current) return;
      if (insight.step === 3 && insight.fen !== fen) { setError('The game position changed. Request a new hint.'); return; }
      setResult(insight); setSelection(null);
      const own = insight.step === 3 ? arrows(insight) : insight.visualizations.length ? insight.visualizations : hintMarks(fen, insight.text);
      if (own.length) marks.current = own;
      onPreview({ sourceFen: fen, fen, visualizations: marks.current });
    } catch (failure) {
      if (requestGeneration === generation.current) setError(errorNotice(failure, 'get a hint'));
    } finally { if (requestGeneration === generation.current) setBusy(false); }
  };
  // The example plays on a copy: the game position stays as it is.
  const show = (candidate: number, frame: PlaybackFrame) => {
    if (!result || result.step !== 3) return;
    const item = result.candidates[candidate];
    setSelection({ candidate, step: frame.step });
    onPreview({ sourceFen: fen, fen: frame.fen, example: true, visualizations: frame.step
      ? [...item.visualizations.filter(v => v.command !== 'draw_arrow'), ...frame.marks] : arrows(result) });
  };
  const button = <Button variant={disabled ? 'secondary' : 'primary'} ref={hintButton} type="button" disabled={disabled || busy || result?.step === 3} onClick={() => void request()}>{busy ? 'Finding hints…' : 'Hint'}</Button>;
  return <Panel className="hint-panel" aria-label="Position hints" onKeyDown={event => {
    if (event.key === 'Escape' && result) { event.preventDefault(); close(); }
  }}>
    {buttonContainer === undefined ? button : buttonContainer ? createPortal(button, buttonContainer) : null}
    {error && <p role="alert">{error}</p>}
    <div role="status" aria-atomic="true">{result && !disabled && result.step !== 3 ? <p>{result.text}</p> : null}</div>
    {result && !disabled && <div ref={hintDetails} tabIndex={-1} role="region" aria-label="Hint details">
      {result.step === 3 && <>
      <p>Explore a line without playing a move.</p>
      <ol>{result.candidates.slice(0, 3).map((candidate, index) => <li key={candidate.move}>
        <strong>{index + 1}. {candidate.san}</strong>
        {candidate.reasons.length ? <ul>{candidate.reasons.map((reason, i) => <li key={i}>{reason.description}</li>)}</ul> : null}
        <Button type="button" aria-label={`Show line for ${candidate.san}`} aria-expanded={selection?.candidate === index}
          onClick={() => setSelection({ candidate: index, step: 1 })}>Show line</Button>
        {selection?.candidate === index && <LinePlayback key={`${result.fen}-${index}`} fen={result.fen} moves={candidate.line}
          explanation={[candidate.san, ...candidate.reasons.flatMap(reason => [reason.description, ...reason.squares])].join(' ')}
          label={`Candidate ${index + 1}`} board={board} markMove initialStep={1} active onFrame={frame => show(index, frame)}
          onStop={() => { setSelection(null); onPreview({ sourceFen: fen, fen, visualizations: arrows(result) }); }} />}
      </li>)}</ol>
      <Button type="button" onClick={() => { setSelection(null); onPreview({ sourceFen: fen, fen, visualizations: arrows(result) }); }}>Return to game position</Button>
      </>}
      <Button type="button" onClick={close}>Close hints</Button>
    </div>}
  </Panel>;
}
