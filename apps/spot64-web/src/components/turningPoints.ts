import type { GameReviewRead } from '../api/types';

/** A move that changes White's chance of winning by this much turns the game. */
export const TURNING_SWING = 0.15;

/**
 * The plies where the review has something to say, in order: mistakes and blunders by either side,
 * key moments, good moments, big swings in the chance of winning, and the final position.
 * A ply is also the id of its node in the review's tree.
 */
export function reviewTurningPoints(review: Pick<GameReviewRead, 'initial_white_probability' | 'moves' | 'key_moments' | 'good_moments'>): number[] {
  const turns = new Set<number>([...review.key_moments.map(moment => moment.ply), ...review.good_moments.map(moment => moment.ply)]);
  let before = review.initial_white_probability;
  for (const move of review.moves) {
    if (move.band === 'mistake' || move.band === 'blunder') turns.add(move.ply);
    const after = move.white_probability;
    if (before !== null && after !== null && Math.abs(after - before) >= TURNING_SWING) turns.add(move.ply);
    before = after;
  }
  if (review.moves.length) turns.add(review.moves.length);
  return [...turns].sort((a, b) => a - b);
}

/**
 * The turning points either side of a position `ply` moves from the start. Off the game's line,
 * the turning point as far from the start is the previous one.
 */
export function turningPointSteps(turns: readonly number[], selected: number, ply: number): { previous: number | null; next: number | null } {
  const previous = turns.filter(turn => turn < ply || (turn === ply && turn !== selected)).at(-1) ?? null;
  return { previous, next: turns.find(turn => turn > ply) ?? null };
}
