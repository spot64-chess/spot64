import type { PatternsReport, RecentMistakeRead } from '../api/types';

/** The part of a patterns report that counts mistakes; a coach's summary has it too. */
export type MistakeReport = Pick<PatternsReport, 'status' | 'minimum_occurrences' | 'recent_game_count' | 'recent_mistakes' | 'provisional'>;

/** Too few games to count, or null. */
export function tooFewGames(report: MistakeReport): string | null {
  return report.status === 'insufficient_data'
    ? `Not enough games yet. Spot64 counts mistakes once ${report.minimum_occurrences} games are analysed.` : null;
}

export function seenIn(mistake: RecentMistakeRead, report: MistakeReport, whose: 'your' | 'the'): string {
  return `in ${mistake.games} of ${whose} last ${report.recent_game_count} games`;
}
