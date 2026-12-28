import { errorNotice } from './ErrorNotice';
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useAnalysisControls } from './AnalysisKeyboard';
import { AnalysisDesk } from './AnalysisDesk';
import { analysisMoveLabel, analysisPath, analysisReplay, commitAnalysisMoves, createAnalysisTree, type AnalysisTree } from './analysisTree';
import { EnginePane } from './EnginePane';
import { NotationFrame, NotationPane } from './NotationPane';
import { Mistake, useMistake } from './Mistake';
import { evaluationLabel, lineProbability } from './evaluation';
import { useEngine } from './useEngine';
import { useLineKeys } from './useLineKeys';
import { analysisIsActive, ApiClient, ApiRequestError } from '../api/client';
import { analysisStopped } from '../errorWords';
import { readExperimentalCoach } from '../experimentalCoach';
import type { AnalysisProgress, GameAnalysisStatusRead, GameReviewRead, PlaySessionRead, PositionExplanationClaim, ReviewBand, ReviewExactRead, SentenceEvidence, Visualization } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { ReviewMistakes } from './ReviewMistakes';
import { ReviewRetry, useReviewRetry } from './ReviewRetry';
import { ReviewTools } from './ReviewTools';
import { ReviewProbabilityGraph } from './ReviewProbabilityGraph';
import { CoachLesson } from './CoachLesson';
import { requestMoveExplanation, ReviewMoveExplanation, type MoveExplanation } from './ReviewMoveExplanation';
import { reviewTurningPoints } from './turningPoints';
import { exactResultWords, exactReviewDisagreement, numberedMove, reviewGrade, skillLabel } from '../labels';
import { ProvisionalRule } from './provisional';
import './OwnedGameReview.css';
import { Button, LoadingLine } from './Primitives';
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

const UNKNOWN_SIDE = 'This game doesn’t say which side you played, so Spot64 can’t show your accuracy or mistakes. You can still replay it.';

function moveRole(review: GameReviewRead, move: ReviewMove, band?: ReviewBand | null, onlyMove?: boolean | null): string {
  const only = onlyMove ? ' · Only move' : '';
  if (review.owner_color === null) return `${move.mover === 'white' ? 'White' : 'Black'}${only}`;
  const label = band && BAND_MARKS[band] ? ` · ${band}` : '';
  return `${move.is_owner_move ? `Your move${label}` : 'Opponent move'}${only}`;
}

/** The better moves of a spent key moment are no longer an answer to find, so the sheet shows them. */
function withBetterMoves(tree: AnalysisTree, review: GameReviewRead): AnalysisTree {
  return review.key_moments.filter(moment => moment.attempts_remaining === 0).reduce((current, moment) =>
    moment.lesson.interaction.accepted_moves.reduce((next, move) => {
      try { return move.lan ? commitAnalysisMoves(next, moment.ply - 1, [move.lan]).tree : next; } catch { return next; }
    }, current), tree);
}

