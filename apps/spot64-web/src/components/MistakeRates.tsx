import type { MistakeMove, MistakeRate, MistakeRates as Rates } from '../api/types';
import { AppLink } from './AppLink';
import { lossText, moveLabel, movePath } from './moveLabel';
import { mistakeName, ProvisionalNote } from './provisional';
import { LongList, MeterTable, Rules } from './Study';

/** The types that open on their own; the others wait behind one line. */
const OPEN_TYPES = 3;

const plural = (count: number, one: string, many = `${one}s`) => `${count} ${count === 1 ? one : many}`;

function dayText(iso: string): string {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
}

function per100(rate: number): string {
  return rate > 0 && rate < 0.05 ? '<0.1' : rate.toFixed(1);
}

function missingData(rate: MistakeRate, report: Rates): string {
  return rate.games < report.minimum_games ? `${rate.games} of ${report.minimum_games} games` : `${rate.moves} of ${report.minimum_moves} moves`;
}

const foundIn = (rate: MistakeRate) => `${rate.occurrences} in ${plural(rate.moves, 'move')}, ${plural(rate.games, 'game')}`;

function Moves({ rate, onNavigate }: { rate: MistakeRate; onNavigate?: (path: string) => void }) {
  const day = (move: MistakeMove) => `${move.dated_by === 'added' ? 'added ' : ''}${dayText(move.counted_on)}`;
  return <section className="skill-moves" aria-label={`Where ${rate.name} showed up`}>
    <h3>Where {rate.name.toLowerCase()} showed up</h3>
    <LongList items={rate.latest_moves} noun="moves" limit={3}>{shown => <ul className="support-list">
      {shown.map(move => <li key={`${move.game_id}-${move.ply}`}>
        <AppLink path={movePath(move)} onNavigate={onNavigate}>{moveLabel(move)}</AppLink>
        <span className="meta"> · {day(move)}{lossText(move.loss) ? ` · ${lossText(move.loss)}` : null}</span>
      </li>)}
    </ul>}</LongList>
    {rate.occurrences > rate.latest_moves.length ? <p className="meta">The newest {rate.latest_moves.length} of {rate.occurrences}.</p> : null}
  </section>;
}

/** Why a game is not counted, in the player's words. */
const LEFT_OUT: Record<string, (count: number) => string> = {
  duplicate: count => `${plural(count, 'second copy', 'second copies')} of a game that is already counted`,
  helped_or_unfinished: count => `${plural(count, 'game')} played in Spot64 with the coach, without a record of help, from a position you set up, or not finished`,
  not_fully_analysed: count => `${plural(count, 'game')} not analysed to the end, or analysed before Spot64 kept every move’s result`,
  unknown_side: count => `${plural(count, 'game')} where Spot64 doesn’t know which side you played`,
  variant: count => `${plural(count, 'variant game')}`,
};

/** How often each mistake happens, with what every figure covers and the moves behind it. */
export function MistakeRates({ report, onNavigate }: { report: Rates; onNavigate?: (path: string) => void }) {
  const leftOut = Object.entries(LEFT_OUT).flatMap(([key, text]) => report.left_out[key] ? [{ key, text: text(report.left_out[key]) }] : []);
  const found = report.rates.filter(rate => rate.latest_moves.length > 0);
  // Null until any type has a figure.
  const highest = report.rates.reduce<number | null>((most, rate) => rate.per_100_moves === null ? most : Math.max(most ?? 0, rate.per_100_moves), null);
  const unreadable = report.rates.filter(rate => rate.unreadable_games > 0);
  return <>
    {report.games === 0 ? <p>No analysed games to count yet. Analyse your games to see how often each mistake happens.</p> : <>
      {highest === null ? <>
        <p>Not enough yet: how often a mistake happens needs {report.minimum_games} games and {report.minimum_moves} of your moves. So far there {report.games === 1 ? 'is' : 'are'} {plural(report.games, 'game')} and {plural(report.moves, 'move')}.</p>
        {found.length > 0 ? <MeterTable caption="Mistakes found so far" columns={['Mistake', 'Found so far']}
          rows={found.map(rate => ({ label: mistakeName(rate.name, rate.provisional), share: null, value: foundIn(rate) }))} /> : null}
      </> : <>
        <p>How often Spot64 finds each mistake, over {plural(report.games, 'game')} and {report.moves} of your moves. Newer games count more.</p>
        <MeterTable caption="Mistakes, most frequent first" columns={['Mistake', 'Per 100 moves (likely range)', 'Found']}
          rows={report.rates.map(rate => ({
            label: mistakeName(rate.name, rate.provisional),
            share: rate.per_100_moves === null ? null : rate.per_100_moves / (highest || 1),
            value: rate.per_100_moves === null || rate.interval_95_per_100 === null ? `Not enough yet: ${missingData(rate, report)}`
              : `${per100(rate.per_100_moves)} (${per100(rate.interval_95_per_100[0])}–${per100(rate.interval_95_per_100[1])})`,
            sample: foundIn(rate),
          }))} />
      </>}
      {report.rates.some(rate => rate.provisional) ? <ProvisionalNote /> : null}
      {found.slice(0, OPEN_TYPES).map(rate => <Moves key={rate.code} rate={rate} onNavigate={onNavigate} />)}
      {found.length > OPEN_TYPES ? <Rules title="Where other mistakes showed up">
        {found.slice(OPEN_TYPES).map(rate => <Moves key={rate.code} rate={rate} onNavigate={onNavigate} />)}
      </Rules> : null}
    </>}
    <Rules>
      <p>A figure says how many times a mistake happens in 100 of your own moves. The range is where the true figure most likely lies (95%); it gets narrower with more moves. Moves in one game depend on each other, so the true range is a little wider.</p>
      <p>A game counts less as it gets older: after {report.decay_days} days, about a third as much as one played today. A figure needs {report.minimum_games} games and {report.minimum_moves} moves.</p>
      <p>Spot64 can miss a mistake, so the real figure can be higher.</p>
      {report.dated_by.added ? <p>{plural(report.dated_by.added, 'game has', 'games have')} no date, so Spot64 uses the day you added {report.dated_by.added === 1 ? 'it' : 'them'}.</p> : null}
      {unreadable.map(rate => <p key={rate.code}>{rate.name}: {plural(rate.unreadable_games, 'game')} can’t show whether it happened. {rate.unreadable_games === 1 ? 'It is' : 'They are'} left out, not counted as zero.</p>)}
      {leftOut.length > 0 ? <><p>Not counted:</p><ul>{leftOut.map(({ key, text }) => <li key={key}>{text}</li>)}</ul></> : null}
    </Rules>
  </>;
}
