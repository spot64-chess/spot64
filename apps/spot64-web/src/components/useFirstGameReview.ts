import { useEffect, useRef, type ReactNode } from 'react';
import { ApiClient } from '../api/client';
import type { PlaySessionRead } from '../api/types';
import { errorNotice } from './ErrorNotice';

/** Only a game that ended while this player was on Play can open a review. */
export function useFirstGameReview(session: PlaySessionRead | null, onNavigate: ((path: string) => void) | undefined,
  reportError: (error: ReactNode) => void) {
  const played = useRef<string | null>(null);
  const sessionId = session?.id;
  const gameId = session?.game_id;
  const playerId = session?.player_id;
  const active = session?.status === 'active';
  const sparring = Boolean(session?.sparring);
  useEffect(() => {
    if (active) { played.current = sessionId ?? null; return; }
    if (!onNavigate || !sessionId || played.current !== sessionId || !gameId || !playerId || sparring) return;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 5 * 60_000);
    const { signal } = controller;
    const location = window.location.href;
    void (async () => {
      const games = await ApiClient.getPlayerGames(playerId);
      if (signal.aborted || games.next_cursor || games.items.length !== 1 || games.items[0].id !== gameId) return;
      const { review } = await ApiClient.followGameAnalysis(gameId, null, () => {}, () => {}, signal);
      if (signal.aborted || window.location.href !== location) return;
      const first = review?.moves.find(move => move.is_owner_move && (move.band === 'mistake' || move.band === 'blunder'))?.ply
        ?? review?.key_moments.reduce<number | null>((ply, moment) => ply === null ? moment.ply : Math.min(ply, moment.ply), null);
      onNavigate(`/games/${encodeURIComponent(gameId)}/analysis${first ? `?ply=${first}` : ''}`);
    })().catch((cause: unknown) => {
      if (!signal.aborted && window.location.href === location) reportError(errorNotice(cause, 'open your first review'));
    }).finally(() => clearTimeout(timeout));
    return () => { controller.abort(); clearTimeout(timeout); };
  }, [active, gameId, onNavigate, playerId, reportError, sessionId, sparring]);
}
