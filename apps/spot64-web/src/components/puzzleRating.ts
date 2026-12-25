export function puzzleRatingText(rating: number, ratedCount: number, provisional: boolean): string {
  if (!ratedCount) return 'Not enough puzzles yet';
  const rounded = Math.round(rating);
  return provisional ? `${rounded} after ${ratedCount} ${ratedCount === 1 ? 'puzzle' : 'puzzles'}` : String(rounded);
}
