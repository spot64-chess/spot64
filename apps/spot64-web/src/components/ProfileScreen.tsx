import { useEffect, useState, type ReactNode } from 'react';
import { BlindTestApi } from '../api/blindTest';
import { ApiClient, getActivePlayerId } from '../api/client';
import type { AccuracyFigure, BlindTestResult, PatternsReport, PlayerProgressReport, ProfileInsightsRead, StrengthRead } from '../api/types';
import { AppLink } from './AppLink';
import { BlindTestAnswers, BlindTestResultPanel } from './BlindTestResult';
import { errorNotice } from './ErrorNotice';
import { HabitPanel } from './HabitPanel';
import { Column } from './Layout';
import { MistakeCountLimit, OtherSkills } from './MistakeCounts';
import { MistakeRates } from './MistakeRates';
import { PatternCard } from './PatternCard';
import { PatternRecurrencePanel, usePatternRecurrence } from './PatternRecurrencePanel';
import { Button, EmptyState, LoadingLine, Panel, SegmentedControl } from './Primitives';
import { BotResults, PuzzleRatingHistory } from './StrengthSummary';
import { MeterTable, Rules } from './Study';
import { WhatYouKnow } from './WhatYouKnow';
import { ProvisionalRule } from './provisional';
import { puzzleRatingText } from './puzzleRating';
import './TodayProgress.css';

const UNKNOWN = 'Not enough games yet';
const ACCURACY_VIEWS = [
  { value: 'phases', label: 'Phase' }, { value: 'colours', label: 'Colour' }, { value: 'openings', label: 'Opening' },
] as const;
type AccuracyView = typeof ACCURACY_VIEWS[number]['value'];

function accuracyText(figure: AccuracyFigure): string {
  return figure.accuracy === null ? UNKNOWN : `${figure.accuracy.toFixed(1)}%`;
}

function AccuracyTable({ insights }: { insights: ProfileInsightsRead }) {
  const [view, setView] = useState<AccuracyView>('phases');
  const figures = insights[view].filter(figure => figure.eligible_moves > 0);
  const column = ACCURACY_VIEWS.find(option => option.value === view)!.label;
  return <Panel title="Accuracy in your games">
    <SegmentedControl label="Group accuracy by" options={ACCURACY_VIEWS} value={view} onChange={setView} />
    {figures.length ? <MeterTable caption={`Accuracy by ${column.toLowerCase()}`} columns={[column, 'Accuracy', 'Moves']} rows={figures.map(figure => ({
      label: figure.label, share: figure.accuracy === null ? null : figure.accuracy / 100, value: accuracyText(figure),
      sample: figure.accuracy === null ? '—' : figure.scored_moves === figure.eligible_moves ? `${figure.scored_moves}` : `${figure.scored_moves} of ${figure.eligible_moves}`,
    }))} /> : <p>{UNKNOWN}.</p>}
  </Panel>;
}

function CountingRules() {
  return <Rules>
    <p>Accuracy counts analysed moves that kept the position.</p>
    <p>The opening is the first ten moves. After that, 26 points or less on each side means an endgame.</p>
    <p>Count nine for a queen, five for a rook and three for a bishop or knight.</p>
    <p>Time pressure counts moves with 30 seconds or less left, in games with matching clock times.</p>
    <p>Your puzzle rating starts at 1200 and settles after 20 rated puzzles.</p>
    <p>Only finished games from the starting position count against the bot, without coach mode or recorded hints.</p>
    <p>Bot results compare your last five games with the five before at the same level, rules and clock.</p>
    <p>Mistake figures count your moves in analysed games, with newer games counting more.</p>
    <MistakeCountLimit />
    <ProvisionalRule />
    <p>Lesson and puzzle figures count first tries without hints.</p>
    <p>Each position counts once a day towards your daily goal. Puzzle solves without hints count.</p>
    <p>Lessons count on your first try without hints. Missing a day’s goal ends your streak.</p>
  </Rules>;
}

function MoreProgress({ playerId, patterns, insights, strength, onNavigate }: {
  playerId: string; patterns: PatternsReport | null; insights: ProfileInsightsRead | null;
  strength: StrengthRead | null; onNavigate?: (path: string) => void;
}) {
  const [progress, setProgress] = useState<PlayerProgressReport | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [request, setRequest] = useState(0);
  const recurrence = usePatternRecurrence(playerId);
  useEffect(() => {
    let cancelled = false;
    void ApiClient.getPlayerProgress(playerId).then(result => { if (!cancelled) setProgress(result); }).catch((cause: unknown) => {
      if (!cancelled) setError(errorNotice(cause, 'load your skills'));
    });
    return () => { cancelled = true; };
  }, [playerId, request]);
  const rates = recurrence.report?.mistake_rates;
  const pressure = insights?.time_pressure;
  return <div className="progress-details">
    {patterns ? <HabitPanel playerId={playerId} patterns={patterns} onNavigate={onNavigate} /> : null}
    <Panel title="Your skills">
      {recurrence.error ? <div role="alert"><p>{recurrence.error}</p><Button onClick={recurrence.refresh}>Try again</Button></div>
        : rates ? <MistakeRates report={rates} onNavigate={onNavigate} /> : <LoadingLine>Loading your mistakes…</LoadingLine>}
      {error ? <div role="alert" data-testid="profile-error"><p>{error}</p><Button onClick={() => { setError(null); setRequest(value => value + 1); }}>Try again</Button></div>
        : !progress ? <LoadingLine>Loading your skills…</LoadingLine>
          : rates ? <OtherSkills skills={progress.skills} counted={rates.rates.filter(rate => rate.occurrences > 0).map(rate => rate.code)} /> : null}
    </Panel>
    <WhatYouKnow playerId={playerId} recurrence={recurrence} onNavigate={onNavigate} />
    <PatternRecurrencePanel source={recurrence} practice={patterns ? (patterns.recurring_diagnoses.length ? 'pattern' : 'none') : 'unavailable'} />
    {strength ? <PuzzleRatingHistory strength={strength} /> : null}
    {pressure ? <p>Time pressure: {pressure.share === null ? UNKNOWN : `${pressure.share.toFixed(1)}% of your moves (${pressure.pressure_moves} of ${pressure.valid_clock_moves}).`}</p> : null}
  </div>;
}

