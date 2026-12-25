import type { ReactNode } from 'react';
import type { BotRead } from '../api/types';
import { Button, LoadingLine } from './Primitives';

export function PlaySetup({ ready, startDisabled, bots, playerId, botLevel, botChoiceReady,
  botChoicePending, botChoiceError, playerColor, timeControlChoice, timeLabels, coachMode, chooseBotLevel,
  retryBotChoice, setPlayerColor, setTimeControlChoice, setCoachMode, startGame }: {
  ready: boolean; startDisabled: boolean; bots: BotRead[];
  playerId: string; botLevel: string; botChoiceReady: boolean; botChoicePending: boolean; botChoiceError: ReactNode;
  playerColor: 'white' | 'black' | 'random'; timeControlChoice: string; timeLabels: readonly string[]; coachMode: boolean;
  chooseBotLevel: (value: string) => void; retryBotChoice: () => void;
  setPlayerColor: (color: 'white' | 'black' | 'random') => void; setTimeControlChoice: (value: string) => void;
  setCoachMode: (value: boolean) => void; startGame: () => void;
}) {
  return ready ?
    <div className="player-setup">
      <div className="player-setup__launch">
        <label>Bot level
          <select data-testid="bot-level-select" value={botLevel} disabled={!playerId || !botChoiceReady || botChoicePending}
            onChange={event => void chooseBotLevel(event.target.value)}>
            {bots.map(bot => <option key={bot.level} value={String(bot.level)}>{bot.level}. {bot.name}</option>)}
          </select>
        </label>
        <Button variant="primary" onClick={startGame} disabled={startDisabled} data-testid="start-btn">Start game</Button>
      </div>
      {botChoiceError ? <div role="alert"><p>{botChoiceError}</p><Button onClick={retryBotChoice}>Get your bot level</Button></div> : null}
      <div className="player-setup__pair">
      <label>Play as
        <select data-testid="player-color-select" value={playerColor}
          onChange={event => setPlayerColor(event.target.value as 'white' | 'black' | 'random')}>
          <option value="white">White</option><option value="black">Black</option><option value="random">Random</option>
        </select>
      </label>
      <label>Time control
        <select aria-label="Time control" value={timeControlChoice}
          onChange={event => setTimeControlChoice(event.target.value)}>
          {timeLabels.map((label, index) => <option key={label} value={String(index)}>{label}</option>)}
        </select>
      </label>
      </div>
      <details className="play-more">
        <summary>More options</summary>
        <section aria-label="Tools"><CoachQuestions enabled={coachMode} onChange={setCoachMode} /></section>
      </details>
      {(botChoicePending || (!botChoiceReady && botChoiceError === null)) && <LoadingLine>{botChoicePending ? 'Keeping your bot level…' : 'Getting your bot ready…'}</LoadingLine>}
    </div> : <LoadingLine>Getting your bot ready…</LoadingLine>;
}

export function CoachQuestions({ enabled, onChange, inGame = false }: {
  enabled: boolean; onChange: (enabled: boolean) => void; inGame?: boolean;
}) {
  return <div className="play-coach-setting">
    <label><input type="checkbox" checked={enabled} onChange={event => onChange(event.target.checked)}
      data-testid="coach-mode-toggle" aria-describedby={inGame ? 'play-coach-next-game' : undefined} /> Coach questions</label>
    {inGame ? <p id="play-coach-next-game">Applies to your next game.</p> : null}
  </div>;
}
