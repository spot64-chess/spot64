import { describe, expect, it } from 'vitest';
import { DEFAULT_BOT_LEVEL, sessionPlayerColor } from './opponent';
import type { PlaySessionRead } from './types';

const session: PlaySessionRead = {
  id: 'session', player_id: 'player', game_id: null, opponent_config: {}, clock_config: null, status: 'active', coach_mode: false,
  player_color: 'white', opponent_move: null, sparring: null, assistance_modes: [], clock: null, pgn: null, result: null,
};

describe('bot session configuration', () => {
  it('defaults all creators to level one', () => {
    expect(DEFAULT_BOT_LEVEL).toBe('1');
  });
  it('uses the colour the server resolved over the stored config', () => {
    expect(sessionPlayerColor({ ...session, player_color: 'black', opponent_config: { player_color: 'white' } })).toBe('black');
  });
  it('has no colour without a session', () => {
    expect(sessionPlayerColor(null)).toBeUndefined();
  });
});
