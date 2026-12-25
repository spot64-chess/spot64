import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { ApiClient, getActivePlayerId } from '../api/client';
import { DECLARED_LEVEL_LABELS } from './OnboardingCard';
import { StrengthSummary } from './StrengthSummary';
import { HabitPanel } from './HabitPanel';
import { LoadingLine, Panel } from './Primitives';
import { MeterTable, Rules } from './Study';
import { ProvisionalRule } from './provisional';
import { PatternRecurrencePanel, usePatternRecurrence, type RecurrenceSource } from './PatternRecurrencePanel';
import { MistakeCountLimit, OtherSkills } from './MistakeCounts';
import { MistakeRates } from './MistakeRates';
import { WhatYouKnow } from './WhatYouKnow';
import type {
  AccuracyFigure,
  DeclaredLevel,
  PatternsReport,
  PlayerProgressReport,
  ProfileInsightsRead,
  StrengthRead,
} from '../api/types';

function SkillsPanel({ progress, error, onRetry, source, onNavigate }: {
  progress: PlayerProgressReport | null;
  error: ReactNode | null;
  onRetry: () => void;
  source: RecurrenceSource;
  onNavigate?: (path: string) => void;
}) {
  const rates = source.report?.mistake_rates;
  return <Panel title="Your skills" className="profile-skills">
    {source.error ? <div role="alert"><p>Mistakes unavailable: {source.error}</p><button onClick={source.refresh}>Try again</button></div>
      : !rates ? <LoadingLine>Loading your mistakes…</LoadingLine>
        : <MistakeRates report={rates} onNavigate={onNavigate} />}
    {error ? <div role="alert" data-testid="profile-error"><p>Skills unavailable: {error}</p><button onClick={onRetry}>Try again</button></div>
      : !progress ? <LoadingLine>Loading your skills…</LoadingLine>
        : rates ? <OtherSkills skills={progress.skills} counted={rates.rates.filter(rate => rate.occurrences > 0).map(rate => rate.code)} /> : null}
  </Panel>;
}

function movesText(figure: AccuracyFigure): string {
  return figure.scored_moves === figure.eligible_moves ? `${figure.scored_moves}` : `${figure.scored_moves} of ${figure.eligible_moves}`;
}

function AccuracyTable({ title, column, figures }: { title: string; column: string; figures: AccuracyFigure[] }) {
  const counted = figures.filter(figure => figure.eligible_moves > 0);
  if (counted.length === 0) return null;
  return <section aria-label={title}>
    <h3>{title}</h3>
    <MeterTable caption={title} columns={[column, 'Accuracy', 'Moves']} rows={counted.map(figure => ({
      label: figure.label, share: figure.accuracy === null ? null : figure.accuracy / 100,
      value: figure.accuracy === null ? 'Not enough moves' : `${figure.accuracy.toFixed(1)}%`,
      sample: movesText(figure),
    }))} />
  </section>;
}

function InsightsPanel({ insights, error, onRetry }: { insights: ProfileInsightsRead | null; error: ReactNode | null; onRetry: () => void }) {
  return <Panel title="Accuracy in your games">
    {error ? <div role="alert"><p>Accuracy unavailable: {error}</p><button onClick={onRetry}>Try again</button></div>
      : !insights ? <LoadingLine>Loading accuracy…</LoadingLine>
        : insights.overall.eligible_moves === 0 ? <p>No analysed moves yet. Analyse a game to see your accuracy.</p>
          : <>
            <p className="profile-headline">{insights.overall.accuracy === null ? 'Not enough analysed moves yet for an overall figure.'
              : `Overall ${insights.overall.accuracy.toFixed(1)}% over ${movesText(insights.overall)} of your moves.`}</p>
            <div className="insight-grid">
              <AccuracyTable title="By phase" column="Phase" figures={insights.phases} />
              <AccuracyTable title="By colour" column="Colour" figures={insights.colours} />
              <AccuracyTable title="By opening" column="Opening" figures={insights.openings} />
            </div>
            <p>{insights.time_pressure.valid_clock_moves === 0 || insights.time_pressure.share === null
              ? 'Time pressure: your analysed games have no clock times.'
              : `Time pressure: ${insights.time_pressure.share.toFixed(1)}% of your moves were played with 30 seconds or less left (${insights.time_pressure.pressure_moves} of ${insights.time_pressure.valid_clock_moves}).`}</p>
          </>}
  </Panel>;
}

