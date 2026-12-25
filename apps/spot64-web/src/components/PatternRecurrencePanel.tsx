import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useEffect, useState } from 'react';
import { ApiClient } from '../api/client';
import type { PatternRecurrenceReport, PlayerRecurrenceReport, RecurrencePeriod } from '../api/types';
import { codeLabel } from '../labels';
import { LoadingLine, Panel } from './Primitives';
import { mistakeName, ProvisionalNote } from './provisional';
import { Rules } from './Study';

function Coverage({ values }: { values: Record<string, number> }) {
  return <ul>{Object.entries(values).map(([reason, count]) => <li key={reason}>
    {codeLabel(reason)}: {count}
  </li>)}</ul>;
}

function rateText(rate: number): string {
  return rate > 0 && rate < 0.01 ? '<0.01' : String(Number(rate.toFixed(2)));
}

function RateBar({ name, rate, max }: { name: string; rate: number; max: number }) {
  return <div className="recurrence-bar">
    <span aria-hidden="true">{name}</span>
    <meter aria-label={`${name} practice`} aria-valuetext={`${rateText(rate)} times per 100 moves`} value={rate} max={max} />
  </div>;
}

function PeriodDetails({ name, period, forCoach }: { name: string; period: RecurrencePeriod; forCoach: boolean }) {
  return <div>
    <p><strong>{name}</strong></p>
    <p>{period.games} games, {period.owner_moves} of {forCoach ? 'their' : 'your'} moves{period.occurrences === null ? '. Occurrence count unavailable.' : `: ${period.occurrences} times.`}</p>
    {period.wilson_95_per_100 ? <p>95% Wilson interval: {period.wilson_95_per_100[0].toFixed(2)}–{period.wilson_95_per_100[1].toFixed(2)} per 100 moves</p> : null}
    <p>Coverage: {period.games} / {period.candidate_games} dated finished online games eligible.</p>
    <Coverage values={period.excluded} />
  </div>;
}

/**
 * What Profile's Recurring pattern card knows: `pattern` has one to practise, `none` has none yet,
 * `loading` and `unavailable` don't know yet, so the empty state makes no claim about repeated mistakes.
 */
export type PracticeState = 'pattern' | 'none' | 'loading' | 'unavailable';

/** One player's report, read once for every panel that shows part of it. */
export interface RecurrenceSource { report: PlayerRecurrenceReport | null; error: ReactNode; refresh: () => void }

export function usePatternRecurrence(playerId: string): RecurrenceSource {
  const [report, setReport] = useState<PlayerRecurrenceReport | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [request, setRequest] = useState(0);
  useEffect(() => {
    let cancelled = false;
    setReport(null);
    setError(null);
    async function load() {
      try {
        const result = await ApiClient.getPatternRecurrence(playerId);
        if (!cancelled) setReport(result);
      } catch (cause) {
        if (!cancelled) setError(errorNotice(cause, 'load your pattern progress'));
      }
    }
    void load();
    return () => { cancelled = true; };
  }, [playerId, request]);
  return { report, error, refresh: () => setRequest(value => value + 1) };
}

export function PatternRecurrencePanel({ source: { report, error, refresh }, practice }: { source: RecurrenceSource; practice: PracticeState }) {
  return <Panel className="pattern-progress" title="Before and after practice" aria-label="Before and after practice">
    {error ? <div role="alert"><p>Pattern comparison unavailable: {error}</p>
      <button onClick={refresh}>Try again</button></div> : null}
    {!report && !error ? <LoadingLine>Loading pattern comparison…</LoadingLine> : null}
    {report ? <RecurrenceReportBody report={report} practice={practice} onRefresh={refresh} /> : null}
  </Panel>;
}

/** The comparison itself; `forCoach` words it about the student. */
export function RecurrenceReportBody({ report, forCoach = false, practice = 'none', onRefresh }: {
  report: PatternRecurrenceReport; forCoach?: boolean; practice?: PracticeState; onRefresh?: () => void;
}) {
  const your = forCoach ? 'their' : 'your';
  const practised = report.patterns.filter(pattern => pattern.first_training_at !== null);
  if (practised.length === 0) return forCoach ? <p>No recurring pattern practised yet.</p>
    : practice === 'pattern' ? <p><a href="#recurring-pattern">Practise a recurring pattern</a> to see whether it shows up less in your games.</p>
      : practice === 'none' ? <p>Once a mistake repeats in your games, practise it to see whether it shows up less.</p>
        : practice === 'loading' ? <LoadingLine>Loading pattern comparison…</LoadingLine>
          : <p>Practise a recurring pattern to see whether it shows up less in your games.</p>;

  const minimum = report.minimum_games_per_period;
  return <>
    {practised.map(pattern => {
      const before = pattern.before.per_100_moves;
      const after = pattern.after.per_100_moves;
      // The two bars share a scale; a positive fallback leaves two zero rates empty.
      const max = Math.max(before ?? 0, after ?? 0) || 1;
      return <section key={pattern.code} aria-label={pattern.name}>
        {pattern.status === 'comparison' && before !== null && after !== null ? <>
          <h3>{mistakeName(pattern.name, pattern.provisional)}</h3>
          <p className="recurrence-rate">{rateText(before)} → {rateText(after)} times per 100 moves</p>
          <RateBar name="Before" rate={before} max={max} />
          <RateBar name="After" rate={after} max={max} />
        </> : <p className="recurrence-status"><strong>{mistakeName(pattern.name, pattern.provisional)}</strong> · Before: {Math.min(pattern.before.games, minimum)} of {minimum} games · After: {Math.min(pattern.after.games, minimum)} of {minimum} games</p>}
      </section>;
    })}
    {practised.some(pattern => pattern.provisional) ? <ProvisionalNote /> : null}
    <Rules title="How this is counted">
      <p>Games are grouped by the first completed practice attempt for each pattern since the learning reset, whether correct or incorrect. We use when games started (PGN UTC), {forCoach ? 'not when they were imported' : 'not when you imported them'}.</p>
      <p>Each side needs {report.minimum_games_per_period} finished, fully analysed games with at least {report.minimum_owner_moves_per_game} of {your} moves in each game. Missing evidence is unavailable, not zero.</p>
      <p>{report.caveat}</p>
      <p><strong>Library coverage and exclusions</strong></p>
      <Coverage values={report.coverage} />
      {practised.map(pattern => <div key={pattern.code}>
        <p><strong>{pattern.name}</strong>: {pattern.reason}</p>
        <p>First practised <time dateTime={pattern.first_training_at!}>{new Date(pattern.first_training_at!).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' })}</time></p>
        <PeriodDetails name="Before practice" period={pattern.before} forCoach={forCoach} />
        <PeriodDetails name="After practice" period={pattern.after} forCoach={forCoach} />
      </div>)}
      {onRefresh ? <button onClick={onRefresh}>Refresh</button> : null}
    </Rules>
  </>;
}

