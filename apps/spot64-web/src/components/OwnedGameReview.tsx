import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { AnalysisDesk } from './AnalysisDesk';
import { analysisMoveLabel, analysisPath, analysisReplay, commitAnalysisMoves, createAnalysisTree, type AnalysisTree } from './analysisTree';
import { EnginePane } from './EnginePane';
import { NotationFrame, NotationPane } from './NotationPane';
import { LessonExplanationText } from './LessonExplanationText';
import { useLessonEvidence } from './useLessonEvidence';
import { evaluationLabel, lineProbability } from './evaluation';
import { useEngine } from './useEngine';
import { useLineKeys } from './useLineKeys';
import { PositionHealthPanel } from './PositionHealthPanel';
import { readHealthPanel } from '../healthPanel';
import { analysisIsActive, ApiClient, ApiRequestError, ensurePlayerAuthorization, getActivePlayerId } from '../api/client';
import { analysisStopped } from '../errorWords';
import { DEFAULT_BOT_LEVEL } from '../api/opponent';
import type { AnalysisProgress, BotRead, GameAnalysisStatusRead, GameReviewRead, PlaySessionRead, PositionExplanationClaim, ReviewBand, ReviewExactRead, SentenceEvidence, Visualization } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { CriticalMomentReview } from './CriticalMomentReview';
import { openBoardAnchor } from './useBoardFit';
import { ReviewProbabilityGraph } from './ReviewProbabilityGraph';
import { ReviewMoveExplanation } from './ReviewMoveExplanation';
import { reviewTurningPoints } from './turningPoints';
import { exactResultWords, exactReviewDisagreement, skillLabel } from '../labels';
import { gamePlayers } from './gameLabel';
import { GameDeletionDialog } from './GameDeletionDialog';
import './OwnedGameReview.css';
import { LoadingLine, Panel } from './Primitives';
import { mistakeName, ProvisionalNote } from './provisional';
import './WorkingScreens.css';
import './AnalysisScreen.css';

interface Props {
  gameId: string;
  initialPly?: number;
  onPlayFromHere?: (session: PlaySessionRead, fen: string) => void;
  onGameDeleted?: (gameIds: string[]) => void;
  startPlayFromPosition: (fen: string) => Promise<PlaySessionRead>;
}

/** The usual annotation marks. A sound or unscored move has none. */
const BAND_MARKS: Partial<Record<ReviewBand, string>> = { inaccuracy: '?!', mistake: '?', blunder: '??' };
/** The usual mark of an only-move: the one move that holds. */
const ONLY_MOVE_MARK = '□';

type ReviewMove = GameReviewRead['moves'][number];

/** Positions the public endgame table service can hold: up to seven pieces, no castling rights. */
function onlineTablesHold(fen: string): boolean {
  const [placement, , castling] = fen.split(' ');
  return castling === '-' && [...placement].filter(char => /[a-z]/i.test(char)).length <= 7;
}

function moveRole(review: GameReviewRead, move: ReviewMove, band?: ReviewBand | null, onlyMove?: boolean | null): string {
  const only = onlyMove ? ' · Only move' : '';
  if (review.owner_color === null) return `${move.mover === 'white' ? 'White' : 'Black'} · owner unknown${only}`;
  const label = band ? ` · ${BAND_LABELS[band]}` : '';
  return `${move.is_owner_move ? `Your move${label}` : 'Opponent move'}${only}`;
}

/** Your only-moves, or why there is no count: an analysis without a second engine line has no gaps. */
function onlyMovesText(review: GameReviewRead): string {
  if (review.owner_color === null) return 'Unavailable: your side is unknown';
  // A forced move (one legal move) is never an only-move and needs no engine line.
  const yours = review.moves.filter(move => move.is_owner_move && !(move.only_move === false && move.best_gap == null));
  const unchecked = yours.filter(move => move.only_move == null).length;
  if (yours.length && unchecked === yours.length) return 'Unavailable for this analysis';
  const found = yours.filter(move => move.only_move).length;
  return `${found} found${unchecked ? ` · ${unchecked} ${unchecked === 1 ? 'move' : 'moves'} unchecked` : ''}`;
}

function creditText(move: ReviewMove): string {
  return move.credit ? 'Skill credit · no in-app hint' : `No skill credit: ${move.credit_exclusion ?? 'credit history unavailable'}`;
}

/** The better moves of a spent key moment are no longer an answer to find, so the sheet shows them. */
function withBetterMoves(tree: AnalysisTree, review: GameReviewRead): AnalysisTree {
  return review.key_moments.filter(moment => moment.attempts_remaining === 0).reduce((current, moment) =>
    moment.lesson.interaction.accepted_moves.reduce((next, move) => {
      try { return move.lan ? commitAnalysisMoves(next, moment.ply - 1, [move.lan]).tree : next; } catch { return next; }
    }, current), tree);
}

