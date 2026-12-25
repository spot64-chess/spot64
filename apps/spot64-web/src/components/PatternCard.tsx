import { errorNotice } from './ErrorNotice';
import { useState } from 'react';
import type { ReactNode } from 'react';
import { ApiClient } from '../api/client';
import { foundationsUnitPath } from '../foundationsRoute';
import type { PatternsReport, PatternsSummaryReport } from '../api/types';
import { AppLink } from './AppLink';
import { Button, Panel } from './Primitives';
import { mistakeName } from './provisional';
import { LongList, Rules } from './Study';
import { lossText, moveLabel, movePath } from './moveLabel';

/** The top recurring pattern; `owner={false}` is a coach's read-only view of a student's. */
export function PatternCard({ report, owner = true, onNavigate, children, compact = false, detailsOnly = false }: {
  report: PatternsReport | PatternsSummaryReport;
  owner?: boolean;
  compact?: boolean;
  detailsOnly?: boolean;
  onNavigate?: (path: string) => void;
  children?: ReactNode;
}) {
  const patterns = report.recurring_diagnoses;
  let first = 0;
  if (compact) {
    for (let index = 1; index < patterns.length; index++) {
      if (patterns[index].occurrence_count > patterns[first].occurrence_count) first = index;
    }
  }
  const pattern = patterns[first];
  const provisional = pattern ? report.provisional.includes(pattern.diagnosis) : false;
  // A coach's view of a student's pattern has no supporting moves or practice themes.
  const practiceThemes = pattern && 'practice_themes' in pattern ? pattern.practice_themes : [];
  const supportingMoves = pattern && 'supporting_moves' in pattern ? pattern.supporting_moves : [];
  const studyUnits = pattern && owner && !compact && 'study_units' in report ? report.study_units?.[pattern.diagnosis] : undefined;
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState<ReactNode>('');
  const [dailyFallback, setDailyFallback] = useState(false);
  const practice = async () => {
    setPending(true); setMessage(''); setDailyFallback(false);
    try {
      let offset = 0;
      while (true) {
        const page = await ApiClient.getPuzzleMistakes(offset);
        const item = page.items.find(item => item.diagnosis === pattern?.diagnosis && item.attempts_remaining > 0);
        if (item) {
          const query = new URLSearchParams({ lesson: item.lesson_id, game: item.game_id });
          for (const theme of practiceThemes) query.append('fallbackTheme', theme);
          const path = `/puzzles?${query}`;
          if (onNavigate) onNavigate(path); else window.location.assign(path);
          return;
        }
        if (!page.has_more) break;
        offset = page.offset + page.limit;
      }
      const modes = await ApiClient.getPuzzleModes();
      const theme = practiceThemes.find(value => modes.themes.includes(value));
      if (theme) {
        const path = `/puzzles?theme=${encodeURIComponent(theme)}`;
        if (onNavigate) onNavigate(path); else window.location.assign(path);
        return;
      }
      setMessage('No more practice is available for this pattern right now.');
      setDailyFallback(true);
    } catch (failure) {
      setMessage(errorNotice(failure, 'load practice for this pattern'));
      setDailyFallback(true);
    } finally { setPending(false); }
  };
  const practiceAction = <><Button disabled={pending} onClick={() => void practice()}>{pending ? 'Finding practice…' : compact ? 'Practise' : 'Practise this pattern'}</Button>
    {message ? <p role="status">{message}</p> : null}
    {dailyFallback ? <AppLink path="/puzzles" onNavigate={onNavigate}>Daily puzzles — may be unrelated</AppLink> : null}</>;
  if (compact) return <Panel id="recurring-pattern" title="Your most frequent mistake">
    {report.status === 'insufficient_data' ? <p>Not enough games yet.</p>
      : pattern ? <>
        <p>{mistakeName(pattern.name, provisional)}</p>
        {practiceAction}
      </>
        : <p>No mistake repeats across {report.minimum_occurrences} games yet.</p>}
  </Panel>;
  return <Panel id={owner && !detailsOnly ? 'recurring-pattern' : undefined} aria-label="Recurring pattern">
    <h2>Recurring pattern</h2>
    {report.status === 'insufficient_data' ? <p>{owner ? `Analyse at least ${report.minimum_occurrences} of your games to look for patterns.`
      : `Not enough analysed games yet: a pattern needs ${report.minimum_occurrences}.`}</p>
      : !pattern ? <p>No mistake repeats across {report.minimum_occurrences} games yet.</p>
        : <>
          <h3>{mistakeName(pattern.name, provisional)}</h3>
          {studyUnits?.length ? <ul>{studyUnits.map(unit => <li key={unit.id}>
            <AppLink path={foundationsUnitPath(unit.id)} onNavigate={onNavigate}>Study: {unit.title}</AppLink>
          </li>)}</ul> : null}
          <p>{pattern.template}</p>
          <p>Found in {pattern.occurrence_count} games ({pattern.total_occurrences} moves).</p>
          {owner ? <>
            <LongList items={supportingMoves} limit={3} noun="moves">{shown =>
              <ul className="support-list">{shown.map((move, index) => {
                const skillMove = 'skill_moves' in report ? report.skill_moves?.[pattern.diagnosis]?.find(item => item.game_id === move.game_id && item.ply === move.ply) : undefined;
                const loss = lossText(move.loss);
                return <li key={`${move.game_id}-${move.ply}`}>
                  <AppLink path={movePath(move)} onNavigate={onNavigate}>{skillMove ? moveLabel(skillMove) : `Move in game ${index + 1}`}{loss ? ` · ${loss}` : null}</AppLink>
                </li>;
              })}</ul>
            }</LongList>
            {!detailsOnly ? practiceAction : null}
            {children}
          </> : null}
        </>}
    {pattern ? <Rules title="See the cost of these moves">
      <p>{pattern.observed_loss === null ? 'Not enough scored moves yet.'
        : `These moves lost ${(pattern.observed_loss * 100).toFixed(1)} percentage points of winning chances in total.`}</p>
      <p>Moves scored: {pattern.scored_occurrences} of {pattern.total_occurrences}.</p>
    </Rules> : null}
  </Panel>;
}
