import { describe, expect, it } from 'vitest';
import { PIECE_SET_OPTIONS } from './boardAppearance';
import { measureAllPieces } from './pieceCentring.test-helper';

// Use the silhouette centre, not the ink centroid: the broader bases of
// traditional chess pieces intentionally place more visual mass lower down.
const MAX_OFFSET = 1; // percent of the square, on either axis

describe('Board piece artwork', () => {
  it('centres the visible silhouette of every piece in every selectable set', () => {
    const measurements = measureAllPieces();
    expect([...new Set(measurements.map(({ set }) => set))].sort()).toEqual(
      PIECE_SET_OPTIONS.map(({ value }) => value).sort(),
    );
    expect(measurements.filter(({ bboxX, bboxY }) =>
      Math.abs(bboxX) > MAX_OFFSET || Math.abs(bboxY) > MAX_OFFSET,
    )).toEqual([]);
  });
});
