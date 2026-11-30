import type { PlayerGameRead } from '../api/types';

export function gamePlayers(game: Pick<PlayerGameRead, 'white' | 'black'>, playerId: string): { players: string; white: string; black: string } {
  const name = (value: string, side: string) => {
    if (value === playerId) return `You (${side})`;
    if (/^[0-9a-f]{8}-[0-9a-f-]{27}$/i.test(value)) return `${side} player`;
    return value || `${side} player`;
  };
  const white = name(game.white, 'White');
  const black = name(game.black, 'Black');
  return { players: `${white} vs ${black}`, white, black };
}

export function gameParts(game: PlayerGameRead, playerId: string, includeYear = false): { players: string; white: string; black: string; day: string } {
  const stored = game.date.replace(/\./g, '-');
  const date = /^\d{4}-\d{2}-\d{2}$/.test(stored) ? new Date(`${stored}T12:00:00Z`)
    : includeYear ? null : new Date(game.created_at);
  const day = date && !Number.isNaN(date.getTime()) ? date.toLocaleDateString('en-GB', {
    day: 'numeric', month: 'short', year: includeYear ? 'numeric' : undefined, timeZone: 'UTC',
  }) : includeYear ? game.date.match(/^\d{4}/)?.[0] ?? '' : '';
  return { ...gamePlayers(game, playerId), day };
}

export function latestGameLabel(game: PlayerGameRead, playerId: string, includeYear = false): string {
  const { players, day } = gameParts(game, playerId, includeYear);
  return `${players}${day ? ` · ${day}` : ''}`;
}

/** "1–0", "½–½" or "Unfinished", as on a score sheet. */
export function resultText(result: string): string {
  return result === '*' ? 'Unfinished' : result.replaceAll('1/2', '½').replace('-', '–');
}
