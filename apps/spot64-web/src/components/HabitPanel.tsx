import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useEffect, useId, useRef, useState } from 'react';
import { ApiClient } from '../api/client';
import type { HabitSummaryRead, HabitTargetRead, PatternsReport, PuzzleStreakRead } from '../api/types';
import { AppLink } from './AppLink';
import { PatternCard } from './PatternCard';
import { utcText } from './dateText';
import { movePath } from './moveLabel';
import { LoadingLine, Panel, ProgressBar } from './Primitives';
import { Rules } from './Study';
import './HabitPanel.css';

const TARGET_STATUSES: Record<string, string> = {
  practicing: 'Practising this pattern',
  observing: 'Checking your next games',
  met: 'Game check complete',
  invalidated: 'Progress can no longer be checked',
};

const DEFAULT_GOAL = 3;

function TargetEvidence({ target, pending, onRefresh, onNavigate }: {
  target: HabitTargetRead;
  pending: boolean;
  onRefresh: () => void;
  onNavigate?: (path: string) => void;
}) {
  const status = TARGET_STATUSES[target.status] ?? target.status;

  return <div className="habit-target">
    <h3>Practice progress</h3>
    <p>Status: {status}.</p>
    {target.award ? <>
      <p><strong>Practice goal reached</strong>{target.invalidity_reason ? ' (past result)' : ''}</p>
      <p>{target.invalidity_reason ? 'At the time, the mistake' : 'The mistake'} was not found in five games that counted.</p>
    </> : null}
    {target.invalidity_reason ? <p>Progress can no longer be checked: {target.invalidity_reason}. Past goals reached still count.</p> : null}
    <p>Practice: {target.practice_count} of 3 first-try solves; {target.practice_game_count} of 2 games needed.</p>
    <p>New games checked: {target.eligible_window_count} of 5.</p>
    {target.blocking_game ? <p>
      {target.blocking_game.reason === 'unfinished' ? <>Waiting for this unfinished game: <AppLink path={`/play?session=${encodeURIComponent(target.blocking_game.session_id)}`} onNavigate={onNavigate}>Resume or resign this game</AppLink>.</> :
        <>Waiting for an earlier game’s analysis: <AppLink path={`/games/${encodeURIComponent(target.blocking_game.game_id)}/analysis`} onNavigate={onNavigate}>Review the game awaiting analysis</AppLink>.</>}
    </p> : null}
    <Rules><p>Only finished, fully analysed games played on Spot64 count, with a known side, at least 20 of your moves and every one of your moves scored. Imported games do not count. Finding this mistake again, in a saved lesson or a still-valid analysis observation, restarts the five-game check.</p>
    <p>Three first-try solves from different positions across at least two games are needed. Not enough retries means there is not enough evidence; similar theme puzzles cannot substitute. Lesson hints are reported by the app; a first-try solve does not prove someone played without help. To detect a mistake, the first pass of analysis looks for a swing of at least 150 centipawns. Smaller or missed mistakes can remain. This is not proof that the habit is gone for good or that the pattern is mastered.</p></Rules>
    <details>
      <summary>See the evidence behind your progress</summary>
      <pre>{JSON.stringify({ pattern_at_start: target.pattern_snapshot, practice_count: target.practice_count,
        practice_game_count: target.practice_game_count, eligible_window_count: target.eligible_window_count,
        award: target.award, invalidity_reason: target.invalidity_reason }, null, 2)}</pre>
    </details>
    <button disabled={pending} onClick={onRefresh}>Refresh progress for {target.pattern_snapshot.name}</button>
    <p className="meta">Refresh records any new problem with the game check. Opening this page does not award or remove progress.</p>
  </div>;
}