interface ProgressReports {
  insights: ProfileInsightsRead | null;
  strength: StrengthRead | null;
  patterns: PatternsReport | null;
  tests: BlindTestResult | null;
  errors: ReactNode[];
}

async function loadProgress(playerId: string): Promise<ProgressReports> {
  const [insights, strength, patterns, tests] = await Promise.allSettled([
    ApiClient.getPlayerInsights(playerId), ApiClient.getPlayerStrength(playerId), ApiClient.getPlayerPatterns(playerId), BlindTestApi.result(),
  ]);
  const errors: ReactNode[] = [];
  for (const [result, action] of [[insights, 'load your accuracy'], [strength, 'load your ratings'], [patterns, 'load your mistakes'], [tests, 'load your test results']] as const) {
    if (result.status === 'rejected') errors.push(errorNotice(result.reason, action));
  }
  return { insights: insights.status === 'fulfilled' ? insights.value : null, strength: strength.status === 'fulfilled' ? strength.value : null,
    patterns: patterns.status === 'fulfilled' ? patterns.value : null, tests: tests.status === 'fulfilled' ? tests.value : null, errors };
}

function hasFigures({ insights, strength, patterns, tests }: ProgressReports): boolean {
  return Boolean(tests || strength?.puzzle_rated_count || strength?.bot_cohorts.length || patterns?.recurring_diagnoses.length ||
    insights && (insights.overall.accuracy !== null || insights.time_pressure.share !== null ||
      ACCURACY_VIEWS.some(({ value }) => insights[value].some(figure => figure.accuracy !== null))));
}

export function ProfileScreen({ search = '', onNavigate }: { search?: string; onNavigate?: (path: string) => void } = {}) {
  return new URLSearchParams(search).get('tests') === 'answers' ? <BlindTestAnswers onNavigate={onNavigate} /> : <YourProgress onNavigate={onNavigate} />;
}

function YourProgress({ onNavigate }: { onNavigate?: (path: string) => void }) {
  const playerId = getActivePlayerId();
  const [reports, setReports] = useState<ProgressReports | null>(null);
  const [request, setRequest] = useState(0);
  const [more, setMore] = useState(false);
  useEffect(() => {
    let cancelled = false;
    void loadProgress(playerId).then(result => { if (!cancelled) setReports(result); });
    return () => { cancelled = true; };
  }, [playerId, request]);
  useEffect(() => {
    // The links to a part of this page, once that part is there.
    const part = window.location.hash.slice(1);
    if (reports && (part === 'recurring-pattern' || part === 'tests')) document.getElementById(part)?.scrollIntoView?.();
  }, [reports]);
  const empty = reports && !reports.errors.length && !hasFigures(reports);
  return <Column className="profile-screen" data-testid="profile-screen">
    <header><h1>Your progress</h1></header>
    {!reports ? <LoadingLine>Loading your progress…</LoadingLine> : empty
      ? <EmptyState title="Not enough games yet" action={<AppLink className="btn btn--primary progress-play" path="/play" onNavigate={onNavigate}>Play a game</AppLink>}>{null}</EmptyState>
      : <section className="progress-overview" aria-label="Progress summary">
      {reports.errors.length ? <div role="alert">{reports.errors.map((error, index) => <p key={index}>{error}</p>)}
        <Button onClick={() => setRequest(value => value + 1)}>Try again</Button></div> : null}
      {reports.insights || reports.strength ? <dl className="progress-figures">
        {reports.insights ? <div><dt>Accuracy</dt><dd>{accuracyText(reports.insights.overall)}</dd></div> : null}
        {reports.strength ? <div><dt>Puzzle rating</dt><dd>{puzzleRatingText(reports.strength.puzzle_rating, reports.strength.puzzle_rated_count, reports.strength.puzzle_provisional)}</dd></div> : null}
      </dl> : null}
      {reports.strength ? <BotResults strength={reports.strength} /> : null}
      {reports.patterns ? <PatternCard compact report={reports.patterns} onNavigate={onNavigate} /> : null}
      {reports.insights ? <AccuracyTable insights={reports.insights} /> : null}
      {reports.tests ? <BlindTestResultPanel result={reports.tests} onNavigate={onNavigate} /> : null}
      <CountingRules />
      <details className="study-rules" onToggle={event => { if (event.currentTarget.open) setMore(true); }}>
        <summary>More progress</summary>
        {more ? <MoreProgress playerId={playerId} patterns={reports.patterns} insights={reports.insights} strength={reports.strength} onNavigate={onNavigate} /> : null}
      </details>
    </section>}
  </Column>;
}
