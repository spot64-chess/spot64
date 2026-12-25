import { Chess } from 'chess.js';
import { useEffect, useRef, useState } from 'react';
import { FoundationsApi } from '../api/foundations';
import type { CheckpointAnswerRead, CheckpointAttemptRead, CheckpointPositionRead } from '../api/types';
import { FOUNDATIONS_ROUTE, foundationsUnitPath } from '../foundationsRoute';
import { AppLink } from './AppLink';
import { CoachBoard } from './CoachBoard';
import { ErrorNotice } from './ErrorNotice';
import { FoundationsPractice, RetryDate, type OpenPuzzleLibrary } from './FoundationsPractice';
import { BoardWithPanel, Column } from './Layout';
import { Button, LoadingLine, Panel } from './Primitives';
import { Rules } from './Study';

type Navigate = (path: string) => void;

export function FoundationsCheckpoint({ attemptId, onNavigate, onOpenPuzzleLibrary }: {
  attemptId: string; onNavigate: Navigate; onOpenPuzzleLibrary: OpenPuzzleLibrary;
}) {
  const [attempt, setAttempt] = useState<CheckpointAttemptRead>();
  const [feedback, setFeedback] = useState<CheckpointAnswerRead>();
  const [error, setError] = useState<unknown>();
  const [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false);
  const locked = useRef(false);
  // The position whose answer failed: the reload shows what the server saved for it, if anything.
  const retried = useRef<number | null>(null);
  const pageHeading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let current = true;
    void FoundationsApi.attempt(attemptId).then(data => {
      if (!current) return;
      setAttempt(data);
      const saved = retried.current === null ? undefined : data.answered.find(item => item.position === retried.current);
      retried.current = null;
      if (saved) {
        setError(undefined);
        setFeedback({ result: saved, feedback: savedWords(saved), reply: null, attempt: data });
      }
    }, failure => { if (current) setError(failure); });
    return () => { current = false; };
  }, [attemptId, refresh]);

  async function answer(position: number, move: string) {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError(undefined);
    try {
      const read = await FoundationsApi.answer(attemptId, { position, move });
      setAttempt(read.attempt);
      setFeedback(read);
    } catch (failure) {
      // The server saves a move before any engine work, so a failed reply may still have saved it; the answer can
      // also be stale if another window advanced it or the path was updated. Never replay it: reload what is saved.
      setError(failure);
      retried.current = position;
      setRefresh(value => value + 1);
    } finally {
      locked.current = false;
      setBusy(false);
    }
  }

  if (!attempt) return <Column className="foundations">
    <h1>Checkpoint</h1>
    {error !== undefined ? <><ErrorNotice error={error} action="load the checkpoint" />
      <Button onClick={() => { setError(undefined); setRefresh(value => value + 1); }}>Try again</Button></>
      : <LoadingLine>Loading the checkpoint…</LoadingLine>}
    <AppLink path={FOUNDATIONS_ROUTE} onNavigate={onNavigate}>Back to Foundations</AppLink>
  </Column>;

  const position = feedback?.result ?? attempt.current;
  return <Column className="foundations foundations-checkpoint">
    <header><h1 ref={pageHeading} tabIndex={-1}>Checkpoint: {attempt.unit_title}</h1></header>
    {!position && attempt.state !== 'interrupted' && error !== undefined && <div role="alert"><ErrorNotice error={error} action="check the move" /></div>}
    {position ? <CheckpointBoard key={position.position} position={position} total={attempt.positions} busy={busy} error={error}
      feedback={feedback} onNext={() => {
        if (attempt.state === 'open') pageHeading.current?.focus();
        setFeedback(undefined);
      }} finished={attempt.state !== 'open'}
      onMove={move => answer(position.position, move)} />
      : <CheckpointResult attempt={attempt} onNavigate={onNavigate} onOpenPuzzleLibrary={onOpenPuzzleLibrary} />}
    {position && <AppLink path={foundationsUnitPath(attempt.unit_id)} onNavigate={onNavigate}>Back to the unit</AppLink>}
  </Column>;
}

/** Feedback for an answer read back from the attempt, when its own reply was lost. */
function savedWords(saved: CheckpointPositionRead): string {
  if (saved.verdict === 'accepted') return 'Correct.';
  if (saved.verdict === 'sound') return 'Your move is good too.';
  return 'Not this time. The answer is below.';
}

