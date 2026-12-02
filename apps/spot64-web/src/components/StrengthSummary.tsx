import type { BotResultsSample, StrengthRead } from '../api/types';
import { DECLARED_LEVEL_LABELS } from './OnboardingCard';
import { FeltPlate, LongList, Rules } from './Study';
import './Strength.css';

function plural(count: number, one: string, many: string): string {
  return `${count} ${count === 1 ? one : many}`;
}

function sampleText(sample: BotResultsSample): string {
  return `${plural(sample.sample_size, 'game', 'games')}: ${sample.wins} won, ${sample.draws} drawn, ${sample.losses} lost`;
}

function signed(value: number): string {
  return value > 0 ? `+${value}` : value < 0 ? `−${-value}` : '±0';
}

function clockText(initial: number, increment: number): string {
  const start = initial % 60 === 0 ? `${initial / 60} min` : `${initial} s`;
  return `${start} + ${increment} s`;
}

const TRENDS = { improving: 'better than', steady: 'about the same as', declining: 'worse than' } as const;

type Cohort = StrengthRead['bot_cohorts'][number];

function cohortTitle(cohort: Cohort): string {
  return `${cohort.engine} level ${cohort.bot_level} · ${cohort.time_control ? clockText(cohort.time_control.initial_seconds, cohort.time_control.increment_seconds) : 'No clock'}`;
}

/** A player's ratings; `forCoach` words them about the student instead of to the player. */
export function StrengthSummary({ strength, forCoach = false }: { strength: StrengthRead; forCoach?: boolean }) {
  const botGames = strength.bot_cohorts.reduce((total, cohort) => total + cohort.sample_size, 0);
  // Results of different bot versions stay apart; name the version only where titles would repeat.
  const titleCounts = new Map<string, number>();
  for (const cohort of strength.bot_cohorts) titleCounts.set(cohortTitle(cohort), (titleCounts.get(cohortTitle(cohort)) ?? 0) + 1);
  const recent = [...strength.puzzle_events].reverse().slice(0, 5);
  const recentChange = recent.length ? Math.round(recent[0].after) - Math.round(recent[recent.length - 1].before) : 0;
  return <div className="strength-summary">
    <FeltPlate label="Ratings in figures" figures={[
      { label: 'Puzzle rating', value: Math.round(strength.puzzle_rating), note: `${strength.puzzle_provisional ? 'Still settling · ' : ''}${plural(strength.puzzle_rated_count, 'rated puzzle', 'rated puzzles')}` },
      { label: 'Games against the bot', value: botGames, note: botGames ? 'Finished games that count' : 'None yet' },
      { label: 'Suggested bot level', value: strength.suggested_bot_level ?? '–', note: strength.declared_level
        ? `From ${forCoach ? 'their' : 'your'} level: ${DECLARED_LEVEL_LABELS[strength.declared_level]}`
        : forCoach ? 'No level set' : 'Set your level to get one' },
    ]} />
    <section>
      <h3>Puzzle rating</h3>
      {recent.length ? <>
        <p>{signed(recentChange)} over {forCoach ? 'the' : 'your'} last {plural(recent.length, 'rated puzzle', 'rated puzzles')}.</p>
        <Rules title="Each rated puzzle"><LongList items={[...strength.puzzle_events].reverse()} noun="rated puzzles" limit={5}>{shown => <ol className="rating-events" aria-label="Rated puzzles">
          {shown.map(event => <li key={event.sequence}>
            Puzzle {event.sequence}: {event.score >= 1 ? 'solved' : event.score <= 0 ? 'missed' : 'partly solved'}, {Math.round(event.before)} to {Math.round(event.after)} ({signed(Math.round(event.after) - Math.round(event.before))})
          </li>)}
        </ol>}</LongList></Rules>
      </> : <p>{forCoach ? 'No rated puzzles yet.' : 'Solve a rated puzzle to start your rating.'}</p>}
      <Rules><p>The puzzle rating starts at 1200 and moves up to 32 points with each rated puzzle. It is still settling for the first 20 rated puzzles. It is Spot64's own scale for puzzles, not a chess federation or website rating, and not a measure of any one skill.</p></Rules>
    </section>
    <section>
      <h3>Games against the bot</h3>
      {strength.bot_cohorts.length ? <ul className="bot-cohorts">{strength.bot_cohorts.map(cohort => <li key={`${cohort.provider}-${cohort.bot_level}-${cohort.bot_policy_version}-${cohort.time_control ? `${cohort.time_control.initial_seconds}+${cohort.time_control.increment_seconds}` : 'untimed'}`}>
        <h4>{cohortTitle(cohort)}{(titleCounts.get(cohortTitle(cohort)) ?? 0) > 1 ? ` · bot version ${cohort.bot_policy_version}` : ''}</h4>
        <p>{sampleText(cohort)}.</p>
        <p>{cohort.trend === 'insufficient_data'
          ? forCoach ? 'Ten games at this level and clock are needed to compare the last five with the five before.'
            : 'Play ten games at this level and clock to compare your last five with the five before.'
          : `${forCoach ? 'The' : 'Your'} last five (${sampleText(cohort.latest)}) went ${TRENDS[cohort.trend]} the five before (${sampleText(cohort.previous)}).`}</p>
      </li>)}</ul> : <p>{forCoach ? 'No finished games against the bot yet.' : 'Finish a game against the bot to see your results here.'}</p>}
      <Rules><p>{strength.disclosure}</p>
        <p>Results against the bot are not a human rating. Bot levels never change by themselves. Results from different bot versions ({[...new Set(strength.bot_cohorts.map(cohort => cohort.bot_policy_version))].join(', ') || 'none yet'}) are counted separately. No hints shown in Spot64 does not rule out takebacks or outside help.</p></Rules>
    </section>
  </div>;
}
