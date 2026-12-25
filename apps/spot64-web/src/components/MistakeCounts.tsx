import { MeterTable } from './Study';
import { mistakeName, ProvisionalNote } from './provisional';
import { tooFewGames, type MistakeReport } from './recentMistakes';

/** What a coach sees of a student's mistakes: every number names the games it covers. */
export function MistakeCounts({ report }: { report: MistakeReport }) {
  const missing = tooFewGames(report);
  if (missing) return <p>{missing}</p>;
  const games = `the student's last ${report.recent_game_count} analysed games`;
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

/** Skills with lesson, puzzle or older game results that have no figure of their own, by name only. */
export function OtherSkills({ skills, counted }: { skills: { concept: string; name: string }[]; counted: readonly string[] }) {
  const others = skills.filter(skill => !counted.includes(skill.concept)).map(skill => skill.name).sort((a, b) => a.localeCompare(b));
  return others.length ? <p className="meta">Also practised or seen earlier: {others.join(', ')}.</p> : null;
}

export function CountingRules() {
  return <>
    <p>For each mistake, a game counts once, even if the mistake repeats.</p>
    <MistakeCountLimit />
  </>;
}

export function MistakeCountLimit() {
  return <p>Spot64 can miss a mistake, so the real figure can be higher.</p>;
}
