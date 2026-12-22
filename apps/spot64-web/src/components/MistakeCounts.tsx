import { MeterTable } from './Study';
import { mistakeName, ProvisionalNote } from './provisional';
import { tooFewGames, type MistakeReport } from './recentMistakes';

/** Counts in place of a skill score: every number names the games it covers. */
export function MistakeCounts({ report, whose }: { report: MistakeReport; whose: 'your' | "the student's" }) {
  const missing = tooFewGames(report);
  if (missing) return <p>{missing}</p>;
  const games = `${whose} last ${report.recent_game_count} analysed games`;
  if (report.recent_mistakes.length === 0) return <p>Spot64 found none of the mistakes it looks for in {games}.</p>;
  return <>
    <p>Mistakes Spot64 found in {games}:</p>
    <MeterTable caption="Mistakes, most frequent first" columns={['Mistake', 'Seen in']}
      rows={report.recent_mistakes.map(mistake => ({
        label: mistakeName(mistake.name, report.provisional.includes(mistake.concept)), share: mistake.games / report.recent_game_count,
        value: `${mistake.games} of ${report.recent_game_count} games`,
      }))} />
    {report.recent_mistakes.some(mistake => report.provisional.includes(mistake.concept)) ? <ProvisionalNote /> : null}
  </>;
}

/** Skills with lesson, puzzle or older game results that the counts leave out, by name only. */
export function OtherSkills({ skills, report }: { skills: { concept: string; name: string }[]; report: MistakeReport }) {
  const counted = new Set(tooFewGames(report) ? [] : report.recent_mistakes.map(mistake => mistake.concept));
  const others = skills.filter(skill => !counted.has(skill.concept)).map(skill => skill.name).sort((a, b) => a.localeCompare(b));
  return others.length ? <p className="meta">Also practised or seen earlier: {others.join(', ')}.</p> : null;
}

export function CountingRules() {
  return <p>A game counts once, however often the mistake happens in it. The last games are those added most recently. Spot64 keeps at most five lessons from a game and can miss a mistake, so the real number can be higher.</p>;
}
