import { useEffect, useMemo, useRef, useState } from 'react';
import { Chess } from 'chess.js';
import { ApiClient, ensurePlayerAuthorization, getOrCreatePlayerId } from '../api/client';
import { DEFAULT_BOT_LEVEL } from '../api/opponent';
import type { AttemptCreate, AttemptRead, FamousGameRead, PlaySessionRead } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { Button, Panel } from './Primitives';
import './WorkingScreens.css';
import './FamousGames.css';

export interface FamousGameStudyScreenProps {
  onPlayFromHere: (session: PlaySessionRead, fen: string) => void;
}

function sideToMove(title: string, fen: string): string {
  const white = new Chess(fen).turn() === 'w';
  const colour = white ? 'White' : 'Black';
  const players = title.split(',')[0].split(' vs ');
  return players.length === 2 ? `${players[white ? 0 : 1]}, ${colour}, to move` : `${colour} to move`;
}

export function FamousGameStudyScreen({ onPlayFromHere }: FamousGameStudyScreenProps) {
  const [games, setGames] = useState<FamousGameRead[]>([]);
  const [selectedGame, setSelectedGame] = useState<FamousGameRead | null>(null);
  const [decisionIndex, setDecisionIndex] = useState(0);
  const [playerId, setPlayerId] = useState('');
  const [hintsUsed, setHintsUsed] = useState(0);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState('');
  const [authorizationError, setAuthorizationError] = useState('');
  const [answer, setAnswer] = useState<{ move?: string; result: AttemptRead } | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const feedbackBlock = useRef<HTMLDivElement>(null);
  const busy = useRef(false);

  const currentDecision = selectedGame?.payload.decisions[decisionIndex];
  const boardPosition = useMemo(() => {
    if (!selectedGame || !currentDecision) return null;
    const chess = currentDecision.ply === 0 ? new Chess(currentDecision.fen) : new Chess();
    for (const move of selectedGame.payload.moves.slice(0, currentDecision.ply)) chess.move(move);
    if (answer) chess.move(currentDecision.played_move);
    return { fen: chess.fen(), pgn: chess.pgn() };
  }, [selectedGame, currentDecision, answer]);

  useEffect(() => {
    let active = true;
    void ApiClient.getFamousGames()
      .then((loadedGames) => { if (active) setGames(loadedGames); })
      .catch((caughtError: unknown) => {
        if (active) setError(caughtError instanceof Error ? caughtError.message : 'Failed to load famous games');
      })
      .finally(() => { if (active) setLoading(false); });

    void ensurePlayerAuthorization(getOrCreatePlayerId())
      .then((authorizedPlayerId) => { if (active) setPlayerId(authorizedPlayerId); })
      .catch((caughtError: unknown) => {
        if (active) setAuthorizationError(caughtError instanceof Error ? caughtError.message : 'Failed to authorize player');
      });
    return () => { active = false; };
  }, []);

  useEffect(() => { if (!loading) heading.current?.focus(); }, [selectedGame, decisionIndex, loading]);
  useEffect(() => { if (answer) feedbackBlock.current?.scrollIntoView?.({ block: 'nearest' }); }, [answer]);

  const resetQuestion = () => {
    setHintsUsed(0);
    setAnswer(null);
    setError('');
  };

  const selectGame = (game: FamousGameRead) => {
    setSelectedGame(game);
    setDecisionIndex(0);
    resetQuestion();
  };

  const submitAnswer = async (response_payload: AttemptCreate['response_payload']) => {
    if (!selectedGame || !currentDecision || !playerId || busy.current || answer) return;
    busy.current = true;
    setSubmitting(true);
    setError('');
    try {
      const result = await ApiClient.recordFamousGameAttempt(selectedGame.id, {
        player_id: playerId,
        decision_id: currentDecision.id,
        hint_assisted: hintsUsed > 0 || response_payload.revealed === true,
        response_payload,
      });
      setAnswer({ move: response_payload.move, result });
    } catch (caughtError: unknown) {
      setError(caughtError instanceof Error ? caughtError.message : 'Failed to record your answer');
    } finally {
      setSubmitting(false);
      busy.current = false;
    }
  };

  const playFromHere = async () => {
    if (!currentDecision || !boardPosition || !playerId || busy.current) return;
    busy.current = true;
    setSubmitting(true);
    setError('');
    try {
      // Continue from the board as shown, keeping the side the question asked about.
      const session = await ApiClient.createPlaySession({
        player_id: playerId,
        opponent_config: { provider: 'stockfish', bot_level: DEFAULT_BOT_LEVEL },
        initial_fen: boardPosition.fen,
        player_color: new Chess(currentDecision.fen).turn() === 'w' ? 'white' : 'black',
      });
      onPlayFromHere(session, boardPosition.fen);
    } catch (caughtError: unknown) {
      setError(caughtError instanceof Error ? caughtError.message : 'Failed to start a play session');
    } finally {
      setSubmitting(false);
      busy.current = false;
    }
  };

  const accessError = authorizationError && <div role="alert">Answering and playing unavailable: {authorizationError}</div>;
  if (!selectedGame || !currentDecision || !boardPosition) {
    return (
      <section className="famous-games-list working-screen" data-testid="famous-games-catalogue">
        <h1 ref={heading} tabIndex={-1}>Famous games</h1>
        <p>Find the moves that made these games memorable.</p>
        {loading && <p className="ui-loading" role="status">Loading famous games...</p>}
        {error && <div role="alert">{error}</div>}
        {accessError}
        {!loading && !error && <Panel aria-label="Famous games">
          <ul className="working-list">
            {games.map((game) => (
              <li key={game.id} className="famous-games-list__item">
                <Button onClick={() => selectGame(game)} disabled={!game.payload.decisions.length}>{game.payload.title}</Button>
                <p>{game.payload.strategic_context}</p>
                <small>{game.payload.decisions.length} {game.payload.decisions.length === 1 ? 'question' : 'questions'}</small>
              </li>
            ))}
          </ul>
        </Panel>}
      </section>
    );
  }

  const hasNextQuestion = decisionIndex + 1 < selectedGame.payload.decisions.length;
  const alternative = currentDecision.verified_alternatives.find(move => move.san === answer?.move);
  const correct = answer?.result.success;
  return (
    <section className="famous-game-study working-screen" data-testid="famous-game-study">
      <header>
        <h1 ref={heading} tabIndex={-1}>{selectedGame.payload.title}</h1>
        <p>{sideToMove(selectedGame.payload.title, currentDecision.fen)}: {currentDecision.prompt}</p>
      </header>
      <div className="board-workspace">
        <div className="board-workspace__board">
          <CoachBoard key={currentDecision.id} fen={boardPosition.fen} pgn={boardPosition.pgn}
            disabled={!!answer || submitting || !playerId}
            deferMoveToParent
            onMove={answer ? undefined : (uci) => submitAnswer({ move: new Chess(currentDecision.fen).move(uci).san })}
            statusLabel={answer ? 'Game move shown.' : undefined}
            testId="famous-game-board" />
        </div>
        <Panel className="board-workspace__side working-controls" aria-label="Famous game controls">
          {error && <div role="alert">{error}</div>}
          {accessError}
          {submitting && <p role="status">Submitting...</p>}
          {hintsUsed > 0 && <p role="status">{currentDecision.hints[hintsUsed - 1]}</p>}
          {answer ? (
            <div className="working-controls" ref={feedbackBlock}>
              <p role="status">{correct ? 'Correct.' : answer.move ? `${answer.move} was not the game move.` : 'The answer is revealed.'}</p>
              {!correct && alternative && <p>{alternative.explanation}</p>}
              {!correct && <p>Game move: {currentDecision.played_move}</p>}
              <p data-testid="move-comparison">{currentDecision.comparison}</p>
              {!answer.result.scored && <p>This question has already counted towards your skills.</p>}
              {!hasNextQuestion && <h2>Study finished</h2>}
              {hasNextQuestion && <Button variant="primary" disabled={submitting} onClick={() => {
                resetQuestion();
                setDecisionIndex(index => index + 1);
              }}>Next question</Button>}
              <div className="working-actions">
                <Button disabled={submitting || !playerId} onClick={() => void playFromHere()}>Play on from here</Button>
                <Button disabled={submitting} onClick={() => setSelectedGame(null)}>Back to famous games</Button>
              </div>
            </div>
          ) : (
            <div className="working-actions">
              <Button disabled={submitting || hintsUsed >= currentDecision.hints.length} onClick={() => setHintsUsed(used => used + 1)}>{hintsUsed ? 'Next hint' : 'Show hint'}</Button>
              <Button disabled={submitting || !playerId} onClick={() => void submitAnswer({ revealed: true })}>Show the move</Button>
              <Button disabled={submitting || !playerId} onClick={() => void playFromHere()}>Play on from here</Button>
              <Button disabled={submitting} onClick={() => setSelectedGame(null)}>Back to famous games</Button>
            </div>
          )}
          <div className="working-controls__section">
            <h2>About the game</h2>
            <p>{selectedGame.payload.historical_context}</p>
            <p>{selectedGame.payload.strategic_context}</p>
          </div>
        </Panel>
      </div>
    </section>
  );
}