/** The declared level with a small form to change it; the introduction itself stays on Today. */
function LevelLine({ strength, onChange }: { strength: StrengthRead; onChange: () => void }) {
  const id = useId();
  const [editing, setEditing] = useState(false);
  const [level, setLevel] = useState<DeclaredLevel>(strength.declared_level ?? 'not_sure');
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  const [notice, setNotice] = useState('');
  const selected = useRef<HTMLInputElement>(null);
  useEffect(() => { if (editing) selected.current?.focus(); }, [editing]);
  const save = async (event: FormEvent) => {
    event.preventDefault();
    setPending(true); setError(null);
    try {
      const result = await ApiClient.updatePlayerOnboarding(getActivePlayerId(), { action: 'declare', declared_level: level });
      setEditing(false);
      setNotice(result.suggested_bot_level === null ? 'Level saved.' : `Bot level to try: ${result.suggested_bot_level}.`);
      onChange();
    } catch (cause) {
      setError(errorNotice(cause, 'save your level'));
    } finally { setPending(false); }
  };
  return <div className="profile-level">
    <p>Your level: <strong>{strength.declared_level ? DECLARED_LEVEL_LABELS[strength.declared_level] : 'Not set'}</strong>
      {' '}<button aria-expanded={editing} onClick={() => { setEditing(value => !value); setNotice(''); setError(null); }}>
        {editing ? 'Close' : strength.declared_level ? 'Change' : 'Set your level'}</button></p>
    <p role="status">{notice}</p>
    {editing ? <form onSubmit={event => void save(event)}>
      <fieldset disabled={pending}>
        <legend>How would you describe your chess experience?</legend>
        {Object.entries(DECLARED_LEVEL_LABELS).map(([value, label]) => <label key={value} className="onboarding-choice">
          <input ref={level === value ? selected : undefined} type="radio" name={`${id}-level`} value={value}
            checked={level === value} onChange={() => setLevel(value as DeclaredLevel)} />
          {label}
        </label>)}
      </fieldset>
      <button type="submit" className="btn btn--primary" disabled={pending}>Save level</button>
    </form> : null}
    {error ? <p role="alert">{error}</p> : null}
  </div>;
}

