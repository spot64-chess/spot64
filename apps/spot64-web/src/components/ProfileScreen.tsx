import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useCallback, useEffect, useId, useRef, useState } from 'react';
import type { FormEvent, MouseEvent } from 'react';
import { ApiClient, getActivePlayerId } from '../api/client';
import { DECLARED_LEVEL_LABELS } from './OnboardingCard';
import { StrengthSummary } from './StrengthSummary';
import { HabitPanel } from './HabitPanel';
import { Panel } from './Primitives';
import { LongList, MeterTable, Rules } from './Study';
import { PatternRecurrencePanel } from './PatternRecurrencePanel';
import { lossText, moveLabel, movePath } from './moveLabel';
import { skillLevel } from './skillLevel';
import type {
  AccuracyFigure,
  DeclaredLevel,
  PatternsReport,
  PlayerProgressReport,
  ProfileInsightsRead,
  StrengthRead,
} from '../api/types';

function percent(share: number): string {
  return `${Math.round(share * 100)}%`;
}

/** A link that stays in the app shell when it can, like the other screens' move links. */
function AppLink({ path, onNavigate, children }: { path: string; onNavigate?: (path: string) => void; children: string }) {
  return <a href={path} onClick={(event: MouseEvent<HTMLAnchorElement>) => {
    if (!onNavigate || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    onNavigate(path);
  }}>{children}</a>;
}

function SkillsPanel({ progress, patterns, error, onRetry, onNavigate }: {
  progress: PlayerProgressReport | null;
  patterns: PatternsReport | null;
  error: ReactNode | null;
  onRetry: () => void;
  onNavigate?: (path: string) => void;
}) {
  const skills = [...(progress?.skills ?? [])].sort((a, b) => a.mastery - b.mastery);
  const moves = patterns?.skill_moves ?? {};
  const weak = skills.filter(skill => skillLevel(skill.mastery) === 'Needs work' && moves[skill.concept]?.length);
  return <Panel title="Your skills" className="profile-skills">
    {error ? <div role="alert" data-testid="profile-error"><p>Skills unavailable: {error}</p><button onClick={onRetry}>Try again</button></div>
      : !progress ? <p className="ui-loading" role="status">Loading your skills…</p>
        : skills.length === 0 ? <p>No skills yet. Analyse a game or answer a lesson to see them.</p>
          : <>
            <MeterTable caption="Skills, weakest first" columns={['Skill', 'Level', 'Seen in your games']}
              rows={skills.map(skill => ({
                label: skill.name, share: skill.mastery, value: skillLevel(skill.mastery),
                sample: moves[skill.concept]?.length ? `${moves[skill.concept].length} ${moves[skill.concept].length === 1 ? 'move' : 'moves'}` : '–',
              }))} />
            {weak.map(skill => <section key={skill.concept} className="skill-moves" aria-label={`Where ${skill.name} showed up`}>
              <h3>Where {skill.name.toLowerCase()} showed up</h3>
              <LongList items={moves[skill.concept]} noun="moves" limit={3}>{shown => <ul className="support-list">
                {shown.map(move => <li key={`${move.game_id}-${move.ply}`}>
                  <AppLink path={movePath(move)} onNavigate={onNavigate}>{moveLabel(move)}</AppLink>
                  {lossText(move.loss) ? <span className="meta"> · {lossText(move.loss)}</span> : null}
                </li>)}
              </ul>}</LongList>
            </section>)}
            <Rules><p>Each skill starts as a guess and moves with your lesson answers, puzzles, Famous Games answers and the good moves in your analysed games. Needs work is below 40%, Improving below 70% and Solid from 70%. Spot64 cannot tell whether you had outside help.</p>
              <ul>{skills.map(skill => <li key={skill.concept}>{skill.name}: {percent(skill.mastery)}, give or take {percent(skill.uncertainty)}</li>)}</ul></Rules>
          </>}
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
      : !insights ? <p role="status">Loading accuracy…</p>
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
            <Rules><p>Accuracy is the share of your analysed moves that kept the position, counted across all your games. It is not a game score or another site's accuracy.</p>
              <p>The opening is the first ten moves. After that it is an endgame when each side's pieces other than pawns and king add up to 26 or less (queen 9, rook 5, bishop and knight 3); otherwise a middlegame.</p>
              <p>Time pressure counts only timed games with a clock time after each move that matches the saved moves; {insights.time_pressure.valid_clock_moves} of {insights.time_pressure.eligible_moves} of your moves have one.</p></Rules>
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
      setNotice(`Saved. Suggested bot level: ${result.suggested_bot_level ?? 'none'}.`);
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
      <p className="meta">Spot64 uses it to suggest a bot level. It is not a rating.</p>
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

  return (
    <div className="profile-screen working-screen" data-testid="profile-screen">
      <header><p className="eyebrow">Your progress</p><h1>Profile</h1></header>
      <section aria-label="Profile reports" className="profile-sections">
        <SkillsPanel progress={progress} patterns={patterns} error={progressError}
          onRetry={() => setProgressRequest(value => value + 1)} onNavigate={onNavigate} />
        {patternsError ? <Panel id="recurring-pattern" title="Recurring pattern"><div role="alert"><p>Patterns unavailable: {patternsError}</p>
          <button onClick={() => setPatternsRequest(value => value + 1)}>Try again</button></div></Panel>
          : patterns ? <HabitPanel playerId={playerId} patterns={patterns} onNavigate={onNavigate} />
            : <Panel id="recurring-pattern" title="Recurring pattern"><p role="status">Loading patterns…</p></Panel>}
        <Panel title="Your ratings">
          {strengthError ? <div role="alert"><p>Ratings unavailable: {strengthError}</p><button onClick={refreshStrength}>Try again</button></div>
            : strength ? <>
              <LevelLine strength={strength} onChange={refreshStrength} />
              <StrengthSummary strength={strength} />
            </> : <p role="status">Loading ratings…</p>}
        </Panel>
        <InsightsPanel insights={insights} error={insightsError} onRetry={() => setInsightsRequest(value => value + 1)} />
      </section>
      <PatternRecurrencePanel key={playerId} playerId={playerId} practice={patternsError ? 'unavailable'
        : patterns ? (patterns.recurring_diagnoses.length ? 'pattern' : 'none') : 'loading'} />
    </div>
  );
}
