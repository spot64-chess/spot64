import { useEffect, useRef, useState, type ReactNode } from 'react';
import { BlindTestApi } from '../api/blindTest';
import type { BlindTestPart, BlindTestRest, BlindTestState } from '../api/types';
import { TEST_RESULT_ROUTE } from '../blindTestRoute';
import { AppLink } from './AppLink';
import { CoachBoard } from './CoachBoard';
import { errorNotice } from './ErrorNotice';
import { BoardWithPanel } from './Layout';
import { Button, LoadingLine, Panel } from './Primitives';
import { Rules } from './Study';

const dayFormat = new Intl.DateTimeFormat(undefined, { dateStyle: 'long' });
const Day = ({ date }: { date: string }) => <time dateTime={date}>{dayFormat.format(new Date(date))}</time>;
const names = (rest: BlindTestRest) => rest.ideas.map(idea => idea.name).join(', ');

type Kind = BlindTestPart['kind'];
type Send = (action: string, request: () => Promise<BlindTestState>) => Promise<void>;

/** Whether the test comes before the lessons now. The first one is offered right before a lesson, not to a player without any. */
export function testComesFirst(state: BlindTestState, hasLessons: boolean): boolean {
  return state.test !== null || state.offer === 'second' || state.offer === 'rest' || (state.offer === 'first' && hasLessons);
}

/** Offers a test or the rest before it, and runs the test. `onTrain` opens the lessons again. */
export function BlindTest({ initial, onTrain, onNavigate }: {
  initial: BlindTestState; onTrain: () => void; onNavigate: (path: string) => void;
}) {
  const [state, setState] = useState(initial);
  const [ended, setEnded] = useState<Kind | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  const locked = useRef(false);

  function show(next: BlindTestState) {
    if (state.test && !next.test) setEnded(state.test.kind);
    else if (!next.test && next.offer === null) onTrain();
    setState(next);
  }

  const send: Send = async (action, request) => {
    if (locked.current) return;
    locked.current = true;
    setBusy(true);
    setError(null);
    try {
      show(await request());
    } catch (failure) {
      setError(errorNotice(failure, action));
      // A lost reply may still have been saved, and another window may have moved the test on. Never send
      // it again: show what is saved. If this fails too, the notice stays and the next try reads it again.
      const saved = await BlindTestApi.state().catch(() => null);
      if (saved && JSON.stringify(saved) !== JSON.stringify(state)) {
        setError(null);
        show(saved);
      }
    } finally {
      locked.current = false;
      setBusy(false);
    }
  };

  const alert = error === null ? null : <div role="alert">{error}</div>;
  const { test, rest } = state;
  if (ended) return <Ended kind={ended} onTrain={onTrain} onNavigate={onNavigate} />;
  if (test?.current) return <TestBoard test={test} current={test.current} busy={busy} alert={alert} send={send} />;
  if (test) return <Question title={`Part ${test.part} is done`} alert={alert} actions={<>
    <Button variant="primary" disabled={busy} onClick={() => void send('open the next part', () => BlindTestApi.nextPart(test.id))}>Next part</Button>
    <Button disabled={busy} onClick={() => void send('stop the test', () => BlindTestApi.stop(test.id))}>Stop the test</Button>
  </>}>
    <p>Go on now, or come back later. Your lessons wait, because they would change the result. If you stop, the parts you finished still count.</p>
    <WhenAnswers kind={test.kind} />
  </Question>;

  const decline = () => void send('save your choice', BlindTestApi.decline);
  if (state.offer === 'rest' && rest) return <Question title="Rest some ideas before your second test?" alert={alert} actions={<>
    <Button variant="primary" disabled={busy} onClick={() => void send('rest these ideas', BlindTestApi.rest)}>Rest them</Button>
    <Button disabled={busy} onClick={decline}>Keep training them</Button>
  </>}>
    <p>Lessons on these ideas would pause until <Day date={rest.until} />: {names(rest)}.</p>
    <p>Your other lessons go on. Then you play new positions, and Spot64 shows what stayed.</p>
  </Question>;

  const second = state.offer === 'second';
  return <Question title={second ? 'Your second test is ready' : 'Play some new positions first?'} alert={alert} actions={<>
    <Button variant="primary" disabled={busy} onClick={() => void send('start the test', BlindTestApi.start)}>Start the test</Button>
    <Button disabled={busy} onClick={decline}>Skip the test</Button>
  </>}>
    <p>{second ? 'Play new positions again, and Spot64 shows what changed since the first test.'
      : 'Then Spot64 can show you later what changed while you trained.'}</p>
    <p>There are up to five parts. A part has up to 16 positions and takes about eight minutes. You can stop after any part.</p>
    <p>You get this test once, so skipping it is final.{second ? ' If you skip it, Your progress shows the answers to the first one.' : ''}</p>
    <Rules>
      <p>You have one try for each position, without hints. You don’t see whether your move was right.</p>
      <WhenAnswers kind={second ? 'second' : 'first'} />
      <p>The test doesn’t change your ratings, streaks or reviews.</p>
    </Rules>
  </Question>;
}