export function ProfileScreen({ onNavigate }: { onNavigate?: (path: string) => void } = {}) {
  const playerId = getActivePlayerId();
  const [progress, setProgress] = useState<PlayerProgressReport | null>(null);
  const [progressError, setProgressError] = useState<ReactNode>(null);
  const [progressRequest, setProgressRequest] = useState(0);
  const [patterns, setPatterns] = useState<PatternsReport | null>(null);
  const [patternsError, setPatternsError] = useState<ReactNode>(null);
  const [patternsRequest, setPatternsRequest] = useState(0);
  const [strength, setStrength] = useState<StrengthRead | null>(null);
  const [strengthError, setStrengthError] = useState<ReactNode>(null);
  const [strengthRequest, setStrengthRequest] = useState(0);
  const refreshStrength = useCallback(() => setStrengthRequest(value => value + 1), []);
  const [insights, setInsights] = useState<ProfileInsightsRead | null>(null);
  const [insightsError, setInsightsError] = useState<ReactNode>(null);
  const [insightsRequest, setInsightsRequest] = useState(0);
  const recurrence = usePatternRecurrence(playerId);

  // Each section loads on its own and shows as soon as its data arrives.
  useEffect(() => {
    let cancelled = false;
    setProgressError(null);
    void ApiClient.getPlayerProgress(playerId).then(result => {
      if (!cancelled) setProgress(result);
    }).catch(cause => {
      if (!cancelled) setProgressError(errorNotice(cause, 'load your skills'));
    });
    return () => { cancelled = true; };
  }, [playerId, progressRequest]);

  useEffect(() => {
    let cancelled = false;
    // A new player or a retry starts from nothing: the previous report no longer describes this player.
    setPatterns(null);
    setPatternsError(null);
    void ApiClient.getPlayerPatterns(playerId).then(result => {
      if (!cancelled) setPatterns(result);
    }).catch(cause => {
      if (!cancelled) setPatternsError(errorNotice(cause, 'load your patterns'));
    });
    return () => { cancelled = true; };
  }, [playerId, patternsRequest]);

  const patternsReady = patterns !== null || patternsError !== null;
  useEffect(() => {
    if (patternsReady && window.location.hash === '#recurring-pattern') {
      document.getElementById('recurring-pattern')?.scrollIntoView();
    }
  }, [patternsReady]);

  useEffect(() => {
    let cancelled = false;
    setStrengthError(null);
    void ApiClient.getPlayerStrength(playerId).then(result => {
      if (!cancelled) setStrength(result);
    }).catch(cause => {
      if (!cancelled) setStrengthError(errorNotice(cause, 'load your strength'));
    });
    return () => { cancelled = true; };
  }, [playerId, strengthRequest]);

  useEffect(() => {
    let cancelled = false;
    setInsights(null);
    setInsightsError(null);
    void ApiClient.getPlayerInsights(playerId).then(result => {
      if (!cancelled) setInsights(result);
    }).catch(cause => {
      if (!cancelled) setInsightsError(errorNotice(cause, 'load your accuracy'));
    });
    return () => { cancelled = true; };
  }, [playerId, insightsRequest]);

  const provisional = patterns?.provisional.length || recurrence.report?.patterns.some(pattern => pattern.provisional)
    || recurrence.report?.mistake_rates.rates.some(rate => rate.provisional);
  return (
    <div className="profile-screen working-screen" data-testid="profile-screen">
      <header><h1>Profile</h1></header>
      <section aria-label="Profile reports" className="profile-sections">
        <SkillsPanel progress={progress} error={progressError} onRetry={() => setProgressRequest(value => value + 1)}
          source={recurrence} onNavigate={onNavigate} />
        <WhatYouKnow key={playerId} playerId={playerId} recurrence={recurrence} onNavigate={onNavigate} />
        {patternsError ? <Panel id="recurring-pattern" title="Recurring pattern"><div role="alert"><p>Patterns unavailable: {patternsError}</p>
          <button onClick={() => setPatternsRequest(value => value + 1)}>Try again</button></div></Panel>
          : patterns ? <HabitPanel playerId={playerId} patterns={patterns} onNavigate={onNavigate} />
            : <Panel id="recurring-pattern" title="Recurring pattern"><LoadingLine>Loading patterns…</LoadingLine></Panel>}
        <Panel title="Your ratings">
          {strengthError ? <div role="alert"><p>Ratings unavailable: {strengthError}</p><button onClick={refreshStrength}>Try again</button></div>
            : strength ? <>
              <LevelLine strength={strength} onChange={refreshStrength} />
              <StrengthSummary strength={strength} />
            </> : <LoadingLine>Loading ratings…</LoadingLine>}
        </Panel>
        <InsightsPanel insights={insights} error={insightsError} onRetry={() => setInsightsRequest(value => value + 1)} />
        <Rules>
          <p>Mistake figures count your moves in analysed games, with newer games counting more.</p>
          <MistakeCountLimit />
          <p>Lesson and puzzle figures count first tries without hints.</p>
          <p>Bot results compare your last five games with the five before at the same bot level and clock.</p>
          <p>Accuracy counts analysed moves that kept the position.</p>
          {provisional ? <ProvisionalRule /> : null}
        </Rules>
      </section>
      <PatternRecurrencePanel source={recurrence} practice={patternsError ? 'unavailable'
        : patterns ? (patterns.recurring_diagnoses.length ? 'pattern' : 'none') : 'loading'} />
    </div>
  );
}
