import { useEffect, useState, type ReactNode } from 'react';
import { ApiClient, ensurePlayerAuthorization, getActivePlayerId } from '../api/client';
import { DEFAULT_BOT_LEVEL } from '../api/opponent';
import type { BotRead, GameReviewRead, PlaySessionRead } from '../api/types';
import { readHealthPanel } from '../healthPanel';
import { downloadGame } from './analysisFiles';
import { AnalysisKeyboard } from './AnalysisKeyboard';
import { errorNotice } from './ErrorNotice';
import { GameDeletionDialog } from './GameDeletionDialog';
import { gamePlayers } from './gameLabel';
import { PositionHealthPanel } from './PositionHealthPanel';
import { Button, Dialog, LoadingLine, Menu } from './Primitives';

type Review = Pick<GameReviewRead, 'owner_color'>;
type Sparring = GameReviewRead['initial_sparring'];
interface Props {
  gameId: string;
  review: Review | null;
  position: { ply: number; fen: string; previousFen: string | null; pgn: string } | null;
  sparring: Sparring;
  canPractise: boolean;
  startPlay: (fen: string) => Promise<PlaySessionRead>;
  onPlay?: (session: PlaySessionRead, fen: string) => void;
  onDeleted: (ids: string[]) => void;
  backfill?: () => void;
  explain?: () => void;
  lines?: () => void;
  keyboard: { enabled: boolean; change: (on: boolean) => void };
  retrying: boolean;
}

export function ReviewTools({ gameId, review, position, sparring, canPractise, startPlay, onPlay, onDeleted, explain, lines, backfill, keyboard, retrying }: Props) {
  const [dialog, setDialog] = useState<'practise' | 'health' | 'keyboard' | null>(null);
  const [deleteTitle, setDeleteTitle] = useState<string | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [bots, setBots] = useState<BotRead[] | null>(null);
  const [botLevel, setBotLevel] = useState(DEFAULT_BOT_LEVEL);
  useEffect(() => {
    if (dialog !== 'practise' || !canPractise || bots !== null) return;
    let current = true;
    void ApiClient.getBots().then(result => { if (current) setBots(result); })
      .catch(caught => { if (current) setError(errorNotice(caught, 'load bots')); });
    return () => { current = false; };
  }, [dialog, canPractise, bots]);
  const close = () => { setError(null); setDialog(null); };
  const run = async (action: string, task: () => Promise<void>) => {
    setBusy(true); setError(null); setCopied(false);
    try { await task(); }
    catch (caught) { setError(errorNotice(caught, action)); }
    finally { setBusy(false); }
  };
  const practise = (resume = false) => {
    if (!position || !onPlay) return;
    void run('start conversion practice', async () => {
      const playerId = await ensurePlayerAuthorization(getActivePlayerId());
      const session = resume && sparring ? await ApiClient.getPlaySession(sparring.play_session_id)
        : await ApiClient.createPlaySession({ player_id: playerId,
          opponent_config: { provider: 'stockfish', bot_level: botLevel }, sparring_source: { game_id: gameId, ply: position.ply } });
      if (!session.sparring) throw new Error('Conversion practice metadata is unavailable.');
      onPlay(session, session.sparring.source_fen);
    });
  };
  return <>
    <Menu label="Review tools" actions={[
      ...(position ? [
        { label: 'Play from here', disabled: busy || !onPlay || retrying, onSelect: () => void run('start the game', async () => onPlay?.(await startPlay(position.fen), position.fen)) },
        ...(canPractise || sparring ? [{ label: 'Practise this win', disabled: retrying, onSelect: () => { setError(null); setDialog('practise'); } }] : []),
        ...(readHealthPanel() ? [{ label: 'Position health', disabled: retrying, onSelect: () => setDialog('health') }] : []),
        { label: 'Copy position (FEN)', disabled: busy || retrying, onSelect: () => void run('copy this position', async () => { await navigator.clipboard.writeText(position.fen); setCopied(true); }) },
        { label: 'Download game (PGN)', onSelect: () => downloadGame(position.pgn) },
      ] : []),
      ...(explain ? [{ label: 'Explain my move', disabled: retrying, onSelect: explain }] : []),
      ...(lines ? [{ label: 'Lesson lines', disabled: retrying, onSelect: lines }] : []),
      ...(backfill ? [{ label: 'Check missing moves', disabled: busy || retrying, onSelect: backfill }] : []),
      { label: 'Keyboard', onSelect: () => setDialog('keyboard') },
      { label: 'Delete game', disabled: busy, onSelect: () => void run('load the game before deletion', async () => {
        setDeleteTitle(gamePlayers(await ApiClient.getGame(gameId), getActivePlayerId()).players);
      }) },
    ]} />
    {copied && <p role="status" className="visually-hidden">Position copied.</p>}
    {busy && dialog === null && <LoadingLine>Opening game tool…</LoadingLine>}
    {error && dialog !== 'practise' && <div className="analysis-tool-error" role="alert">{error}</div>}
    {dialog === 'health' && position && <Dialog open title="Position health" onClose={close}>
      <PositionHealthPanel learner={review?.owner_color ?? undefined} fen={position.fen} previousFen={position.previousFen} />
    </Dialog>}
    {dialog === 'keyboard' && <AnalysisKeyboard onClose={close} enabled={keyboard.enabled} onChange={keyboard.change} />}
    {dialog === 'practise' && <Dialog open title="Practise this win" onClose={close} closeDisabled={busy}>
      {sparring?.result && <p>{sparring.outcome && { win: 'You won', draw: 'You drew', loss: 'You lost' }[sparring.outcome]} · {sparring.result}{sparring.verification_status === 'historical' && ' (not verified)'}</p>}
      {sparring && !sparring.completed_at && sparring.verification_status === 'verified' && <Button disabled={busy || !onPlay}
        onClick={() => practise(true)}>Resume conversion practice</Button>}
      {canPractise && <>
        {bots === null && !error && <LoadingLine>Loading bots…</LoadingLine>}
        {bots && <label>Bot level <select value={botLevel} disabled={busy || !bots.length} onChange={event => setBotLevel(event.target.value)}>
          {bots.map(bot => <option key={bot.level} value={String(bot.level)}>{bot.level}. {bot.name}</option>)}
        </select></label>}
        <Button variant="primary" disabled={busy || !onPlay || !bots?.length} onClick={() => practise()}>Start practice</Button>
      </>}
      {error && <div role="alert">{error}</div>}
    </Dialog>}
    {deleteTitle !== null && <GameDeletionDialog title="Delete game?" description={deleteTitle} onClose={() => setDeleteTitle(null)}
      onDelete={() => ApiClient.deleteGame(gameId)} onDeleted={result => { setDeleteTitle(null); onDeleted(result.deleted_game_ids); }} />}
  </>;
}