function WhenAnswers({ kind }: { kind: Kind }) {
  return <p>{kind === 'second' ? 'You see all answers when the test is over.'
    : 'You see the answers after a second test, weeks from now. Seeing them earlier would be training.'}</p>;
}

function Question({ title, alert, actions, children }: { title: string; alert?: ReactNode; actions: ReactNode; children: ReactNode }) {
  const heading = useRef<HTMLHeadingElement>(null);
  // Skipping, stopping or finishing a part replaces the button that had the focus.
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [title]);
  return <Panel aria-labelledby="blind-test-title">
    <h2 id="blind-test-title" ref={heading} tabIndex={-1}>{title}</h2>
    {children}
    {alert}
    <div className="study-button-row">{actions}</div>
  </Panel>;
}

function TestBoard({ test, current, busy, alert, send }: {
  test: BlindTestPart; current: NonNullable<BlindTestPart['current']>; busy: boolean; alert: ReactNode; send: Send;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [current.number]);
  return <BoardWithPanel className="training-workspace" panelLabel="Test" board={
    <CoachBoard key={current.number} fen={current.fen} orientation={current.fen.split(' ')[1] === 'b' ? 'black' : 'white'}
      deferMoveToParent resetAfterAttempt showMoves={false} testId="blind-test-board" disabled={busy}
      onMove={move => send('save your move', () => BlindTestApi.answer(test.id, { number: current.number, move }))} />
  }>
    <h2 className="study-task" ref={heading} tabIndex={-1}>It’s your move.</h2>
    <p role="status">Position {test.answered + 1} of {test.positions}</p>
    <p className="meta">Part {test.part} of up to {test.parts}</p>
    {busy ? <LoadingLine>Saving your move…</LoadingLine> : null}
    {alert}
    <Rules>
      <p>You have one try for each position. You can leave and go on later from the same position.</p>
      <WhenAnswers kind={test.kind} />
      <p>If you stop now, your answers so far count, but you can’t open this test again.</p>
      <Button disabled={busy} onClick={() => void send('stop the test', () => BlindTestApi.stop(test.id))}>Stop the test</Button>
    </Rules>
  </BoardWithPanel>;
}

function Ended({ kind, onTrain, onNavigate }: { kind: Kind; onTrain: () => void; onNavigate: (path: string) => void }) {
  return kind === 'first' ? <Question title="That was the first test" actions={<Button variant="primary" onClick={onTrain}>Go to your lessons</Button>}>
    <p>Now train as you like. After about three weeks, Train can offer you the second test.</p>
    <p>You see the answers to both tests then. Seeing them now would be training.</p>
  </Question> : <Question title="That was the second test" actions={<>
    <AppLink className="btn btn--primary" path={TEST_RESULT_ROUTE} onNavigate={onNavigate}>See the result</AppLink>
    <Button onClick={onTrain}>Go to your lessons</Button>
  </>}>
    <p>Your progress now shows both tests side by side, with every answer.</p>
  </Question>;
}

/** Lessons that pause before the second test, and the way to end that early. */
export function RestingIdeas({ rest, onEnded }: { rest: BlindTestRest; onEnded: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  async function end() {
    setBusy(true);
    setError(null);
    try {
      await BlindTestApi.decline();
      onEnded();
    } catch (failure) {
      setError(errorNotice(failure, 'end the rest'));
      setBusy(false);
    }
  }
  return <Rules title="Resting ideas">
    <p>Lessons on these ideas pause before your second test: {names(rest)}.</p>
    <p>The test can open on <Day date={rest.until} />.{rest.lessons_return
      ? <> You trained a resting idea, so the lessons come back earlier, on <Day date={rest.lessons_return} />.</> : null}</p>
    {error === null ? null : <div role="alert">{error}</div>}
    <Button disabled={busy} onClick={() => void end()}>End the rest</Button>
  </Rules>;
}