type Detail = { response?: MoveExplanation; coach: boolean };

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
  const [selectedId, setSelectedPly] = useState<number | null>(null);
  const [gamePosition, setGamePosition] = useState(false);
  const [detail, setDetail] = useState<Detail | null>(null);
  const [explored, setExplored] = useState<{ base: AnalysisTree; tree: AnalysisTree } | null>(null);
  // `auto`: shown without a click, so the arrow keys still step through the game.
  const [preview, setPreview] = useState<{ id: number; from?: number; moves: string[]; claim?: PositionExplanationClaim; marks?: Visualization[]; sentence?: SentenceEvidence; auto?: boolean } | null>(null);
  const [retryLessonId, setRetryLessonId] = useState<string | null>(null);
  // Online answers by ply, or the error a lookup gave; only filled when the player asks.
  // AnalysisScreen keys this component by game, so a new game starts empty.
  const [onlineExact, setOnlineExact] = useState<Record<number, ReviewExactRead | { error: ReactNode }>>({});
  const [lookingUp, setLookingUp] = useState<number | null>(null);
  const [busy, setBusy] = useState<'load' | 'analysis' | 'backfill' | null>('load');
  const [error, setError] = useState<ReactNode>(null);
  const [deleted, setDeleted] = useState(false);
  const retryButton = useRef<HTMLButtonElement | null>(null);
  const retryAction = useRef<HTMLButtonElement | null>(null);
  const boardFrame = useRef<HTMLDivElement>(null);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const detailHeading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (retryLessonId === null && retryButton.current) {
      const previous = retryButton.current;
      retryButton.current = null;
      (retryAction.current ?? (previous.isConnected ? previous : reviewHeading.current))?.focus({ preventScroll: true });
    }
  }, [retryLessonId]);
  const detailOpen = detail !== null;
  useEffect(() => { if (detailOpen) detailHeading.current?.focus({ preventScroll: true }); }, [detailOpen]);

  useEffect(() => {
    const controller = new AbortController();
    void readReviewState(gameId, controller.signal).then(data => {
      if (controller.signal.aborted) return;
      setPreview(null);
      setReview(data.review);
      // App also passes 0 when a plain game link has no ply query. An explicit ply=0
      // remains a bookmark for the starting position, rather than the first mistake.
      const bookmarked = initialPly !== 0 || new URLSearchParams(window.location.search).has('ply');
      setSelectedPly(bookmarked
        ? (Number.isSafeInteger(initialPly) ? Math.max(0, Math.min(initialPly, data.review?.moves.length ?? 0)) : 0) : null);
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
  const moments = useMemo(() => new Map((completed ? review?.key_moments : undefined)?.map(item => [item.ply, item])), [completed, review?.key_moments]);
  const mistakes = useMemo(() => {
    if (!review || (!completed && !active)) return [];
    return review.moves.flatMap(move => {
      const band = completed ? move.band : liveMoves?.get(move.ply)?.band;
      const moment = moments.get(move.ply);
      return (completed ? moment : move.is_owner_move && reviewGrade(band)) ? [{ move, band, provisional: moment?.provisional }] : [];
    });
  }, [review, completed, active, liveMoves, moments]);
  const chosen = selectedId ?? (completed ? mistakes[0]?.move.ply : null) ?? 0;
  const selected = tree?.nodes[chosen] ? chosen : 0;
  const onGame = selected <= lastPly;
  // In a variation, the game's own lists and graph stay at the move the variation leaves from.
  const selectedPly = useMemo(() => tree && !onGame ? analysisPath(tree, selected).filter(id => id <= lastPly).at(-1)! : selected, [tree, onGame, selected, lastPly]);
  const pgn = useMemo(() => base ? analysisReplay(base, 0).pgn : '', [base]);
  const replay = useMemo(() => {
    if (!tree) return null;
    if (preview?.id === selected) {
      try {
        const line = commitAnalysisMoves(tree, preview.from ?? selected, preview.moves);
        const previewLabel = !preview.moves.length
          ? (preview.from === selected ? 'After your move.' : preview.from !== undefined ? 'Before your move.' : 'Start of the example.')
          : `Preview after ${analysisMoveLabel(line.tree, line.selected)}.`;
        return { ...analysisReplay(line.tree, line.selected), previewLabel };
      } catch { /* An illegal line is not shown. */ }
    }
    return { ...analysisReplay(tree, selected), previewLabel: null };
  }, [tree, selected, preview]);
  const clearExample = () => { mistake.stop(); setPreview(null); };
  const select = (id: number, compare = false) => {
    setGamePosition(!compare);
    retryButton.current = null;
    setRetryLessonId(null);
    if (id !== selected) setDetail(null);
    clearExample();
    setSelectedPly(id);
  };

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

  const selectedMove = onGame ? review?.moves[selected - 1] : undefined;
  const selectedMoment = moments.get(selectedPly);
  const goodMoves = useMemo(() => new Map((completed ? review?.good_moments : undefined)?.map(move => [move.ply, move])), [completed, review?.good_moments]);
  const selectedGood = goodMoves.get(selectedPly);
  const retry = useReviewRetry(selectedMoment?.lesson_id === retryLessonId ? selectedMoment : undefined, review?.session_id ?? null,
    (id, count) => setReview(current => current === null ? null : {
      ...current, key_moments: current.key_moments.map(item => item.lesson_id !== id ? item : {
        ...item, attempts_remaining: Math.max(0, item.attempts_remaining - (count - item.attempts_used)), attempts_used: count,
      }),
    }));
  const shownMoment = selectedMove && selectedMoment && !detail && (!retry || retry.finished) ? selectedMoment : undefined;
  const node = tree?.nodes[selected];
  const selectedFen = selectedMove?.fen ?? (selected === 0 ? review?.initial_fen : node?.fen);
  // The engine waits for the player: a review is read first, and its answers are found in the retry.
  const engine = useEngine(selectedFen ?? '', selected, false);
  // The engine scores the position after the move, so the board shows that one while it is on.
  const showsGame = gamePosition || engine.evaluation.state !== 'off';
  const compare = () => { setGamePosition(false); setPreview(null); };
  const mistake = useMistake(shownMoment?.lesson, selectedMove?.move_uci, shownMoment, compare, boardFrame);
  useLineKeys(tree, selected, select, busy !== 'load' && retryLessonId === null && !mistake.active && (preview === null || !!preview.auto), boardFrame);
  const mistakeBoard = preview?.id === selected || (showsGame && !retry && !mistake.active) ? null : mistake.board;
  // A mistake is shown on the position before it, so the bar and the tools speak of that position too.
  const boardPly = mistakeBoard ? selected - 1 : selected;
  const boardMove = mistakeBoard ? review?.moves[boardPly - 1] : selectedMove;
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
  const best = engine.evaluation.state === 'ready' ? engine.evaluation.lines[0] : undefined;
  const probability = best ? lineProbability(best)
    : completed ? (boardPly === 0 ? review?.initial_white_probability : boardMove?.white_probability) ?? null
      : (selected === 0 ? progress?.initial_white_probability : liveMoves?.get(selected)?.white_probability) ?? null;
  const sparringEligible = completed && (selected === 0 ? review?.initial_sparring_eligible : selectedMove?.sparring_eligible);
  const sparring = completed && (selected === 0 ? review?.initial_sparring : selectedMove?.sparring);
  const keyboard = useAnalysisControls(() => { clearExample(); engine.toggle(); }, deleted, retry !== null);

  const finishDeletion = (ids: string[]) => {
    setReview(null);
    setStatus(null);
    setProgress(null);
    setConnectionError(null);
    setDeleted(true);
    onGameDeleted?.(ids);
  };

  const momentMove = (ply: number) => {
    const move = review?.moves[ply - 1];
    return move ? numberedMove(move.source_fen, move.san) : '';
  };
  const movesChecked = review || progress ? `${progress?.moves.length ?? 0} of ${progress?.moves_total ?? lastPly} moves checked` : undefined;
  const progressLine = active && <div className="review-progress" data-testid="analysis-in-progress">
    <progress aria-label="Analysis progress" aria-valuetext={queued ? undefined : movesChecked} max={1} value={queued ? 0 : progress?.share ?? 0} />
        {queued ? showWaiting && !connectionError && <p role="status" className="visually-hidden">Waiting to check your moves…</p>
      : movesChecked && <p>{movesChecked}</p>}
  </div>;

  const analysisAction = status?.status === 'failed'
    ? <><p role="alert" data-testid="analysis-failed">{analysisStopped}</p>
      <Button variant="primary" data-testid="retry-analysis" onClick={startAnalysis} disabled={busy !== null}>Analyse again</Button></>
    : status?.status === 'not_analysed' && (review === null || review.owner_color !== null)
      ? <Button variant="primary" data-testid="start-analysis" onClick={startAnalysis} disabled={busy !== null}>Analyse game</Button> : null;
  const closeRetry = () => { mistake.stop(); setRetryLessonId(null); };
  const closeDetail = () => {
    clearExample();
    setDetail(null);
    reviewHeading.current?.focus({ preventScroll: true });
  };
  const explainMove = (move: NonNullable<typeof selectedMove>) => {
    // An open lesson stays as it is, and so does its arrow.
    mistake.stop();
    if (!preview?.auto) setPreview(null);
    const pending: Detail = { coach: readExperimentalCoach() };
    setDetail(pending);
    void requestMoveExplanation(gameId, move).then(response => {
      setDetail(current => current === pending ? { ...pending, response } : current);
    });
  };
  const choice = selectedMove && selectedMoment && review?.session_id && selectedMoment.attempts_remaining > 0
    ? <Button ref={retryAction} variant="primary" onClick={event => {
      retryButton.current = event.currentTarget;
      setDetail(null);
      clearExample();
      setRetryLessonId(selectedMoment.lesson_id);
    }}>Retry</Button> : null;
  const more = detail && selectedMove && <div className="review-detail">
    <div className="review-retry__head">
      <h4 ref={detailHeading} tabIndex={-1}>Explain my move</h4>
      <Button onClick={closeDetail}>Close</Button>
    </div>
    {detail.coach && <CoachLesson key={selectedMove.ply} gameId={gameId} move={selectedMove} board={boardFrame}
      pinnedSentence={preview?.from === selected - 1 ? preview.sentence : undefined}
      onReady={(marks, shown) => setPreview(current => current ?? { id: selected, from: shown === 'after' ? selected : selected - 1, moves: [], marks, auto: true })}
      onPreview={(moves, marks, sentence) => setPreview(moves && { id: selected, from: selected - 1, moves, marks, sentence })} />}
    {detail.response
      ? <ReviewMoveExplanation response={detail.response} move={selectedMove} board={boardFrame}
        preview={preview?.id === selected && preview.from === selected - 1 ? preview.moves : null}
        pinnedSentence={preview?.from === selected - 1 ? preview.sentence : undefined}
        onPreview={(moves, marks, sentence) => setPreview(moves && { id: selected, from: selected - 1, moves, marks, sentence })} />
      : <LoadingLine>Explaining your move…</LoadingLine>}
  </div>;

  const mistakeAnswer = shownMoment && <Mistake key={shownMoment.lesson_id} lesson={shownMoment.lesson} view={mistake}
    name={shownMoment.lesson.diagnosis ? skillLabel(shownMoment.lesson.diagnosis.primary, review!.skill_names) : undefined} provisional={shownMoment.provisional}
    onCompare={!retry && showsGame ? () => { compare(); if (engine.evaluation.state !== 'off') engine.toggle(); } : undefined} />;

  return <div className="analysis-screen owned-game-review working-screen" data-retrying={retry !== null || undefined}
    data-lesson-arrow={(preview?.auto && preview.id === selected) || undefined} onKeyDown={event => {
    // A dialog over the retry closes itself.
    if (event.key === 'Escape' && !event.defaultPrevented && retry && !(event.target as Element).closest('dialog')) { event.preventDefault(); closeRetry(); }
  }}>
    <header className="analysis-header">
      <div className="analysis-header__title"><h2 ref={reviewHeading} tabIndex={-1}>Game review</h2></div>
      {!deleted && (review || status) && <ReviewTools gameId={gameId} review={review} keyboard={keyboard} retrying={retry !== null}
        position={replay && node ? { ply: selected, fen: mistakeBoard?.fen ?? replay.fen, pgn,
          previousFen: mistake.active ? selectedMove?.source_fen ?? null : boardPly === 0 || node.parent === null ? null
            : boardMove?.source_fen ?? tree!.nodes[node.parent].fen } : null}
        canPractise={!!sparringEligible} sparring={sparring || null} startPlay={startPlayFromPosition} onPlay={onPlayFromHere} onDeleted={finishDeletion}
        backfill={completed && review?.backfill_required && busy === null ? () => void backfill() : undefined}
        explain={completed && selectedMove?.is_owner_move && selectedMove.before_probability !== null ? () => explainMove(selectedMove) : undefined} />}
    </header>
    {deleted && <p role="status">Game deleted.</p>}
    {error && <div className="analysis-tool-error" role="alert">{error}</div>}
    {busy === 'load' && <LoadingLine>Loading game review…</LoadingLine>}
    {!review && <>{analysisAction}{connectionError && <p role="status">{connectionError}</p>}{progressLine}</>}
    {review && tree && replay && node && <AnalysisDesk boardLabel="Selected game position" panesLabel="Review controls"
      desk={keyboard.desk} flipped={keyboard.flipped} onFlip={keyboard.flip} paused={retry !== null}
      replayLabel="Replay controls" replayRole="navigation" tree={tree} selected={selected} onSelect={select} turns={turns}
      probability={retry ? null : probability} score={retry ? null : best ? evaluationLabel(best) : probability === null ? null : `${Math.round(probability * 100)}%`}
      board={bar =>
        <CoachBoard controls={bar} flipped={keyboard.flipped} fen={review.initial_fen}
          pgn={replay.pgn} selectedPly={replay.selectedPly}
          positionLabel={selected === 0 ? 'Start of the game.' : `${analysisMoveLabel(tree, selected)}.`}
          preview={preview?.id === selected} previewLabel={replay.previewLabel ?? undefined}
          orientation={review.owner_color ?? 'white'} disabled testId="review-board" showMoves={false} frameRef={boardFrame}
          visualizations={preview?.id === selected ? preview.marks : undefined} {...retry?.board}
          {...(mistakeBoard ? { ...mistakeBoard, pgn: undefined, selectedPly: undefined,
            statusLabel: !mistakeBoard.preview && selectedMove ? `Before ${numberedMove(selectedMove.source_fen, selectedMove.san)}.` : undefined } : null)} />
      }
      panes={<>
        <div className="review-engine" inert={retry !== null}>
          <EnginePane engine={engine} fen={selectedFen!} selectedClaim={preview?.claim} pinnedSentence={preview?.sentence} board={boardFrame}
            title={review.owner_color === null || !completed ? undefined : <p className="review-accuracy" data-testid="review-accuracy">{review.accuracy !== null
              ? <>Accuracy <strong>{review.accuracy.toFixed(1)}%</strong></> : 'Accuracy needs more checked moves'}</p>}
            onPreview={(moves, claim, marks, sentence) => {
              if (moves !== null) mistake.stop();
              setPreview(moves && { id: selected, moves, claim, marks, sentence });
            }}
            onPlay={line => {
              try {
                const next = commitAnalysisMoves(tree, selected, line);
                setExplored({ base: base!, tree: next.tree });
                select(next.selected);
              } catch { setError('The engine line is not legal in this position. Retry analysis.'); }
            }} />
        </div>
        {review.owner_color === null ? <section className="review-mistakes" aria-label="About this game">
          <p data-testid="review-unknown-owner">{UNKNOWN_SIDE}</p>
        </section> : <ReviewMistakes entries={mistakes} move={selectedMove} moment={selectedMoment} band={selectedBand} good={selectedGood}
          pending={active} onSelect={ply => select(ply, true)}
          answer={mistakeAnswer} action={choice}
          detail={retry ? <ReviewRetry key={retry.moment.lesson_id} retry={retry} move={momentMove(selectedPly)}
            answer={mistakeAnswer} onClose={closeRetry} /> : more} />}
        <section aria-label="Every game move" className="analysis-notation review-moves">
          <header className="review-move-head">
            <h3>Moves</h3>
            {progressLine}{analysisAction}
            {connectionError && <p role="status">{connectionError}</p>}
          </header>
          <NotationFrame fen={retry?.board.fen ?? mistakeBoard?.fen ?? selectedFen!} showDisplayControls={false}
            foot={<div className="review-move-note meta">
              {exact && <p className="review-move-note__exact">{exactResultWords(exact)}</p>}
              {exactDifference && <p>{exactDifference}</p>}
              {canLookUpOnline && <Button disabled={lookingUp !== null || retry !== null} onClick={() => void lookUpOnline(selectedMove.ply)}>
                {lookingUp === selectedMove.ply ? 'Looking up…' : 'Send this move’s positions to look up the result online'}
              </Button>}
              {online && 'error' in online && online.error}
            </div>}>
            <NotationPane tree={tree} selected={selected} onSelect={select} data-testid="review-move-list" aria-label="Game moves"
              extras={ply => {
                const move = review.moves[ply - 1];
                const moment = moments.get(ply);
                const band = completed ? move.band : liveMoves?.get(ply)?.band;
                const only = completed && move.only_move;
                const mark = move.is_owner_move && band ? BAND_MARKS[band] : undefined;
                const good = goodMoves.has(ply);
                return {
                  item: { 'data-mover': move.mover },
                  button: { 'data-testid': `review-move-${ply}`, 'data-band': move.is_owner_move ? band ?? undefined : undefined },
                  mark: <>
                    {/* The room for a mark is there before its verdict, so the moves after it stay in place. */}
                    {(mark || (active && move.is_owner_move)) && <span className="notation-symbol" data-symbol={mark}
                      data-checking={active || undefined} aria-hidden="true">{mark}</span>}
                    {only && <span className="notation-symbol" data-symbol={ONLY_MOVE_MARK} aria-hidden="true">{ONLY_MOVE_MARK}</span>}
                    {' '}<span className="visually-hidden">{moveRole(review, move, band, only)}</span>
                    {good && <span className="review-move__good" role="img" aria-label="Good move">+</span>}
                    {moment && <span className="review-move__star" role="img" aria-label="Retry">★</span>}
                  </>,
                };
              }} />
          </NotationFrame>
        </section>
        {/* The graph has its place while scores arrive, and none without any. */}
        {(active || (completed && review.moves.some(move => move.white_probability !== null)))
          && <ReviewProbabilityGraph review={review} completed={completed} liveMoves={liveMoves} initialLiveProbability={progress?.initial_white_probability}
            selectedPly={selectedPly} onSelectedPlyChange={select} />}
        <details className="review-rules"><summary>How this works</summary>
          <div className="review-rules__body">
            <p>Accuracy only counts your checked moves.</p>
            <p>Your mistakes shows moves with checked explanations when analysis ends.</p>
            <p>The graph shows White’s winning chances and leaves gaps for moves without scores.</p>
            <p>?! marks an inaccuracy, ? a mistake and ?? a blunder.</p>
            <p>{ONLY_MOVE_MARK} marks the only move that holds and ★ marks a move you can retry.</p>
            <p>A retry here counts as helped, because you have seen the better move. Train asks again without it.</p>
            {completed && review.key_moments.some(moment => moment.provisional) && <ProvisionalRule />}
          </div>
        </details>
      </>} />}
  </div>;
}
