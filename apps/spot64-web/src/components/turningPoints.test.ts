import { describe, expect, it } from 'vitest';
import type { GameReviewRead, ReviewBand } from '../api/types';
import { reviewTurningPoints } from './turningPoints';

const move = (ply: number, band: ReviewBand, white_probability: number | null) =>
  ({ ply, band, white_probability, is_owner_move: ply % 2 === 1 }) as GameReviewRead['moves'][number];

describe('turning points', () => {
  it('are mistakes and blunders by either side, key and good moments, big swings and the final position', () => {
    const review = {
      initial_white_probability: 0.5,
      moves: [
        move(1, 'inaccuracy', 0.52),
        move(2, 'sound', 0.3),
        move(3, 'sound', 0.32),
        move(4, 'blunder', 0.35),
        move(5, 'sound', 0.49),
        move(6, 'sound', null),
        move(7, 'sound', 0.9),
      ],
      key_moments: [{ ply: 3 }],
      good_moments: [{ ply: 6 }],
    } as Pick<GameReviewRead, 'initial_white_probability' | 'moves' | 'key_moments' | 'good_moments'>;
    // 2 swings 22 points; 4 is the opponent's blunder; 5 swings only 14; 7 has no score before it but ends the game.
    expect(reviewTurningPoints(review)).toEqual([2, 3, 4, 6, 7]);
  });
});
