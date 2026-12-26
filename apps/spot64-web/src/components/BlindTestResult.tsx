import { Chess } from 'chess.js';
import { useEffect, useState, type ReactNode } from 'react';
import { BlindTestApi } from '../api/blindTest';
import type { BlindTestAnswer, BlindTestComparison, BlindTestCount, BlindTestResult, Visualization } from '../api/types';
import { TEST_ANSWERS_ROUTE, TEST_RESULT_ROUTE } from '../blindTestRoute';
import { AppLink } from './AppLink';
import { CoachBoard } from './CoachBoard';
import { errorNotice } from './ErrorNotice';
import { BoardWithPanel, Column } from './Layout';
import { Button, LoadingLine, Panel, SegmentedControl } from './Primitives';
import { Rules } from './Study';

const percent = (share: number) => `${Math.round(share * 100)}%`;

function Count({ count }: { count: BlindTestCount }) {
  if (count.interval_95 === null) return <>No answers</>;
  return <>{count.right} of {count.answered}{' '}
    <span className="test-result__range">{percent(count.interval_95[0])} to {percent(count.interval_95[1])}</span></>;
}

/** The change in words. It says what the numbers show, never that training caused it. */
function change(group: string, { first, second, change }: BlindTestComparison): string {
  if (first.answered === 0 || second.answered === 0) return `${group}: there is nothing to compare.`;
  if (change === null) return `${group}: there isn’t enough data to say that anything changed.`;
  return `${group}: you found good moves ${change === 'more' ? 'more' : 'less'} often in the second test.`;
}

/** Both tests side by side. */
export function BlindTestResultPanel({ result, onNavigate }: { result: BlindTestResult; onNavigate?: (path: string) => void }) {
  const tested = result.second.length > 0;
  const rows = [
    { label: 'Ideas you trained', result: result.trained },
    { label: 'Ideas you didn’t train', result: result.untrained },
    { label: 'Quiet positions', result: result.safe },
  ];
  return <Panel id="tests" title="Your two tests" className="test-result">
    {tested ? <>
      <p>{change('Ideas you trained', result.trained)}</p>
      <p>{change('Ideas you didn’t train', result.untrained)}</p>
      <ResultTable caption="Good moves found, with the likely range" rows={rows} />
    </> : <p>You answered nothing in the second test, so there is nothing to compare. You can still see your answers to the first one.</p>}
    <AppLink className="btn btn--secondary" path={TEST_ANSWERS_ROUTE} onNavigate={onNavigate}>Go through the positions</AppLink>
    {tested ? <Rules>
      <p>The percentages are the likely range. With this many positions, your real share of good moves lies in it 95 times out of 100.</p>
      <p>Spot64 names a change only when chance alone hardly explains it. Even then, something other than your training may be the reason.</p>
      <p>Only ideas in both tests count. An idea counts as trained if you practised it between them, and it rested for 21 days before the second.</p>
      <p>Quiet positions need nothing special, and several moves are good. They have no difficulty rating, so they count apart.</p>
      {result.ideas.length > 0 ? <ResultTable caption="Good moves found for each idea" rows={result.ideas.map(idea => (
        { label: `${idea.name} (${idea.trained ? 'trained' : 'not trained'})`, result: idea }))} /> : null}
    </Rules> : null}
  </Panel>;
}

function ResultTable({ caption, rows }: { caption: string; rows: { label: string; result: BlindTestComparison }[] }) {
  return <table className="test-result__table">
    <caption>{caption}</caption>
    <thead><tr><th scope="col">Positions</th><th scope="col">First test</th><th scope="col">Second test</th></tr></thead>
    <tbody>{rows.map(row => <tr key={row.label}>
      <th scope="row">{row.label}</th><td><Count count={row.result.first} /></td><td><Count count={row.result.second} /></td>
    </tr>)}</tbody>
  </table>;
}

const SHOWN = [{ value: 'missed', label: 'Missed' }, { value: 'all', label: 'All' }] as const;
type Shown = typeof SHOWN[number]['value'];

