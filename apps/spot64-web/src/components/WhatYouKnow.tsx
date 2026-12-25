import { Fragment, useEffect, useState } from 'react';
import type { ReactNode } from 'react';
import { ApiClient } from '../api/client';
import type { ConceptDiagnosis, ConceptPractice, ConceptResult, ConceptResultsReport, MistakeRate, MistakeRates } from '../api/types';
import { AppLink } from './AppLink';
import { errorNotice } from './ErrorNotice';
import { moveLabel, movePath } from './moveLabel';
import type { RecurrenceSource } from './PatternRecurrencePanel';
import { LoadingLine, Panel } from './Primitives';
import { mistakeName, ProvisionalNote } from './provisional';
import { Rules } from './Study';

const SOURCES = { lessons: 'Your lessons', puzzles: 'New puzzles' } as const;
const percent = (share: number) => `${Math.round(share * 100)}%`;
const per100 = (rate: number) => rate > 0 && rate < 0.05 ? '<0.1' : rate.toFixed(1);

type GameLine = { link: ConceptDiagnosis; rate: MistakeRate };
type Idea = { concept: ConceptResult; games: GameLine[]; sources: string[] };

function Shared({ withIdeas }: { withIdeas: string[] }) {
  return <>Shared with {withIdeas.join(', ')}. No separate figure.</>;
}

function PracticeResults({ lines, source, minimum }: {
  lines: ConceptPractice[]; source: keyof typeof SOURCES; minimum: number;
}) {
  return <>
    <h4>{SOURCES[source]}</h4>
    {lines.length === 0 ? <p>No results yet.</p> : lines.map(line =>
      <p key={JSON.stringify([line.type, line.note, line.shared_with])}>
        {line.note ? <>{line.note}{' '}</> : null}
        {line.type === 'one_to_many' ? <Shared withIdeas={line.shared_with} /> : <>
          {line.solved} of {line.counted} solved at the first try.{' '}
          {line.share === null || line.interval_95 === null
            ? `A figure needs ${minimum} results.`
            : `${percent(line.share)} (${line.interval_95.map(percent).join('–')} likely range).`}
        </>}
      </p>)}
  </>;
}

function GameResults({ games, rates }: { games: GameLine[]; rates: MistakeRates | undefined }) {
  return <>
    <h4>In your games</h4>
    {!rates ? <p>Game results are not available yet.</p>
      : games.length === 0 ? <p>No game results for this idea yet.</p>
        : games.map(({ link, rate }) => <p key={link.code}>
          <strong>{mistakeName(rate.name, rate.provisional)}</strong>.{' '}
          {link.note ? <>{link.note}{' '}</> : null}
          {link.type === 'one_to_many' ? <Shared withIdeas={link.shared_with} /> : <>
            {rate.per_100_moves === null || rate.interval_95_per_100 === null
              ? `A figure needs ${rates.minimum_games} games and ${rates.minimum_moves} moves.`
              : `${per100(rate.per_100_moves)} per 100 moves (${rate.interval_95_per_100.map(per100).join('–')} likely range).`}
            {' '}{rate.occurrences} in {rate.moves} moves over {rate.games} {rate.games === 1 ? 'game' : 'games'}.
          </>}
        </p>)}
  </>;
}

function IdeaDetails({ idea: { concept, games, sources }, report, rates, onNavigate }: {
  idea: Idea; report: ConceptResultsReport; rates: MistakeRates | undefined; onNavigate?: (path: string) => void;
}) {
  return <details>
    <summary><strong>{concept.name}</strong>{' '}<span className="meta">{sources.join(', ')}</span></summary>
    <div className="concept-evidence">
      <p>{concept.definition}</p>
      <GameResults games={games} rates={rates} />
      <PracticeResults source="lessons" minimum={report.minimum_results} lines={concept.practice.filter(line => line.source === 'lessons')} />
      <PracticeResults source="puzzles" minimum={report.minimum_results} lines={concept.practice.filter(line => line.source === 'puzzles')} />
      <h4>Good moves</h4>
      {concept.credits.length === 0 ? <p>No checked good moves for this idea yet.</p> : concept.credits.map(part =>
        <Fragment key={JSON.stringify([part.type, part.note, part.shared_with])}>
          <p>{part.note ? <>{part.note}{' '}</> : null}
            {part.type === 'one_to_many' ? <>Shared with {part.shared_with.join(', ')}.{' '}</> : null}
            {part.count} checked {part.count === 1 ? 'move' : 'moves'}.
            {part.count > part.latest.length ? ` The newest ${part.latest.length} are shown.` : null}</p>
          <ul className="support-list">{part.latest.map(move => <li key={`${move.game_id}-${move.ply}`}>
            <AppLink path={movePath(move)} onNavigate={onNavigate}>{moveLabel(move)}</AppLink>
          </li>)}</ul>
        </Fragment>)}
    </div>
  </details>;
}