export function HabitPanel({ playerId, patterns, onNavigate, today = false }: {
  playerId: string;
  patterns: PatternsReport;
  onNavigate?: (path: string) => void;
  today?: boolean;
}) {
  const [summary, setSummary] = useState<HabitSummaryRead | null>(null);
  const [streak, setStreak] = useState<PuzzleStreakRead | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [streakError, setStreakError] = useState<ReactNode>(null);
  const [goalError, setGoalError] = useState<ReactNode>(null);
  const [changeError, setChangeError] = useState<ReactNode>(null);
  const refreshedReset = useRef<string | null>(null);
  const [goalInput, setGoalInput] = useState('3');
  const [editingGoal, setEditingGoal] = useState(false);
  const [pending, setPending] = useState(false);
  const [request, setRequest] = useState(0);
  const [message, setMessage] = useState('');
  const generation = useRef(0);
  const errorRef = useRef<HTMLDivElement>(null);
  const messageRef = useRef<HTMLParagraphElement>(null);
  const goalId = useId();
  const helpId = useId();
  const goalFormId = useId();

  useEffect(() => {
    const current = ++generation.current;
    setError(null);
    setStreakError(null);
    setGoalError(null);
    setChangeError(null);
    setPending(false);
    setMessage('');
    setSummary(null);
    setStreak(null);
    void ApiClient.getPlayerHabit(playerId).then(result => {
      if (generation.current !== current) return;
      setSummary(result);
      setGoalInput(String(result.pending_goal ?? result.goal));
    }).catch((cause: unknown) => {
      if (generation.current === current) setError(errorNotice(cause, 'load your daily goal and progress'));
    });
    if (today) {
      void ApiClient.getPuzzleModes().then(result => {
        if (generation.current === current) setStreak(result.streak);
      }).catch((cause: unknown) => {
        if (generation.current === current) setStreakError(errorNotice(cause, 'load your puzzle streak'));
      });
    }
    return () => { generation.current += 1; };
  }, [playerId, request, today]);

  useEffect(() => {
    if (!summary || pending) return;
    const reset = Date.parse(summary.reset_at);
    if (!Number.isFinite(reset)) return;
    const refreshIfDue = () => {
      if (Date.now() < reset || refreshedReset.current === `${playerId}:${summary.reset_at}`) return;
      refreshedReset.current = `${playerId}:${summary.reset_at}`;
      setRequest(value => value + 1);
    };
    const timer = window.setTimeout(refreshIfDue, Math.max(0, reset - Date.now()));
    const onVisibility = () => { if (document.visibilityState === 'visible') refreshIfDue(); };
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener('visibilitychange', onVisibility);
    };
  }, [summary, pending, playerId]);

  useEffect(() => { if (error || streakError || goalError || changeError) errorRef.current?.focus(); }, [error, streakError, goalError, changeError]);
  useEffect(() => { if (message) messageRef.current?.focus(); }, [message]);

  async function act(action: () => Promise<HabitSummaryRead>, success: string, isGoal = false) {
    const current = generation.current;
    setPending(true);
    if (isGoal) setGoalError(null);
    else setChangeError(null);
    setMessage('');
    try {
      const result = await action();
      if (generation.current !== current) return;
      setSummary(result);
      setGoalInput(String(result.pending_goal ?? result.goal));
      setMessage(success);
    } catch (cause: unknown) {
      if (generation.current === current) {
        (isGoal ? setGoalError : setChangeError)(errorNotice(cause, 'save your habit change'));
      }
    } finally {
      if (generation.current === current) setPending(false);
    }
  }

  const top = patterns.status === 'recurring_diagnosis' ? patterns.recurring_diagnoses[0] : undefined;
  const topTarget = summary?.targets.find(target => target.code === top?.diagnosis);
  const otherTargets = summary?.targets.filter(target => target.code !== top?.diagnosis) ?? [];

  const hasHabitHistory = Boolean(summary && (
    summary.qualifying_solves > 0 || summary.best_streak > 0 || summary.pending_goal !== null || summary.goal !== DEFAULT_GOAL
    || summary.days.some(day => day.utc_day !== summary.utc_day || day.qualifying_solves > 0 || day.withdrawn_sources > 0)
  ) || (streak && (streak.current > 0 || streak.best > 0)));
  const showDaily = !today || hasHabitHistory || Boolean(error || streakError || goalError || changeError || message || pending);

  const dailyPanel = showDaily ? <Panel className={`habit-daily${today ? '' : ' habit-daily--compact'}`} aria-label={today ? 'Your daily goal' : 'Daily goal'}>
      <h2>{today ? 'Your daily goal' : 'Daily goal'}</h2>
      {(error || streakError || goalError || changeError) ? <div role="alert" tabIndex={-1} ref={errorRef}>
        {error ? <p>{error}</p> : null}
        {streakError ? <p>{streakError}</p> : null}
        {goalError ? <p>{goalError}</p> : null}
        {changeError ? <p>{changeError}</p> : null}
        {(error || streakError) ? <button disabled={pending} onClick={() => setRequest(value => value + 1)}>Retry daily goal and progress</button> : null}
      </div> : null}
      {message ? <p role="status" tabIndex={-1} ref={messageRef}>{message}</p> : null}
      {!summary && !error ? <LoadingLine>Loading daily goal…</LoadingLine> : null}
      {summary ? <>
        {today ? <>
          <ProgressBar label="Today's solves" value={summary.qualifying_solves} max={summary.goal} valueText={`${summary.qualifying_solves} of ${summary.goal}`} />
          <p><time dateTime={summary.utc_day}>{summary.utc_day}</time>: {summary.qualifying_solves} of {summary.goal} solved · {summary.remaining} remaining.</p>
          <p>Today is in progress until <time dateTime={summary.reset_at}>{new Date(summary.reset_at).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' })}</time> local time, even when the goal is reached.</p>
          <p><strong>Day streak:</strong> {summary.current_streak} (best {summary.best_streak}). A missed day breaks this streak.</p>
          <p><strong>Practice available:</strong> {summary.supply.remaining_daily_slots} daily puzzles left · {summary.supply.eligible_lesson_retries} lesson retries · Extra puzzle modes {summary.supply.extra_modes_available ? 'available' : 'unavailable'}.</p>
          <Rules title="About practice availability"><p>Not all available practice counts. Repeated positions and earlier lesson attempts can prevent retries from counting. Your goal does not drop when fewer puzzles or lessons are available.</p></Rules>
        </> : <>
          <p>Today: {summary.qualifying_solves} of {summary.goal} solved</p>
          <ProgressBar label="Today's solves" value={summary.qualifying_solves} max={summary.goal} valueText={`${summary.qualifying_solves} of ${summary.goal}`} />
          <p>Day streak: {summary.current_streak} (best {summary.best_streak})</p>
          <button aria-expanded={editingGoal} aria-controls={editingGoal ? goalFormId : undefined} disabled={pending} onClick={() => setEditingGoal(value => !value)}>Edit goal</button>
        </>}
        {today || editingGoal ? <form id={goalFormId} onSubmit={event => {
          event.preventDefault();
          const goal = Number(goalInput);
          if (!Number.isSafeInteger(goal) || goal < 1) {
            setGoalError('Enter a positive whole-number goal. Today’s goal will not change.');
            return;
          }
          void act(() => ApiClient.updateHabitGoal(playerId, goal), 'Goal saved for tomorrow. Today’s goal is unchanged.', true);
        }}>
          <label htmlFor={goalId}>Puzzles and lessons to solve each day</label>
          <input id={goalId} type="number" min="1" step="1" required value={goalInput} disabled={pending}
            aria-describedby={helpId} aria-invalid={goalError ? true : undefined}
            onChange={event => { setGoalInput(event.target.value); setGoalError(null); }} />
          <p id={helpId}>A new goal starts tomorrow.</p>
          <button type="submit" disabled={pending}>{pending ? 'Saving goal…' : 'Save goal'}</button>
        </form> : null}
        {summary.pending_goal !== null ? <p>Next goal: {summary.pending_goal} solves, starting {summary.pending_effective_day}.</p> : null}
        {today ? <>
          <h3>Day history</h3>
          {summary.days.length ? <ol className="habit-calendar" aria-label="Day history">
            {summary.days.map(day => <li key={day.utc_day}>
              <time dateTime={day.utc_day}>{day.utc_day}</time>: {day.qualifying_solves}/{day.goal} · {day.utc_day === summary.utc_day ? (day.met ? 'Goal reached; in progress' : 'In progress') : day.met ? 'Met' : 'Not met'}
              {day.withdrawn_sources > 0 ? <span> · {day.withdrawn_sources} no longer count; goals reached still stand</span> : null}
            </li>)}
          </ol> : <p>No recorded days yet.</p>}
        </> : null}
        <Rules title="What counts"><p>{summary.evidence_limits}</p>
        <p>Days follow UTC and today ends at {utcText(summary.reset_at)}. A missed completed day breaks the day streak.</p>
        <p>Finished puzzles solved without hints count when the server records a matching attempt. Trusted, still-available lessons from your own games count when the server marks the first recorded attempt correct and the app reports no hints. Lesson answers and hints are available to the app, so this does not prove independent play.</p>
        <p>Repeated positions count only once per day, even across modes. Starts, time, hints, wrong answers, exhausted or other players’ lessons, ungraded answers, transfer and opening attempts do not count. Goals and practice targets do not add mastery or rating points.</p></Rules>
        {today ? <button disabled={pending} onClick={() => setRequest(value => value + 1)}>Refresh daily goal and progress</button> : null}
      </> : null}
      {today ? <>
        <h3>Puzzle solve streak (separate)</h3>
        {streak ? <p>{streak.current} in a row (best {streak.best}).{streak.reset_reason ? ` Reset reason: ${streak.reset_reason}.` : ''}</p>
          : !streakError ? <LoadingLine>Loading puzzle solve streak…</LoadingLine> : null}
        <p>This counts consecutive puzzles solved, not days of practice.</p>
      </> : null}
    </Panel> : null;

  const patternPanels = <>
    {!today || top ? <PatternCard report={patterns} onNavigate={onNavigate} showStudy={!today}>
      {topTarget ? <TargetEvidence target={topTarget} pending={pending} onNavigate={onNavigate} onRefresh={() => void act(
        () => ApiClient.refreshHabitTarget(playerId, topTarget.id), 'Progress refreshed. Past goals reached still count.',
      )} />
        : summary && top && patterns.status === 'recurring_diagnosis' ? <div className="habit-target">
          <button disabled={pending} onClick={() => void act(
            () => ApiClient.startHabitTarget(playerId, top.diagnosis), 'Now tracking this pattern, even if another pattern becomes more common.',
          )}>Track my progress on {top.name}</button>
          <p>Spot64 counts your first-try solves of this pattern in at least two games, then checks your next five games for it.</p>
          <Rules><p>Three first-try solves from different positions across at least two games are needed. Not enough retries means there is not enough evidence; similar theme puzzles cannot substitute.</p>
          <p>Lesson hints are reported by the app. The minimum swing analysis looks for is 150 centipawns. Tracking is not proof that the habit is gone or that the pattern is mastered.</p></Rules>
        </div> : null}
    </PatternCard> : null}
    {otherTargets.map(target => <Panel aria-label={`Tracked pattern: ${target.pattern_snapshot.name}`} key={target.id}>
      <h2>Tracked pattern: {target.pattern_snapshot.name}</h2>
      <p>You are still tracking this pattern from earlier in your games.</p>
      <p>{target.pattern_snapshot.template}</p>
      <p>When tracking began: found in {target.pattern_snapshot.occurrence_count} games ({target.pattern_snapshot.total_occurrences} moves).</p>
      <ul className="support-list">{target.pattern_snapshot.supporting_moves?.map((move, index) => <li key={`${move.game_id}-${move.ply}`}>
        <AppLink path={movePath(move)} onNavigate={onNavigate}>Move in game {index + 1}</AppLink>
      </li>)}</ul>
      <Rules><p>When tracking began, {target.pattern_snapshot.scored_occurrences} of {target.pattern_snapshot.total_occurrences} moves had a score.</p></Rules>
      <TargetEvidence target={target} pending={pending} onNavigate={onNavigate} onRefresh={() => void act(
        () => ApiClient.refreshHabitTarget(playerId, target.id), 'Progress refreshed. Past goals reached still count.',
      )} />
    </Panel>)}
  </>;

  return <div className={`habit-panels${today ? ' today-habits' : ' profile-habits'}`}>
    {today ? <>{dailyPanel}{patternPanels}</> : <>{patternPanels}{dailyPanel}</>}
  </div>;
}
