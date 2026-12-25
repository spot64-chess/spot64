import { describe, expect, it } from 'vitest';
import { betterMoveTask, codeLabel, codeWords, sentenceCase, skillLabel } from './labels';

describe('labels', () => {
  it('reads a code as mid-sentence words', () => {
    expect(codeWords('insufficient_material')).toBe('insufficient material');
    expect(codeWords('lesson-pack_attempt')).toBe('lesson pack attempt');
  });

  it('starts a label with a capital and leaves the rest as written', () => {
    expect(codeLabel('owned_saved_games')).toBe('Owned saved games');
    expect(sentenceCase('')).toBe('');
  });

  it('keeps a proper name as written at the start of a label', () => {
    expect(sentenceCase('mpchess pieces')).toBe('mpchess pieces');
    expect(codeLabel('mpchess')).toBe('mpchess');
    expect(sentenceCase('mpchessboard')).toBe('Mpchessboard');
  });

  it.each([
    ['Find a sound move.', 'Find a better move than 2. Bc4'],
    ['Find a sound move that does not allow mate.', 'Find a better move than 2. Bc4: one that does not allow checkmate'],
    ['Find a move that keeps the best endgame result.', 'Find a better move than 2. Bc4: one that keeps the best endgame result'],
  ])('keeps the condition of the lesson “%s” in a retry', (instruction, task) => {
    expect(betterMoveTask('2. Bc4', instruction)).toBe(task);
  });

  it('names a skill from its response and refuses a code the response does not name', () => {
    const names = { 'tactics.fork.knight': 'Knight fork' };
    expect(skillLabel('tactics.fork.knight', names)).toBe('Knight fork');
    expect(() => skillLabel('tactics.pin', names)).toThrow('The response names no skill "tactics.pin".');
  });
});