function CheckpointBoard({ position, total, busy, error, feedback, onNext, finished, onMove }: {
  position: CheckpointPositionRead; total: number; busy: boolean; error: unknown;
  feedback: CheckpointAnswerRead | undefined; onNext: () => void; finished: boolean;
  onMove: (move: string) => Promise<void>;
}) {
  const [preview, setPreview] = useState<string>();
  const heading = useRef<HTMLHeadingElement>(null);
  const feedbackHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, []);
  useEffect(() => { if (feedback) feedbackHeading.current?.focus(); }, [feedback]);

  const played = feedback?.result.move?.move;
  const reply = feedback?.reply?.move;
  // After a wrong answer the board first shows the position with the move to play.
  const better = feedback && !feedback.result.correct && !preview ? position.accepted[0] : undefined;
  const first = better ? undefined : preview ?? played;
  let fen = position.fen;
  if (first) {
    const board = new Chess(fen);
    board.move(first);
    if (first === played && reply) board.move(reply);
    fen = board.fen();
  }

  return <BoardWithPanel panelLabel="Checkpoint position" board={
    <CoachBoard fen={fen} orientation={position.fen.split(' ')[1] === 'b' ? 'black' : 'white'}
      lastMove={better ? undefined : first === played ? reply ?? played : first} deferMoveToParent resetAfterAttempt showMoves={false}
      visualizations={better && [{ command: 'draw_arrow', origin: better.move.slice(0, 2), target: better.move.slice(2, 4), description: `Better move: ${better.san}.` }]}
      disabled={busy || feedback !== undefined} onMove={feedback ? undefined : onMove} />
  }>
    <h2 className="study-task" ref={heading} tabIndex={-1}>Position {position.position + 1} of {total}</h2>
    <p>{position.objective}</p>
    {busy && <LoadingLine>Checking your move…</LoadingLine>}
    {error !== undefined && <div role="alert"><ErrorNotice error={error} action="check the move" /></div>}
    {feedback && <div className="working-controls__section foundations-feedback">
      <h3 ref={feedbackHeading} tabIndex={-1}>{feedback.result.correct ? 'Correct' : 'Not correct'}</h3>
      <p role="status">{feedback.feedback}</p>
      <p>Your move: {feedback.result.move?.san}.{feedback.reply && ` Reply: ${feedback.reply.san}.`}</p>
      <p>Accepted {position.accepted.length === 1 ? 'answer' : 'answers'}: {position.accepted.map(move => move.san).join(', ')}.</p>
      {position.explanation && <p>{position.explanation}</p>}
      {position.accepted.some(move => move.move !== played) && <div className="study-next" role="group" aria-label="Moves to show on the board">
        <Button aria-pressed={first === played} onClick={() => setPreview(played)}>Show your move</Button>
        {position.accepted.filter(move => move.move !== played).map(move => <Button key={move.move}
          aria-pressed={preview === move.move || better?.move === move.move} onClick={() => setPreview(move.move)}>Show {move.san}</Button>)}
      </div>}
      <div className="study-next"><Button variant="primary" onClick={onNext}>{finished ? 'See result' : 'Next position'}</Button></div>
    </div>}
  </BoardWithPanel>;
}

function CheckpointResult({ attempt, onNavigate, onOpenPuzzleLibrary }: {
  attempt: CheckpointAttemptRead; onNavigate: Navigate; onOpenPuzzleLibrary: OpenPuzzleLibrary;
}) {
  const summary = useRef<HTMLHeadingElement>(null);
  useEffect(() => { summary.current?.focus(); }, []);
  return <>
    <Panel aria-label="Checkpoint result">
      {attempt.state === 'interrupted' ? <>
        <h2 ref={summary} tabIndex={-1}>The path was updated</h2>
        <p>No checkpoint result.</p>
      </> : <>
        <h2 ref={summary} tabIndex={-1}>{attempt.state === 'passed' ? 'Passed' : 'Not passed yet'}</h2>
        <p>{attempt.correct} of {attempt.positions} correct.</p>
        <RetryDate date={attempt.retry_from} />
        <Rules>
          <p>To pass this checkpoint, get {attempt.pass_mark} of {attempt.positions} positions right.</p>
          <ul className="foundations-links">{attempt.answered.map(position => <li key={position.position}>
            Position {position.position + 1}: {position.correct ? 'Correct' : 'Not correct'}.{position.move && ` Your move: ${position.move.san}.`}
            {position.accepted.length > 0 && ` Accepted: ${position.accepted.map(move => move.san).join(', ')}.`}
          </li>)}</ul>
        </Rules>
      </>}
    </Panel>
    <FoundationsPractice unitId={attempt.unit_id} links={attempt.practice} onNavigate={onNavigate} onOpenPuzzleLibrary={onOpenPuzzleLibrary} />
    <AppLink path={foundationsUnitPath(attempt.unit_id)} onNavigate={onNavigate}>Back to the unit</AppLink>
  </>;
}
