import { useEffect, useState, type RefObject } from 'react';
import { ApiClient } from '../api/client';
import type { BotRead, PlaySessionRead } from '../api/types';
import type { Chess } from 'chess.js';
import { AppLink } from './AppLink';
import { Button } from './Primitives';
import { ResultBoard } from './PlayTable';

const REVIEW_POLL_INTERVAL_MS = 2_000;
const REVIEW_POLL_WINDOW_MS = 5 * 60_000;

function PlayReviewStatus({ gameId }: { gameId: string }) {
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    let deadline: number | undefined;
    const poll = async () => {
      try {
        const result = await ApiClient.getGameAnalysisStatus(gameId, controller.signal);
        if (controller.signal.aborted) return;
        setStatus(result.status);
        if (result.status === 'pending' || result.status === 'running') {
          deadline ??= window.setTimeout(() => {
            controller.abort();
            clearTimeout(timer);
          }, REVIEW_POLL_WINDOW_MS);
          timer = window.setTimeout(() => { void poll(); }, REVIEW_POLL_INTERVAL_MS);
        } else {
          clearTimeout(deadline);
        }
      } catch {
        if (controller.signal.aborted) return;
        setStatus(null);
        clearTimeout(deadline);
      }
    };
    void poll();
    return () => {
      controller.abort();
      clearTimeout(timer);
      clearTimeout(deadline);
    };
  }, [gameId]);

  const message = status === 'completed' ? 'Your review is ready.'
    : status === 'failed' ? 'Review failed. Open it to try again.'
    : status === 'not_analysed' ? 'Open your review to start it.'
    : null;

  return message ? <p role="status">{message}</p> : null;
}

export function PlayResult({ session, resultPanel, resigned, score, playerSide, conversionRefreshFailed,
  refreshConversionResult, conversionRefreshing, conversionRetrying, botLevel, setBotLevel, bots,
  retryConversion, serverResult, chess, onNavigate, canStartNewGame, newGame }: {
  session: PlaySessionRead; resultPanel: RefObject<HTMLDivElement | null>; resigned: boolean; score: string | null;
  playerSide: 'white' | 'black'; conversionRefreshFailed: boolean; refreshConversionResult: (id: string) => void;
  conversionRefreshing: boolean; conversionRetrying: boolean; botLevel: string; setBotLevel: (value: string) => void;
  bots: BotRead[]; retryConversion: () => void; serverResult: string | null; chess: Chess;
  onNavigate?: (path: string) => void; canStartNewGame: boolean; newGame: () => void;
}) {
  return <div ref={resultPanel} role={resigned ? 'status' : undefined} data-testid="game-result" className="play-result">
    {score && !session.sparring ? <ResultBoard score={score} player={playerSide} /> : null}
    <div className="play-result__text">
    {session.sparring ? <section aria-label="Conversion result">
      {conversionRefreshFailed && <Button type="button" onClick={() => void refreshConversionResult(session.id)}>Show result</Button>}
      {!conversionRefreshing && !conversionRefreshFailed && <p>{session.sparring.outcome === 'win' ? 'You win.'
        : session.sparring.outcome === 'draw' ? 'Draw.' : session.sparring.outcome === 'loss' ? 'You lose.' : 'Result unavailable.'}</p>}
      {session.sparring.outcome === 'win' && session.sparring.verification_status === 'historical' &&
        !conversionRefreshing && !conversionRefreshFailed && <p>Win again to count this position in your practice.</p>}
      {(session.sparring.outcome !== 'win' || session.sparring.verification_status === 'historical') && <>
        <label>Bot level
          <select value={botLevel} disabled={conversionRetrying || conversionRefreshing || conversionRefreshFailed}
            onChange={event => setBotLevel(event.target.value)}>
            {bots.map(bot => <option key={bot.level} value={String(bot.level)}>{bot.level}. {bot.name}</option>)}
          </select>
        </label>
        <Button type="button" onClick={() => void retryConversion()}
          disabled={conversionRetrying || conversionRefreshing || conversionRefreshFailed || bots.length === 0}>
          Retry position
        </Button>
      </>}
    </section> : session.clock ? <>
      {serverResult === '1-0' ? 'White wins.' : serverResult === '0-1' ? 'Black wins.'
        : serverResult === '1/2-1/2' ? 'Draw.' : 'Result unavailable.'}
      {session.clock.terminal_reason === 'flag' ? ' Time expired.' : null}
    </> : resigned ? 'You resign. The bot wins.' : chess.isCheckmate()
      ? `Checkmate. ${chess.turn() === 'w' ? 'Black' : 'White'} wins.`
      : chess.isStalemate() ? 'Draw by stalemate.'
      : chess.isDraw() ? 'Draw.' : 'Game ended.'}
    </div>
    {session.game_id && <PlayReviewStatus key={session.game_id} gameId={session.game_id} />}
    <div className="play-result__actions">
    {session.game_id && <AppLink className="play-result__review" path={`/games/${encodeURIComponent(session.game_id)}/analysis`}
      onNavigate={onNavigate}>Review game</AppLink>}
    {canStartNewGame ? <Button type="button" onClick={newGame}>New game</Button> : null}
    </div>
  </div>;
}
