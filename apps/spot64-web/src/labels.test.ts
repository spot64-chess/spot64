import { describe, expect, it } from 'vitest';
import { codeLabel, codeWords, sentenceCase, skillLabel } from './labels';

describe('labels', () => {
  it('reads a code as mid-sentence words', () => {
    expect(codeWords('insufficient_material')).toBe('insufficient material');
    expect(codeWords('lesson-pack_attempt')).toBe('lesson pack attempt');
  });

  it('starts a label with a capital and leaves the rest as written', () => {
    expect(codeLabel('owned_saved_games')).toBe('Owned saved games');
    expect(sentenceCase('mpchess bot')).toBe('Mpchess bot');
    expect(sentenceCase('')).toBe('');
  });

  it('names a skill from its response and refuses a code the response does not name', () => {
    const names = { 'tactics.fork.knight': 'Knight fork' };
    expect(skillLabel('tactics.fork.knight', names)).toBe('Knight fork');
    expect(() => skillLabel('tactics.pin', names)).toThrow('The response names no skill "tactics.pin".');
  });
});
