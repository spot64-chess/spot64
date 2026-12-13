import type { PlaySessionRead } from './types';

export const DEFAULT_BOT_LEVEL = '1';

/** The human's colour in a play session; the server resolves it for every session. */
export function sessionPlayerColor(session: PlaySessionRead | null): 'white' | 'black' | undefined {
  return session?.player_color;
}