/** Every position of both tests, with the player's move and the good ones. */
export function BlindTestAnswers({ onNavigate }: { onNavigate?: (path: string) => void }) {
  const [result, setResult] = useState<BlindTestResult | null>();
  const [error, setError] = useState<ReactNode>(null);
  const [refresh, setRefresh] = useState(0);
  const [shown, setShown] = useState<Shown>('missed');
  const [index, setIndex] = useState(0);
  useEffect(() => {
    let current = true;
    void BlindTestApi.result().then(read => { if (current) setResult(read); },
      (failure: unknown) => { if (current) setError(errorNotice(failure, 'load your answers')); });
    return () => { current = false; };
  }, [refresh]);

  const answers = result ? [
    ...result.first.map(answer => ({ answer, test: 'First test' })), ...result.second.map(answer => ({ answer, test: 'Second test' })),
  ].filter(({ answer }) => shown === 'all' || !answer.passed) : [];
  const item = answers[index];
  return <Column className="test-answers">
    <header className="training-heading">
      <h1>Your test positions</h1>
      <AppLink className="btn btn--secondary" path={TEST_RESULT_ROUTE} onNavigate={onNavigate}>Back to your progress</AppLink>
    </header>
    {error !== null ? <div role="alert">{error}
      <Button onClick={() => { setError(null); setRefresh(value => value + 1); }}>Try again</Button></div>
      : result === undefined ? <LoadingLine>Loading your answers…</LoadingLine>
        : result === null ? <p>You see your answers here after the second test.</p> : <>
          <SegmentedControl className="study-modes" label="Positions to show" options={SHOWN} value={shown}
            onChange={next => { setShown(next); setIndex(0); }} />
          {item ? <AnswerBoard {...item} place={`Position ${index + 1} of ${answers.length}`}
            previous={index > 0 ? () => setIndex(index - 1) : undefined}
            next={index < answers.length - 1 ? () => setIndex(index + 1) : undefined} />
            : <p>{shown === 'missed' ? 'You missed none.' : 'You gave no answers.'}</p>}
        </>}
  </Column>;
}

/** The moves in notation, the first few by name when many are good. */
function goodMoves(moves: string[]): string {
  const named = moves.slice(0, 5).join(', ');
  return moves.length > 5 ? `${named} and ${moves.length - 5} more` : named;
}

function AnswerBoard({ answer, test, place, previous, next }: {
  answer: BlindTestAnswer; test: string; place: string; previous?: () => void; next?: () => void;
}) {
  const san = (move: string) => new Chess(answer.fen).move(move).san;
  const played = san(answer.move);
  const good = answer.accepted.map(san);
  // Where several moves are good, an arrow would single one out.
  const better = !answer.passed && good.length === 1 ? answer.accepted[0] : undefined;
  const arrow = (move: string, intent: 'played' | 'better', name: string): Visualization => ({
    command: 'draw_arrow', intent, origin: move.slice(0, 2), target: move.slice(2, 4), description: name,
  });
  return <BoardWithPanel panelLabel="Test position" board={
    <CoachBoard key={answer.fen} fen={answer.fen} orientation={answer.fen.split(' ')[1] === 'b' ? 'black' : 'white'} showMoves={false} disabled
      visualizations={[arrow(answer.move, 'played', `Your move: ${played}`),
        ...(better ? [arrow(better, 'better', `The good move: ${good[0]}`)] : [])]} />
  }>
    <div aria-live="polite">
      <h2 className="study-task">{answer.passed ? `${played} was a good move.` : `${played} was not a good move.`}</h2>
      <p className="meta">{place}. {test}.</p>
    </div>
    <p>{answer.idea === null ? 'Nothing special was going on here, and several moves were good.' : `What it was about: ${answer.idea}.`}</p>
    {good.length === 0 ? <p>This position is no longer part of Spot64, so the good moves can’t be shown.</p>
      : answer.passed && good.length === 1 ? null : <p>{good.length === 1 ? 'The good move' : 'Good moves'}: {goodMoves(good)}.</p>}
    <div className="study-next">
      <Button disabled={!previous} onClick={previous}>Previous</Button>
      <Button variant="primary" disabled={!next} onClick={next}>Next</Button>
    </div>
  </BoardWithPanel>;
}
