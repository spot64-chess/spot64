import { describe, expect, it } from 'vitest';
import { hintsByLevel } from './lessonHints';

describe('hintsByLevel', () => {
  it('orders hints by level, not by list position, and leaves the input alone', () => {
    const hints = [
      { level: 3, kind: 'moves', text: 'c', squares: [], visualizations: [] },
      { level: 1, kind: 'nudge', text: 'a', squares: [], visualizations: [] },
      { level: 2, kind: 'idea', text: 'b', squares: [], visualizations: [] },
    ];
    expect(hintsByLevel(hints).map(hint => hint.level)).toEqual([1, 2, 3]);
    expect(hints.map(hint => hint.level)).toEqual([3, 1, 2]);
  });
});
