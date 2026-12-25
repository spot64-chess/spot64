import type { ReactNode } from 'react';
import type { BotRead, TimeControl } from '../api/types';
import { Button, LoadingLine, Panel } from './Primitives';
import { OpponentCard } from './PlayTable';

export const TIME_CONTROLS: { label: string; control: TimeControl | null }[] = [
  { label: 'Untimed', control: null },
  { label: '1+0', control: { initial_seconds: 60, increment_seconds: 0 } },
  { label: '3+2', control: { initial_seconds: 180, increment_seconds: 2 } },
  { label: '5+0', control: { initial_seconds: 300, increment_seconds: 0 } },
  { label: '10+5', control: { initial_seconds: 600, increment_seconds: 5 } },
];

export function PlaySetup({ ready, startDisabled, bots, selectedBot, playerId, botLevel, botChoiceReady,
  botChoicePending, botChoiceError, playerColor, timeControlChoice, coachMode, chooseBotLevel,
  retryBotChoice, setPlayerColor, setTimeControlChoice, setCoachMode, startGame }: {
  ready: boolean; startDisabled: boolean; bots: BotRead[]; selectedBot?: BotRead;
  playerId: string; botLevel: string; botChoiceReady: boolean; botChoicePending: boolean; botChoiceError: ReactNode;
  playerColor: 'white' | 'black' | 'random'; timeControlChoice: string; coachMode: boolean;
  chooseBotLevel: (value: string) => void; retryBotChoice: () => void;
  setPlayerColor: (color: 'white' | 'black' | 'random') => void; setTimeControlChoice: (value: string) => void;
  setCoachMode: (value: boolean) => void; startGame: () => void;
}) {
  return ready ?
    <Panel className="player-setup" title="Your bot">
      {selectedBot ? <OpponentCard bot={selectedBot} total={bots.length} /> : null}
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
          {TIME_CONTROLS.map((choice, index) => <option key={choice.label} value={String(index)}>{choice.label}</option>)}
        </select>
      </label>
      </div>
      <label>
        <input 
          type="checkbox" 
          checked={coachMode} 
          onChange={e => setCoachMode(e.target.checked)} 
          data-testid="coach-mode-toggle"
        />
        Coach mode
      </label>
      {(botChoicePending || (!botChoiceReady && botChoiceError === null)) && <LoadingLine>{botChoicePending ? 'Keeping your bot level…' : 'Getting your bot ready…'}</LoadingLine>}
    </Panel> : <LoadingLine>Getting your bot ready…</LoadingLine>;
}