function Evidence({ report, recurrence, onNavigate }: {
  report: ConceptResultsReport; recurrence: RecurrenceSource; onNavigate?: (path: string) => void;
}) {
  const rates = recurrence.report?.mistake_rates;
  const byCode = new Map(rates?.rates.map(rate => [rate.code, rate]));
  const areas = new Map<string, Idea[]>();
  const empty: ConceptResult[] = [];
  let provisional = false;
  for (const concept of report.concepts) {
    const games = concept.diagnoses.flatMap(link => {
      const rate = link.eligible ? byCode.get(link.code) : undefined;
      return rate && rate.games > 0 ? [{ link, rate }] : [];
    });
    const sources = [];
    if (games.length > 0) sources.push('Games');
    if (concept.practice.some(line => line.source === 'lessons')) sources.push('Lessons');
    if (concept.practice.some(line => line.source === 'puzzles')) sources.push('Puzzles');
    if (concept.credits.length > 0) sources.push('Good moves');
    provisional ||= games.some(({ rate }) => rate.provisional);
    if (sources.length === 0) {
      empty.push(concept);
    } else {
      const ideas = areas.get(concept.area);
      const idea = { concept, games, sources };
      if (ideas) ideas.push(idea);
      else areas.set(concept.area, [idea]);
    }
  }
  return <>
    {recurrence.error ? <div role="alert"><p>Game results unavailable: {recurrence.error}</p>
      <button onClick={recurrence.refresh}>Try again</button></div>
      : !rates ? <LoadingLine>Loading game results…</LoadingLine> : null}
    {rates && areas.size === 0 ? <p>No results yet. Analyse a game, try one of your lessons or finish a puzzle.</p> : null}
    {Array.from(areas, ([area, ideas]) => <section key={area} className="concept-area">
      <h3>{area}</h3>
      {ideas.map(idea => <IdeaDetails key={idea.concept.id} idea={idea} report={report} rates={rates} onNavigate={onNavigate} />)}
    </section>)}
    {provisional ? <ProvisionalNote /> : null}
    {rates && empty.length > 0 ? <Rules title="Ideas with no evidence yet">
      <ul>{empty.map(concept => <li key={concept.id}>{concept.name}</li>)}</ul>
    </Rules> : null}
    <Rules title="How these results are counted">
      <p>Game figures come from Your skills. They count mistakes in your own moves, not your answers in practice.</p>
      <p>Only the first checked lesson answer or finished run at each puzzle counts. A wrong move or a hint means it was not solved at the first try.</p>
      <p>Each lesson or puzzle figure needs {report.minimum_results} results. Newer results count more: after {report.decay_days} days, a result counts about a third as much. The likely range is a 95% interval.</p>
      <p>Each puzzle counts once for an idea. It counts for the whole idea if a tag covers it, or for one part if not. Evidence shared by several ideas has no separate figure.</p>
      <p>Good moves are listed without a rate because Spot64 does not know how many chances you had.</p>
    </Rules>
  </>;
}

export function WhatYouKnow({ playerId, recurrence, onNavigate }: {
  playerId: string; recurrence: RecurrenceSource; onNavigate?: (path: string) => void;
}) {
  const [report, setReport] = useState<ConceptResultsReport | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [request, setRequest] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setError(null);
    void ApiClient.getPlayerConcepts(playerId).then(result => {
      if (!cancelled) setReport(result);
    }).catch(cause => {
      if (!cancelled) setError(errorNotice(cause, 'load what you know'));
    });
    return () => { cancelled = true; };
  }, [playerId, request]);
  return <Panel title="What you know">
    {error ? <div role="alert"><p>Results unavailable: {error}</p>
      <button onClick={() => setRequest(value => value + 1)}>Try again</button></div>
      : !report ? <LoadingLine>Loading your results…</LoadingLine>
        : <Evidence report={report} recurrence={recurrence} onNavigate={onNavigate} />}
  </Panel>;
}
