import type { BotRead, PlaySessionRead } from '../api/types';
import type { Chess } from 'chess.js';
import { useEffect, useRef } from 'react';
import { AppLink } from './AppLink';
import { Button } from './Primitives';
export function PlayResult({ session, resigned, conversionRefreshFailed,
  refreshConversionResult, conversionRefreshing, conversionRetrying, botLevel, setBotLevel, bots,
  retryConversion, serverResult, chess, onNavigate, canStartNewGame, newGame, playAgain, starting }: {
  session: PlaySessionRead; resigned: boolean; conversionRefreshFailed: boolean; refreshConversionResult: (id: string) => void;
  conversionRefreshing: boolean; conversionRetrying: boolean; botLevel: string; setBotLevel: (value: string) => void;
  bots: BotRead[]; retryConversion: () => void; serverResult: string | null; chess: Chess;
  onNavigate?: (path: string) => void; canStartNewGame: boolean; newGame: () => void; playAgain: () => void; starting: boolean;
}) {
  const result = useRef<HTMLDivElement>(null);
  useEffect(() => { result.current?.focus(); }, [session.id]);
  return <div data-testid="game-result" className="play-result">
    <div ref={result} tabIndex={-1} className="play-result__text" role="status">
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
    <div className="play-result__actions">
      {session.game_id && <AppLink className="btn btn--primary" path={`/games/${encodeURIComponent(session.game_id)}/analysis`}
        onNavigate={onNavigate}>Review this game</AppLink>}
      {canStartNewGame ? <Button variant={session.game_id ? 'secondary' : 'primary'} onClick={playAgain} disabled={starting}>Play again</Button> : null}
    </div>
    {canStartNewGame ? <Button className="play-settings-link" onClick={newGame} disabled={starting}>Change game settings</Button> : null}
  </div>;
}
