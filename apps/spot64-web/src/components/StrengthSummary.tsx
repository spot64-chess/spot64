import type { BotResultsSample, StrengthRead } from '../api/types';
import { FigureStrip, LongList, Rules } from './Study';
import { puzzleRatingText } from './puzzleRating';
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

function clockText(initial: number, increment = 0): string {
  const start = initial % 60 === 0 ? `${initial / 60} min` : `${initial} s`;
  return `${start} + ${increment} s`;
}

const TRENDS = { improving: 'better than', steady: 'about the same as', declining: 'worse than' } as const;

type Cohort = StrengthRead['bot_cohorts'][number];

function cohortTitle(cohort: Cohort): string {
  // Two engines can play the same level; only another engine than Spot64's own needs its name.
  return `${cohort.engine === 'Stockfish' ? 'Bot' : cohort.engine} level ${cohort.bot_level} · ${cohort.time_control ? clockText(cohort.time_control.initial_seconds, cohort.time_control.increment_seconds) : 'No clock'}`;
}

/** A player's ratings; `forCoach` words them about the student instead of to the player. */
export function StrengthSummary({ strength, forCoach = false }: { strength: StrengthRead; forCoach?: boolean }) {
  const botGames = strength.bot_cohorts.reduce((total, cohort) => total + cohort.sample_size, 0);
  return <div className="strength-summary">
    <FigureStrip label="Ratings in figures" figures={[
      { label: 'Puzzle rating', value: puzzleRatingText(strength.puzzle_rating, strength.puzzle_rated_count, strength.puzzle_provisional) },
      { label: 'Games against the bot', value: botGames || 'Not enough games yet' },
    ]} />
    <PuzzleRatingHistory strength={strength} forCoach={forCoach} />
    <BotResults strength={strength} forCoach={forCoach} />
  </div>;
}

export function PuzzleRatingHistory({ strength, forCoach = false }: { strength: StrengthRead; forCoach?: boolean }) {
  const events = strength.puzzle_events;
  const first = events.at(-Math.min(events.length, 5));
  const last = events.at(-1);
  const recentChange = first && last ? Math.round(last.after) - Math.round(first.before) : 0;
  return <section>
      <h3>Puzzle rating</h3>
      {events.length ? <>
        <p>{signed(recentChange)} over {forCoach ? 'the' : 'your'} last {plural(Math.min(events.length, 5), 'rated puzzle', 'rated puzzles')}.</p>
        <Rules title="Each rated puzzle"><LongList items={events.toReversed()} noun="rated puzzles" limit={5}>{shown => <ol className="rating-events" aria-label="Rated puzzles">
          {shown.map(event => <li key={event.sequence}>
            Puzzle {event.sequence}: {event.score >= 1 ? 'solved' : event.score <= 0 ? 'missed' : 'partly solved'}, {Math.round(event.before)} to {Math.round(event.after)} ({signed(Math.round(event.after) - Math.round(event.before))})
          </li>)}
        </ol>}</LongList></Rules>
      </> : <p>{forCoach ? 'No rated puzzles yet.' : 'Solve a rated puzzle to start your rating.'}</p>}
    </section>;
}

export function BotResults({ strength, forCoach = false }: { strength: StrengthRead; forCoach?: boolean }) {
  const titles = strength.bot_cohorts.map(cohortTitle);
  const Heading = forCoach ? 'h4' : 'h3';
  return <section className={forCoach ? undefined : 'ui-panel progress-bot'}>
    {forCoach ? <h3>Games against the bot</h3> : <h2>Games against the bot</h2>}
      {strength.bot_cohorts.length ? <ul className="bot-cohorts">{strength.bot_cohorts.map((cohort, index) => <li key={`${cohort.provider}-${cohort.bot_level}-${cohort.bot_policy_version}-${cohort.time_control ? `${cohort.time_control.initial_seconds}+${cohort.time_control.increment_seconds}` : 'untimed'}`}>
        <Heading>{titles[index]}{titles.indexOf(titles[index]) !== titles.lastIndexOf(titles[index]) ? ` · bot version ${cohort.bot_policy_version}` : ''}</Heading>
        <p>{sampleText(cohort)}.</p>
        <p>{cohort.trend === 'insufficient_data'
          ? 'Not enough games yet.'
          : `${forCoach ? 'The' : 'Your'} last five (${sampleText(cohort.latest)}) went ${TRENDS[cohort.trend]} the five before (${sampleText(cohort.previous)}).`}</p>
      </li>)}</ul> : <p>{forCoach ? 'No finished games against the bot yet.' : 'Not enough games yet.'}</p>}
    </section>;
}
