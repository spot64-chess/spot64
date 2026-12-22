import type { SkillMoveRead } from '../api/types';

/** "Move 22 as White, Bxe5, against arion_6": a player's move named the way they would find it. */
export function moveLabel(move: Pick<SkillMoveRead, 'move_number' | 'colour' | 'san' | 'opponent'>): string {
  const opponent = move.opponent && move.opponent !== 'Unknown' && move.opponent !== '?' ? `, against ${move.opponent}` : '';
  return `Move ${move.move_number} as ${move.colour === 'white' ? 'White' : 'Black'}, ${move.san}${opponent}`;
}

/** The analysis page of the game, opened at the move. */
export function movePath(move: { game_id: string; ply: number }): string {
  return `/games/${encodeURIComponent(move.game_id)}/analysis?ply=${move.ply}`;
}

/** How much a move lowered the player's winning chances, or null when unscored. */
export function lossText(loss: number | null): string | null {
  return loss === null ? null : `winning chances −${Math.round(loss * 100)}%`;
}