const BAND_LABELS: Record<ReviewBand, string> = {
  sound: 'Sound', inaccuracy: 'Inaccuracy', mistake: 'Mistake', blunder: 'Blunder', unscored: 'Unscored',
};

async function readReviewState(gameId: string, signal: AbortSignal) {
  // A completed status must not be paired with a replay read before the job committed.
  const analysisStatus = ApiClient.getGameAnalysisStatus(gameId, signal);
  const [review, status] = await Promise.allSettled([
    analysisStatus.catch(() => null).then(() => {
      signal.throwIfAborted();
      return ApiClient.getGameReview(gameId, signal);
    }), analysisStatus,
  ]);
  let error: ReactNode | null = null;
  for (const result of [review, status]) {
    if (result.status === 'fulfilled') continue;
    const cause: unknown = result.reason;
    error = cause instanceof ApiRequestError && cause.status === 404
      ? 'Game analysis was not found.'
      : errorNotice(cause, 'load the game review');
    break;
  }
  return {
    review: review.status === 'fulfilled' ? review.value : null,
    status: status.status === 'fulfilled' ? status.value : null,
    error,
  };
}

export function OwnedGameReview({ gameId, initialPly = 0, onPlayFromHere, onGameDeleted, startPlayFromPosition }: Props) {
  const [review, setReview] = useState<GameReviewRead | null>(null);
  const [status, setStatus] = useState<GameAnalysisStatusRead | null>(null);
  const [progress, setProgress] = useState<AnalysisProgress | null>(null);
  const [connectionError, setConnectionError] = useState<ReactNode>(null);
  const [showWaiting, setShowWaiting] = useState(false);
  const [selectedId, setSelectedPly] = useState(0);
  const [explored, setExplored] = useState<{ base: AnalysisTree; tree: AnalysisTree } | null>(null);
  const [preview, setPreview] = useState<{ id: number; from?: number; moves: string[]; claim?: PositionExplanationClaim; marks?: Visualization[]; sentence?: SentenceEvidence } | null>(null);
  const [retryLessonId, setRetryLessonId] = useState<string | null>(null);
  // Online answers by ply, or the error a lookup gave; only filled when the player asks.
  // AnalysisScreen keys this component by game, so a new game starts empty.
  const [onlineExact, setOnlineExact] = useState<Record<number, ReviewExactRead | { error: ReactNode }>>({});
  const [lookingUp, setLookingUp] = useState<number | null>(null);
  const [openedRetries, setOpenedRetries] = useState<string[]>([]);
  const [busy, setBusy] = useState<'load' | 'analysis' | 'backfill' | 'play' | 'sparring' | 'delete-title' | null>('load');
  const [bots, setBots] = useState<BotRead[]>([]);
  const [botLevel, setBotLevel] = useState(DEFAULT_BOT_LEVEL);
  const [error, setError] = useState<ReactNode>(null);
  const [deleteTitle, setDeleteTitle] = useState<string | null>(null);
  const [deleted, setDeleted] = useState(false);
  const retryPanel = useRef<HTMLDivElement>(null);
  const retryButton = useRef<HTMLButtonElement | null>(null);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const keyMoments = useRef<HTMLElement>(null);
  useEffect(() => {
    setPreview(current => current?.sentence ? null : current);
    if (retryLessonId) openBoardAnchor(retryPanel.current);
    else if (retryButton.current) (retryButton.current.isConnected ? retryButton.current : reviewHeading.current)?.focus();
  }, [retryLessonId]);

  useEffect(() => {
    const controller = new AbortController();
    void readReviewState(gameId, controller.signal).then(data => {
      if (controller.signal.aborted) return;
      setPreview(null);
      setReview(data.review);
      setSelectedPly(Number.isSafeInteger(initialPly)
        ? Math.max(0, Math.min(initialPly, data.review?.moves.length ?? 0)) : 0);
      setStatus(data.status);
      setError(data.error);
      setBusy(null);
    });
    return () => controller.abort();
  }, [gameId, initialPly]);

  const active = analysisIsActive(status?.status);
  const queued = status?.status === 'pending';
  const completed = status?.status === 'completed';
  const jobId = status?.job_id;
  useEffect(() => {
    if (!queued) { setShowWaiting(false); return; }
    const timer = setTimeout(() => setShowWaiting(true), 1000);
    return () => clearTimeout(timer);
  }, [queued]);

  useEffect(() => {
    if (!active) return;
    const controller = new AbortController();
    void ApiClient.followGameAnalysis(gameId, jobId, (next, live) => {
      setStatus(current => current?.status === next.status ? current : { status: next.status, job_id: jobId });
      if (live !== undefined) setProgress(live);
    }, cause => setConnectionError(cause === null ? null : errorNotice(cause, 'check analysis progress')),
    controller.signal).then(result => {
      if (controller.signal.aborted) return;
      if (result.review) { setReview(result.review); setError(null); }
      setStatus(result.status);
      setProgress(null);
      setConnectionError(null);
    }).catch(cause => {
      if (!controller.signal.aborted) setConnectionError(errorNotice(cause, 'check analysis progress'));
    });
    return () => controller.abort();
  }, [active, gameId, jobId]);

  const initialFen = review?.initial_fen;
  const mainLine = useMemo(() => review?.moves.map(move => move.move_uci).join(' '), [review?.moves]);
  // The game tree keeps its identity when only verdicts or lessons change.
  const base = useMemo(() => initialFen === undefined || mainLine === undefined ? null
    : commitAnalysisMoves(createAnalysisTree(initialFen), 0, mainLine ? mainLine.split(' ') : []).tree, [initialFen, mainLine]);
  const tree = useMemo(() => {
    const line = explored?.base === base ? explored?.tree ?? null : base;
    return line && review && completed ? withBetterMoves(line, review) : line;
  }, [base, completed, explored, review]);
  const lastPly = review?.moves.at(-1)?.ply ?? 0;
  const turns = useMemo(() => completed && review ? reviewTurningPoints(review) : undefined, [completed, review]);
  const verdicts = progress?.moves;
  const liveMoves = useMemo(() => verdicts ? new Map(verdicts.map(move => [move.ply, move])) : null, [verdicts]);
  const selected = tree?.nodes[selectedId] ? selectedId : 0;
  const lessonPlayback = useLessonEvidence(`${gameId}:${selected}:${retryLessonId ?? ''}`);
  const lessonExample = lessonPlayback.preview;
  const boardFrame = lessonPlayback.board;
  const onGame = selected <= lastPly;
  // In a variation, the game's own lists and graph stay at the move the variation leaves from.
  const selectedPly = useMemo(() => tree && !onGame ? analysisPath(tree, selected).filter(id => id <= lastPly).at(-1)! : selected, [tree, onGame, selected, lastPly]);
  // When playback stops at a key moment, or the player selects one, its card and retry come into view in the
  // panel's own scroll. On a phone the panel doesn't scroll by itself, and the page stays on the board.
  useEffect(() => {
    const card = keyMoments.current?.querySelector<HTMLElement>(`[data-testid="review-key-moment-${selectedPly}"]`);
    const panel = card?.closest<HTMLElement>('.analysis-desk__panel');
    if (!card || !panel || getComputedStyle(panel).overflowY !== 'auto') return;
    const top = card.getBoundingClientRect().top - panel.getBoundingClientRect().top + panel.scrollTop;
    if (top < panel.scrollTop || top + card.offsetHeight > panel.scrollTop + panel.clientHeight) panel.scrollTo({ top });
  }, [selectedPly]);
  const pgn = useMemo(() => base ? analysisReplay(base, 0).pgn : '', [base]);
  const replay = useMemo(() => {
    if (!tree) return null;
    if (preview?.id === selected) {
      try {
        const line = commitAnalysisMoves(tree, preview.from ?? selected, preview.moves);
        const previewLabel = !preview.moves.length
          ? (preview.from !== undefined ? 'Before your move' : 'Start of the example')
          : `Preview after ${analysisMoveLabel(line.tree, line.selected)}`;
        return { ...analysisReplay(line.tree, line.selected), previewLabel };
      } catch { /* An illegal line is not shown. */ }
    }
    return { ...analysisReplay(tree, selected), previewLabel: null };
  }, [tree, selected, preview]);
  const select = (id: number) => { lessonPlayback.clear(); setPreview(null); setSelectedPly(id); };
  useLineKeys(tree, selected, select, busy !== 'load');

  const startAnalysis = async () => {
    setBusy('analysis');
    setError(null);
    try {
      const job = await ApiClient.createAnalysisJob(gameId);
      setStatus({ status: job.status, job_id: job.id });
    } catch (caught) {
      setError(errorNotice(caught, 'start analysis'));
    } finally { setBusy(null); }
  };

  const backfill = async () => {
    setBusy('backfill');
    setError(null);
    try {
      const data = await ApiClient.backfillGameReview(gameId);
      setReview(data);
      // Backfill writes no learning state. Only GET may restore the owned retry session.
      setReview(await ApiClient.getGameReview(gameId));
    } catch (caught) {
      setError(errorNotice(caught, 'complete the game review'));
    } finally { setBusy(null); }
  };

  const selectedMove = review?.moves.find(move => move.ply === selected);
  const online = selectedMove ? onlineExact[selectedMove.ply] : undefined;
  const exact = selectedMove?.exact ?? (online && 'verdict' in online ? online : undefined);
  const selectedBand = completed ? selectedMove?.band : liveMoves?.get(selected)?.band;
  const exactDifference = exact && selectedBand ? exactReviewDisagreement(exact, selectedBand) : null;
  const canLookUpOnline = !!selectedMove && !exact
    && onlineTablesHold(selectedMove.source_fen) && onlineTablesHold(selectedMove.fen);
  const lookUpOnline = async (ply: number) => {
    setLookingUp(ply);
    let answer: ReviewExactRead | { error: ReactNode };
    try {
      answer = await ApiClient.lookUpExactMoveOnline(gameId, ply);
    } catch (caught) {
      answer = { error: errorNotice(caught, 'look up the exact result online') };
    }
    setOnlineExact(current => ({ ...current, [ply]: answer }));
    setLookingUp(null);
  };
  const node = tree?.nodes[selected];
  const selectedFen = selectedMove?.fen ?? (selected === 0 ? review?.initial_fen : node?.fen);
  // The engine waits for the player: a review is read first, and its answers are found in the retry.
  const engine = useEngine(selectedFen ?? '', selected, false);
  const best = engine.evaluation.state === 'ready' ? engine.evaluation.lines[0] : undefined;
  const probability = best ? lineProbability(best)
    : completed ? (selected === 0 ? review?.initial_white_probability : selectedMove?.white_probability) ?? null
      : (selected === 0 ? progress?.initial_white_probability : liveMoves?.get(selected)?.white_probability) ?? null;
  const sparringEligible = completed && (selected === 0 ? review?.initial_sparring_eligible : selectedMove?.sparring_eligible);
  const sparring = completed && (selected === 0 ? review?.initial_sparring : selectedMove?.sparring);
  useEffect(() => {
    if (!sparringEligible) return;
    let cancelled = false;
    void ApiClient.getBots().then(result => { if (!cancelled) setBots(result); })
      .catch(caught => { if (!cancelled) setError(errorNotice(caught, 'load bots')); });
    return () => { cancelled = true; };
  }, [sparringEligible, review]);

  const convertTheWin = async (resume = false) => {
    if (!onPlayFromHere || busy !== null) return;
    setBusy('sparring');
    setError(null);
    try {
      const playerId = await ensurePlayerAuthorization(getActivePlayerId());
      const session = resume && sparring
        ? await ApiClient.getPlaySession(sparring.play_session_id)
        : await ApiClient.createPlaySession({
          player_id: playerId,
          opponent_config: { provider: 'stockfish', bot_level: botLevel },
          sparring_source: { game_id: gameId, ply: selected },
        });
      if (!session.sparring) throw new Error('Conversion practice metadata is unavailable.');
      onPlayFromHere(session, session.sparring.source_fen);
    } catch (caught) {
      setError(errorNotice(caught, 'start conversion practice'));
    } finally { setBusy(null); }
  };
  const playFromHere = async () => {
    if (!onPlayFromHere || !replay) return;
    setBusy('play');
    setError(null);
    try { onPlayFromHere(await startPlayFromPosition(replay.fen), replay.fen); }
    catch (caught) { setError(errorNotice(caught, 'start the game')); }
    finally { setBusy(null); }
  };

  const requestDeletion = async () => {
    if (busy !== null) return;
    setBusy('delete-title');
    setError(null);
    try {
      const game = await ApiClient.getGame(gameId);
      setDeleteTitle(gamePlayers(game, getActivePlayerId()).players);
    } catch (cause) {
      setError(errorNotice(cause, 'load the game before deletion'));
    } finally { setBusy(null); }
  };

  const finishDeletion = (ids: string[]) => {
    setDeleteTitle(null);
    setReview(null);
    setStatus(null);
    setProgress(null);
    setConnectionError(null);
    setDeleted(true);
    onGameDeleted?.(ids);
  };

  const momentMove = (ply: number) => {
    const move = review?.moves.find(item => item.ply === ply);
    return move && `${move.source_fen.split(' ')[5]}${move.mover === 'white' ? '.' : '...'} ${move.san}`;
  };
  const movesChecked = review || progress ? `${progress?.moves.length ?? 0} of ${progress?.moves_total ?? lastPly} moves checked` : undefined;
  const progressLine = active && <div className="review-progress" data-testid="analysis-in-progress">
    <progress aria-label="Analysis progress" aria-valuetext={queued ? undefined : movesChecked} max={1} value={queued ? 0 : progress?.share ?? 0} />
    {queued ? showWaiting && !connectionError && <p role="status">Waiting for another analysis to finish</p>
      : movesChecked && <p>{movesChecked}</p>}
  </div>;

  return <div className="analysis-screen owned-game-review working-screen">
    <header className="analysis-header">
      <div className="analysis-header__title">
        <h2 ref={reviewHeading} tabIndex={-1}>Game review</h2>
        {review?.owner_color && <p className="meta">You played {review.owner_color === 'white' ? 'White' : 'Black'}.<span className="visually-hidden"> Bands and accuracy include only your moves.</span></p>}
      </div>
      {!deleted && (review || status) && <button type="button" disabled={busy !== null} onClick={() => void requestDeletion()}>
        Delete game…
      </button>}
      {busy === 'delete-title' && <LoadingLine>Loading game…</LoadingLine>}
    </header>
    {deleted ? <p role="status">Game deleted.</p> : null}
    {deleteTitle ? <GameDeletionDialog title="Delete game?" description={deleteTitle} onClose={() => setDeleteTitle(null)}
      onDelete={() => ApiClient.deleteGame(gameId)} onDeleted={result => finishDeletion(result.deleted_game_ids)} /> : null}
    {error && <p role="alert">{error}</p>}
    {connectionError && <p role="status">{connectionError}</p>}
    {busy === 'load' && <LoadingLine>Loading…</LoadingLine>}
    {status?.status === 'not_analysed' && <>
      <p data-testid="analysis-not-analysed">This game has not been analysed yet.</p>
      {(review === null || review.owner_color !== null) && <button className="btn btn--primary" type="button" data-testid="start-analysis" onClick={startAnalysis} disabled={busy !== null}>Analyse game</button>}
    </>}
    {!review && progressLine}
    {status?.status === 'failed' && <>
      <p role="alert" data-testid="analysis-failed">{analysisStopped}</p>
      <button className="btn btn--primary" type="button" data-testid="retry-analysis" onClick={startAnalysis} disabled={busy !== null}>Analyse again</button>
    </>}
    {review && <>
      {tree && replay && node && <AnalysisDesk boardLabel="Selected game position" panesLabel="Review controls" title="Game review"
        replayLabel="Replay controls" replayRole="navigation" tree={tree} selected={selected} onSelect={select} turns={turns}
        engineOn={engine.evaluation.state !== 'off'} onEngine={() => { setPreview(null); engine.toggle(); }} probability={probability}
        score={best ? evaluationLabel(best) : probability === null ? null : `${Math.round(probability * 100)}%`}
        board={(bar, flipped) => <div className="owned-review-board">
          <CoachBoard controls={bar} flipped={flipped} fen={lessonExample?.fen ?? review.initial_fen}
            pgn={lessonExample ? undefined : replay.pgn} selectedPly={lessonExample ? undefined : replay.selectedPly}
            preview={lessonExample !== null || preview?.id === selected} lastMove={lessonExample?.lastMove}
            orientation={review.owner_color ?? 'white'} disabled testId="review-board" showMoves={false} frameRef={boardFrame}
            visualizations={lessonExample ? lessonExample.marks : preview?.id === selected ? preview.marks : undefined} />
        </div>}
        panes={<>
          <EnginePane engine={engine} fen={selectedFen!} selectedClaim={preview?.claim} pinnedSentence={preview?.sentence} board={boardFrame}
            onPreview={(moves, claim, marks, sentence) => {
              if (moves !== null) lessonPlayback.clear();
              setPreview(moves && { id: selected, moves, claim, marks, sentence });
            }}
            onPlay={line => {
              try {
                const next = commitAnalysisMoves(tree, selected, line);
                setExplored({ base: base!, tree: next.tree });
                select(next.selected);
              } catch { setError('The engine line is not legal in this position. Retry analysis.'); }
            }} />
          <section aria-label="Every game move" className="analysis-notation review-moves">
            <h3 className="visually-hidden">Move by move</h3>
            {progressLine}
            <NotationFrame fen={selectedFen!} showDisplayControls={false}
                  foot={<div className="review-move-note meta">
                    {exact && <p className="review-move-note__exact">{exactResultWords(exact)}</p>}
                    {exactDifference && <p>{exactDifference}</p>}
                    {canLookUpOnline && <p className="review-move-note__online">
                      <button type="button" disabled={lookingUp !== null} onClick={() => void lookUpOnline(selectedMove.ply)}>
                        {lookingUp === selectedMove.ply ? 'Looking up…' : 'Look up the exact result online'}
                      </button>{' '}
                      Sends the positions before and after this move to a public endgame table service.
                    </p>}
                    {online && 'error' in online && online.error}
                    <p aria-hidden="true">{selectedMove
                      ? `${moveRole(review, selectedMove, selectedBand, completed && selectedMove.only_move)}${completed && selectedMove.is_owner_move ? `. ${creditText(selectedMove)}` : ''}`
                      : onGame ? `?! inaccuracy, ? mistake, ?? blunder${completed ? `, ${ONLY_MOVE_MARK} only move, ★ key moment` : ''}` : 'A variation. Press ↑ to return to the game.'}</p>
                  </div>}>
            <NotationPane tree={tree} selected={selected} onSelect={select} data-testid="review-move-list" aria-label="Game moves"
              extras={ply => {
                const move = review.moves[ply - 1];
                const moment = completed && review.key_moments.find(item => item.ply === ply);
                const band = completed ? move.band : liveMoves?.get(ply)?.band;
                const only = completed && move.only_move;
                const mark = move.is_owner_move && band ? BAND_MARKS[band] : undefined;
                return {
                  item: { 'data-mover': move.mover },
                  button: { 'data-testid': `review-move-${ply}`, 'data-band': move.is_owner_move ? band ?? undefined : undefined },
                  mark: <>
                    {mark && <span className="notation-symbol" data-symbol={mark} aria-hidden="true">{mark}</span>}
                    {only && <span className="notation-symbol" data-symbol={ONLY_MOVE_MARK} aria-hidden="true">{ONLY_MOVE_MARK}</span>}
                    {' '}<span className="visually-hidden">{moveRole(review, move, band, only)}</span>
                    {moment && <span className="review-move__star" role="img" aria-label="Key moment">★</span>}
                  </>,
                  note: completed && move.is_owner_move && <p className="visually-hidden" data-testid={`review-credit-${ply}`}>{creditText(move)}</p>,
                };
              }} />
            </NotationFrame>
          </section>
          <ReviewProbabilityGraph review={review} completed={completed} liveMoves={liveMoves} initialLiveProbability={progress?.initial_white_probability}
            selectedPly={selectedPly} onSelectedPlyChange={select} />
        </>}
        panel={<>
          {completed && selectedMove?.is_owner_move && selectedMove.before_probability !== null &&
            <ReviewMoveExplanation key={`${gameId}-${selected}`} gameId={gameId} move={selectedMove} board={boardFrame}
              preview={preview?.id === selected && preview.from === selected - 1 ? preview.moves : null}
              pinnedSentence={preview?.from === selected - 1 ? preview.sentence : undefined}
              onPreview={(moves, marks, sentence) => {
                if (moves !== null) lessonPlayback.clear();
                setPreview(moves && { id: selected, from: selected - 1, moves, marks, sentence });
              }} />}
          {completed && <section className="review-summary" aria-label="Owner move summary">
        <div><h3>Accuracy</h3><p data-testid="review-accuracy">{review.owner_color === null || review.accuracy === null
          ? 'Unavailable' : `${review.accuracy.toFixed(1)}%`}</p></div>
        <div><h3>Coverage</h3><p data-testid="review-coverage">{review.owner_color === null ? 'Unavailable: your side is unknown'
          : `${review.scored_moves} / ${review.total_owner_moves} owner moves${review.total_owner_moves > 0 ? ` (${(100 * review.scored_moves / review.total_owner_moves).toFixed(1)}%)` : ''}`}</p></div>
        <div><h3>Only moves</h3><p data-testid="review-only-moves">{onlyMovesText(review)}</p></div>
        <dl className="review-band-counts" data-testid="review-band-counts">
          {Object.entries(BAND_LABELS).map(([band, label]) => <div key={band} data-band={band}>
            <dt>{label}</dt><dd>{review.owner_color === null ? '—' : review.band_counts[band as ReviewBand]}</dd>
          </div>)}
        </dl>
      </section>}
      {review.owner_color === null && <p className="review-notice" data-testid="review-unknown-owner">
        Your side is unknown for this game. Replay and White-perspective scores remain available; owner bands, accuracy and learning attribution are unavailable. Spot64 does not infer or repair your colour.
      </p>}
      {completed && <>
      {review.backfill_required && <section className="review-notice" aria-label="Missing move review">
        <p>This older analysis is missing per-move scores. Every move can still be replayed.</p>
        <p>Review-only backfill runs one 10,000-node fast pass. It adds review scores and their position/analysis provenance, not lessons, evidence, diagnoses or profile updates.</p>
        <button type="button" data-testid="backfill-review" onClick={backfill} disabled={busy !== null}>
          {busy === 'backfill' ? 'Backfilling review...' : 'Backfill review scores'}
        </button>
      </section>}
      <section className="review-key-moments" aria-label="Trusted key moments" ref={keyMoments}>
        <h3>Key moments</h3>
        {review.key_moments.length === 0 && <p>No trusted key moments are available. A scored mistake does not always have a verified lesson.</p>}
        {review.key_moments.map(moment => <article className="ui-panel" key={moment.lesson_id} data-testid={`review-key-moment-${moment.ply}`}>
          <p className="review-moment__move" aria-hidden="true">{momentMove(moment.ply)}</p>
          <button type="button" aria-current={selectedPly === moment.ply ? 'step' : undefined} onClick={() => select(moment.ply)}>Key moment at ply {moment.ply}</button>
          {moment.lesson.diagnosis && <h4>{mistakeName(skillLabel(moment.lesson.diagnosis.primary, review.skill_names), moment.provisional)}</h4>}
          {moment.provisional ? <ProvisionalNote /> : null}
          <LessonExplanationText lesson={moment.lesson} evidence={moment} board={boardFrame}
            selected={lessonExample?.sentence} returnLabel="Return to game"
            onPreview={(moves, sentence, marks) => {
              if (moves !== null) setPreview(null);
              lessonPlayback.onPreview(moves, sentence, marks);
            }} />
          <p>{moment.attempts_used} lifetime {moment.attempts_used === 1 ? 'attempt' : 'attempts'} used; {moment.attempts_remaining} remaining.</p>
          {moment.attempts_remaining === 0 ? <>
            <p>Attempts exhausted. This moment is available for study, not another retry.</p>
            <p>Accepted moves: {moment.lesson.interaction.accepted_moves.map(move => move.san).join(', ')}</p>
          </> : review.session_id === null ? <p>Retry is unavailable without an owned study session.</p> :
            <button type="button" className="btn btn--secondary" aria-expanded={retryLessonId === moment.lesson_id}
              aria-controls={openedRetries.includes(moment.lesson_id) ? `retry-${moment.lesson_id}` : undefined}
              onClick={event => {
              retryButton.current = event.currentTarget;
              select(moment.ply);
              setRetryLessonId(retryLessonId === moment.lesson_id ? null : moment.lesson_id);
              setOpenedRetries(ids => ids.includes(moment.lesson_id) ? ids : [...ids, moment.lesson_id]);
            }}>{retryLessonId === moment.lesson_id ? 'Close retry' : 'Retry this moment'}</button>}
          {openedRetries.includes(moment.lesson_id) && review.session_id !== null && <div
            id={`retry-${moment.lesson_id}`} ref={retryLessonId === moment.lesson_id ? retryPanel : undefined}
            tabIndex={-1} data-board-anchor role="region" aria-label={`Retry key moment at ply ${moment.ply}`}
            hidden={retryLessonId !== moment.lesson_id} onKeyDown={event => {
              if (event.key === 'Escape' && !event.defaultPrevented) setRetryLessonId(null);
            }}>
            <CriticalMomentReview key={moment.lesson_id}
              lesson={moment.lesson} opportunityId={moment.lesson_id} sessionId={review.session_id}
              evidence={moment} visible={retryLessonId === moment.lesson_id}
              initialAttemptsUsed={moment.attempts_used} initialAttemptsRemaining={moment.attempts_remaining}
              onAttemptRecorded={attemptsUsed => setReview(current => current === null ? null : {
                ...current, key_moments: current.key_moments.map(item => item.lesson_id !== moment.lesson_id ? item : {
                  ...item, attempts_remaining: Math.max(0, item.attempts_remaining - (attemptsUsed - item.attempts_used)), attempts_used: attemptsUsed,
                }),
              })}
              onComplete={() => setRetryLessonId(null)} />
          </div>}
        </article>)}
        <details className="review-rules"><summary>How key moments work</summary><p>Up to three stored, reverified lessons explain one trusted cause each. Retry starts before the selected move and shares Daily Training's lifetime attempt cap and hinted half credit.</p></details>
      </section>
      <div className="review-good">
      <section className="ui-panel" aria-label="Key good moments">
        <h3>Key good moments</h3>
        {review.good_moments.length === 0 && <p>No proved good moments are available.</p>}
        <ul>{review.good_moments.map(moment => <li key={moment.ply}>
          <button type="button" aria-current={selectedPly === moment.ply ? 'step' : undefined}
            onClick={() => select(moment.ply)}>Good moment at ply {moment.ply}: {moment.san}</button>
          <p>{moment.explanation}</p>
        </li>)}</ul>
        <details className="review-rules"><summary>How good moments work</summary><p>Up to three owner moves with verified stored tactical proof, including imported games.
          Display only: these highlights do not award skill credit or change its eligibility and caps.</p></details>
      </section>
      <section className="ui-panel" aria-label="Good move credit">
        <h3>Good move credit</h3>
        {!review.moves.some(move => move.is_owner_move && move.credit) && <p>No credited moves in this review.</p>}
        <ul>{review.moves.filter(move => move.is_owner_move && move.credit).map(move => <li key={move.ply}>
          <button type="button" aria-current={selectedPly === move.ply ? 'step' : undefined}
            onClick={() => select(move.ply)}>Credited move at ply {move.ply}: {move.san}</button>
          <p>No in-app hint · {typeof move.credit?.skill_id === 'string'
            ? skillLabel(move.credit.skill_id, review.skill_names) : 'Tactical skill'}</p>
          <p>{typeof move.credit?.explanation === 'string' ? move.credit.explanation : 'Stored tactical proof is available for this credited move.'}</p>
        </li>)}</ul>
        <details className="review-rules"><summary>How credit works</summary><p>Only supported tactical best moves earn skill credit, at most two per skill per game. Credits favor the strongest proofs; other qualifying moves show “per-game credit cap reached”. “No in-app hint” describes Spot64's records, not independence from external assistance.</p></details>
      </section>
      </div>
      <details className="review-rules"><summary>How to read this graph</summary><p>Always White's perspective, including when you played Black. Gaps and hollow points mean unavailable scores, not equal chances. Rings mark trusted key moments.</p></details>
      <details className="review-rules"><summary>How accuracy works</summary><p>Coarse 10,000-node fast-pass estimates, not Elo ratings. Missing scores are unscored, never zero loss. Accuracy excludes opponent moves and unscored owner moves; read it alongside coverage and all five band counts.</p></details>
      <details className="review-rules"><summary>How only moves are found</summary><p>An only move is the engine's best move when the second-best move loses 30 points or more of the chance of winning. The move list marks it {ONLY_MOVE_MARK} for either side, and Auto stops there. Analysis checks the position before every move with a second engine line. When an analysis has no second line, for example a game analysed before this check, only moves are unavailable for this analysis.</p></details>
      </>}
          {readHealthPanel() && <Panel className="analysis-health">
          <PositionHealthPanel learner={review.owner_color ?? undefined} fen={selectedFen!}
            previousFen={node.parent === null ? null : selectedMove?.source_fen ?? tree.nodes[node.parent].fen} />
        </Panel>}
        </>}
        tools={<>
          <p data-testid="review-selected-position">{replay.previewLabel ?? (selected === 0 ? 'Initial position'
            : selectedMove ? `Ply ${selected}: ${selectedMove.san}${selected === lastPly ? ' (final position)' : ''}`
              : `Variation: ${analysisMoveLabel(tree, selected)}`)}</p>
          <div className="analysis-tools">
            <button className={status?.status === 'not_analysed' || status?.status === 'failed' || retryLessonId !== null ? 'btn btn--secondary' : 'btn btn--primary'} type="button" data-testid="play-from-here" disabled={busy !== null || !onPlayFromHere} onClick={playFromHere}>{busy === 'play' ? 'Starting...' : 'Play from here'}</button>
            <button type="button" onClick={() => navigator.clipboard.writeText(replay.fen)}>Copy FEN</button>
            <button type="button" onClick={() => {
              const url = URL.createObjectURL(new Blob([pgn], { type: 'text/plain' }));
              const link = document.createElement('a');
              link.href = url;
              link.download = 'analysis.pgn';
              link.click();
              URL.revokeObjectURL(url);
            }}>Download PGN</button>
          </div>
          {(sparringEligible || sparring) && <section aria-label="Convert the win" className="working-controls__section">
            <h3>Convert the win</h3>
            <p>Conversion practice keeps your original side and leaves this game unchanged. Custom starts do not earn ordinary strength credit.</p>
            {sparring && <>
              <p>{sparring.verification_status === 'historical' ? 'Historical result (not verified)' : 'Verified conversion practice'}
                {' · '}{sparring.outcome ?? 'In progress'}{sparring.result ? ` · ${sparring.result}` : ''}</p>
              <p>Source: game {sparring.source_game_id}, ply {sparring.source_ply} · analysis {sparring.source_analysis_id}</p>
              <p>Practice session {sparring.play_session_id} · seed {sparring.seed}</p>
              {sparring.completed_at && <p>Completed: <time dateTime={sparring.completed_at}>{sparring.completed_at}</time></p>}
              {sparring.next_review_at && <p>Next review: <time dateTime={sparring.next_review_at}>{sparring.next_review_at}</time></p>}
              {!sparring.completed_at && sparring.verification_status === 'verified' && <button type="button"
                disabled={busy !== null || !onPlayFromHere} onClick={() => void convertTheWin(true)}>Resume conversion practice</button>}
            </>}
            {sparringEligible && <>
              <label>Conversion bot level
                <select value={botLevel} disabled={busy !== null || bots.length === 0}
                  onChange={event => setBotLevel(event.target.value)}>
                  {bots.map(bot => <option key={bot.level} value={String(bot.level)}>{bot.level}. {bot.name}</option>)}
                </select>
              </label>
              <button type="button" className="btn btn--primary" disabled={busy !== null || !onPlayFromHere || bots.length === 0}
                onClick={() => void convertTheWin()}>{busy === 'sparring' ? 'Starting...' : 'Convert the win'}</button>
            </>}
          </section>}
        </>} />}
    </>}
  </div>;
}
