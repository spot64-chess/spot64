import { Icon } from './Icon';
import { errorNotice } from './ErrorNotice';
import type { ReactNode } from 'react';
import {
  getQueuedMoves,
  QUEUED_MOVE_SYNC_FAILED,
  QUEUED_MOVE_SYNC_SUCCEEDED,
  queueMove,
  removeQueuedMove,
  syncQueuedMoves,
  type QueuedMoveSyncFailure,
  type QueuedMove,
  type QueuedMoveSyncSuccess,
} from '../api/offlineQueue';
import { ACTIVE_PLAY_SESSION_STORAGE_KEY } from '../api/playSessionStorage';

import { useBoardChrome } from '../boardChrome';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { ApiClient, ApiRequestError, BotPlayUnavailableError, ensurePlayerAuthorization, getStoredPlayerId, setActivePlayerId } from '../api/client';
import { DEFAULT_BOT_LEVEL, sessionPlayerColor } from '../api/opponent';
import { AppLink } from './AppLink';
import { CriticalMomentReview } from './CriticalMomentReview';
import type { BotRead, CriticalInterruptionRead, PlayAssistanceMode, PlayAssistanceRead, PlaySessionRead, PlayMoveResponse, TimeControl } from '../api/types';
import { CoachBoard } from './CoachBoard';
import { HintPanel, type HintPreview } from './HintPanel';
import { PlayHealth } from './PlayHealth';
import { Chess } from 'chess.js';

import { Button, LoadingLine, Panel } from './Primitives';
import { gameMoves, KeyboardHelp, MoveSheet, MoveSteps, OpponentCard, PlayerStrips, ResultBoard, SetupBoard } from './PlayTable';
import { playMoveSound } from '../boardSounds';

const SINGLE_KEYS_STORAGE_KEY = 'spot64_play_single_keys';
const OFFLINE_MOVES = "You're offline. Your moves are saved and played when you're back.";
const TIME_CONTROLS: { label: string; control: TimeControl | null }[] = [
  { label: 'Untimed', control: null },
  { label: '1+0', control: { initial_seconds: 60, increment_seconds: 0 } },
  { label: '3+2', control: { initial_seconds: 180, increment_seconds: 2 } },
  { label: '5+0', control: { initial_seconds: 300, increment_seconds: 0 } },
  { label: '10+5', control: { initial_seconds: 600, increment_seconds: 5 } },
];

const REVIEW_POLL_INTERVAL_MS = 2_000;
const REVIEW_POLL_WINDOW_MS = 5 * 60_000;

function PlayReviewStatus({ gameId }: { gameId: string }) {
  const [status, setStatus] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    const deadline = window.setTimeout(() => {
      controller.abort();
      clearTimeout(timer);
    }, REVIEW_POLL_WINDOW_MS);
    const poll = async () => {
      try {
        const result = await ApiClient.getGameAnalysisStatus(gameId, controller.signal);
        if (controller.signal.aborted) return;
        setStatus(result.status);
        if (result.status === 'pending' || result.status === 'running') {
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

interface AssistanceSource {
  sessionId: string;
  playerId: string;
  fen: string;
  revision: number;
  clockVersion?: number;
}

type AssistanceState = {
  source: AssistanceSource;
  mode: PlayAssistanceMode;
} & ({ pending: true } | { pending: false; result: PlayAssistanceRead });

export interface PlayScreenProps {
  initialSession?: PlaySessionRead;
  initialFen?: string;
  awaitingPlayer?: boolean;
  playerError?: ReactNode;
  onNavigate?: (path: string) => void;
}

// previousFen: the position before the last move, for the health meters' rise or fall.
function readBoardPosition(chess: Chess): { fen: string; pgn: string; previousFen: string | null } {
  const history = chess.history({ verbose: true });
  return { fen: chess.fen(), pgn: chess.pgn(), previousFen: history.length ? history[history.length - 1].before : null };
}

export function PlayScreen({ initialSession, initialFen, awaitingPlayer = false, playerError, onNavigate }: PlayScreenProps = {}) {
  const [session, setSession] = useState<PlaySessionRead | null>(initialSession || null);
  const sessionRef = useRef<PlaySessionRead | null>(initialSession || null);
  const queuedMoveNeedsRefreshRef = useRef(new Set<string>());
  const movePendingRef = useRef(false);
  const boardFrame = useRef<HTMLDivElement>(null);
  const opponentPendingRef = useRef(false);
  const failedOpponentVersions = useRef(new Set<string>());
  const resumedClockVersions = useRef(new Set<string>());
  const refreshedDeadlines = useRef(new Set<string>());
  const initialClockRefreshed = useRef(false);
  const [opponentPending, setOpponentPending] = useState(false);
  const [opponentRetry, setOpponentRetry] = useState(false);
  const [serverResult, setServerResult] = useState<string | null>(null);
  const [clockSnapshotAt, setClockSnapshotAt] = useState(() => performance.now());
  const [timeControlChoice, setTimeControlChoice] = useState('0');
  const refreshGenerationRef = useRef(0);
  const [playerId, setPlayerId] = useState(() => getStoredPlayerId() ?? '');
  const freshSetup = useRef(false);
  useEffect(() => {
    const stored = getStoredPlayerId();
    if (awaitingPlayer) freshSetup.current = stored === null;
    setPlayerId(awaitingPlayer ? '' : stored ?? '');
  }, [awaitingPlayer]);
  const [coachMode, setCoachMode] = useState(false);
  const [bots, setBots] = useState<BotRead[]>([]);
  const [botsRead, setBotsRead] = useState(false);
  const [botLevel, setBotLevel] = useState(initialSession?.opponent_config.bot_level ?? DEFAULT_BOT_LEVEL);
  const [botChoiceReady, setBotChoiceReady] = useState(() => !getStoredPlayerId());
  const [botChoicePending, setBotChoicePending] = useState(false);
  const [botChoiceError, setBotChoiceError] = useState<ReactNode>(null);
  const [botChoiceRequest, setBotChoiceRequest] = useState(0);
  const botChoicePlayer = useRef<string>(undefined);
  const botChoiceBusy = useRef(false);
  const startPendingRef = useRef(false);
  const [startingGame, setStartingGame] = useState(false);
  useEffect(() => {
    if (awaitingPlayer || !playerId || initialSession || sessionRef.current?.sparring || botChoicePlayer.current === playerId) return;
    if (freshSetup.current) {
      freshSetup.current = false;
      botChoicePlayer.current = playerId;
      setBotLevel(DEFAULT_BOT_LEVEL);
      setBotChoiceReady(true);
      setBotChoiceError(null);
      return;
    }
    let cancelled = false;
    setBotChoiceReady(false); setBotChoiceError(null);
    void ApiClient.getPlayerOnboarding(playerId).then(result => {
      if (cancelled) return;
      botChoicePlayer.current = playerId;
      setBotLevel(String(result.manual_bot_level ?? result.suggested_bot_level ?? DEFAULT_BOT_LEVEL));
      setBotChoiceReady(true);
    }).catch(cause => {
      if (!cancelled) setBotChoiceError(errorNotice(cause, 'load your bot choice'));
    });
    return () => { cancelled = true; };
  }, [awaitingPlayer, playerId, initialSession, botChoiceRequest, session?.sparring]);

  const chooseBotLevel = async (value: string) => {
    if (botChoiceBusy.current) return;
    if (!playerId) return;
    botChoiceBusy.current = true;
    setBotChoicePending(true); setBotChoiceError(null);
    try {
      const result = await ApiClient.setPlayerBotChoice(playerId, Number(value));
      setBotLevel(String(result.manual_bot_level ?? result.preferred_bot_level));
    } catch (cause) {
      setBotChoiceError(errorNotice(cause, 'save your bot choice'));
    } finally { botChoiceBusy.current = false; setBotChoicePending(false); }
  };
  const [playerColor, setPlayerColor] = useState<'white' | 'black' | 'random'>('white');
  const [takingBack, setTakingBack] = useState(false);
  const takebackPendingRef = useRef(false);
  useEffect(() => {
    let cancelled = false;
    void ApiClient.getBots().then(result => { if (!cancelled) setBots(result); })
      .catch(caught => { if (!cancelled) setError(errorNotice(caught, 'load bots')); })
      .finally(() => { if (!cancelled) setBotsRead(true); });
    return () => { cancelled = true; };
  }, []);
  const [syncRetrySessionId, setSyncRetrySessionId] = useState<string | null>(null);
  const [legacyQueuedMoves, setLegacyQueuedMoves] = useState<QueuedMove[]>([]);
  const [legacyDiscard, setLegacyDiscard] = useState<{
    sessionId: string; playerId: string; moves: QueuedMove[];
  } | null>(null);
  const [discardingLegacy, setDiscardingLegacy] = useState(false);
  const legacyDiscardPendingRef = useRef(false);
  const [criticalInterruption, setCriticalInterruption] =
    useState<CriticalInterruptionRead | null>(null);
  const criticalInterruptionRef = useRef<CriticalInterruptionRead | null>(null);
  const timedInterruptionRef = useRef<{
    sessionId: string; playerId: string; clockVersion: number; interruption: CriticalInterruptionRead;
  } | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  // Survives board refreshes, which clear `error`; a new game clears it.
  const [botPlayNotice, setBotPlayNotice] = useState<ReactNode>(null);
  const [conversionRefreshing, setConversionRefreshing] = useState(false);
  const [conversionRefreshFailed, setConversionRefreshFailed] = useState(false);
  const [conversionRetrying, setConversionRetrying] = useState(false);
  const conversionRetryPending = useRef(false);
  const [refreshSessionId, setRefreshSessionId] = useState<string | null>(null);
  const [requestedSessionId, setRequestedSessionId] = useState(() => new URLSearchParams(window.location.search).get('session'));
  const preservedSessionId = useRef(
    requestedSessionId && localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY) !== requestedSessionId
      ? localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY) : null,
  );
  const [restoreRetry, setRestoreRetry] = useState<{ sessionId: string } | null>(null);
  const consumeRequestedSession = useCallback(() => {
    const url = new URL(window.location.href);
    url.searchParams.delete('session');
    window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`);
    setRestoreRetry(null);
    setRequestedSessionId(null);
  }, []);
  const [resuming, setResuming] = useState(
    () => !initialSession && (requestedSessionId !== null || localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY) !== null),
  );
  const currentSessionId = session?.id;
  const currentSessionStatus = session?.status;
  const heading = useRef<HTMLHeadingElement>(null);
  const interruptionPanel = useRef<HTMLDivElement>(null);
  const previousSession = useRef(currentSessionId);
  const previousInterruption = useRef<CriticalInterruptionRead | null>(null);
  useEffect(() => {
    if (criticalInterruption && criticalInterruption !== previousInterruption.current) interruptionPanel.current?.focus();
    else if (currentSessionId !== previousSession.current || (!criticalInterruption && previousInterruption.current)) heading.current?.focus();
    previousSession.current = currentSessionId;
    previousInterruption.current = criticalInterruption;
  }, [currentSessionId, criticalInterruption]);
  const [initialChess] = useState(() => {
    const chess = new Chess(initialSession?.sparring?.source_fen ?? initialFen);
    if (initialSession?.opponent_move && !initialSession.clock) {
      const move = initialSession.opponent_move;
      chess.move({ from: move.slice(0, 2), to: move.slice(2, 4), promotion: move[4] });
    }
    return chess;
  });
  const chessRef = useRef(initialChess);
  const [boardPosition, setBoardPosition] = useState(() => readBoardPosition(chessRef.current));
  const [movePending, setMovePending] = useState(false);
  const positionRevision = useRef(0);
  const assistanceRequest = useRef(0);
  const [assistance, setAssistance] = useState<AssistanceState | null>(null);
  const assistanceRef = useRef<AssistanceState | null>(null);
  const [assistanceError, setAssistanceError] = useState<ReactNode>(null);
  const [candidateMoves, setCandidateMoves] = useState<string[]>([]);
  const [guardEnabled, setGuardEnabled] = useState(false);
  const guardEnabledRef = useRef(guardEnabled);
  guardEnabledRef.current = guardEnabled;
  const guardToggle = useRef<HTMLInputElement>(null);
  const guardCancel = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (assistance && !assistance.pending && assistance.mode === 'guard') guardCancel.current?.focus();
  }, [assistance]);
  useEffect(() => () => { positionRevision.current += 1; }, []);
  const clearAssistance = useCallback(() => {
    assistanceRequest.current += 1;
    assistanceRef.current = null;
    setAssistance(null);
    setAssistanceError(null);
  }, []);
  const moves = useMemo(() => gameMoves(boardPosition), [boardPosition]);
  const [flipped, setFlipped] = useState(false);
  // The question belongs to one active game, so it closes with that game.
  const [resignQuestion, setResignQuestion] = useState<string | null>(null);
  const confirmingResign = resignQuestion !== null && resignQuestion === currentSessionId && currentSessionStatus === 'active';
  const setConfirmingResign = (on: boolean) => setResignQuestion(on && currentSessionId ? currentSessionId : null);
  const resultPanel = useRef<HTMLDivElement>(null);
  const shownStatus = useRef(currentSessionStatus);
  useEffect(() => {
    // The end of the game is below the fold on a phone.
    if (shownStatus.current === 'active' && currentSessionStatus !== 'active') resultPanel.current?.scrollIntoView?.({ block: 'nearest' });
    shownStatus.current = currentSessionStatus;
  }, [currentSessionStatus]);
  const resignButton = useRef<HTMLButtonElement>(null);
  const keepPlayingButton = useRef<HTMLButtonElement>(null);
  const wasConfirmingResign = useRef(false);
  useEffect(() => {
    if (confirmingResign) keepPlayingButton.current?.focus();
    else if (wasConfirmingResign.current) resignButton.current?.focus();
    wasConfirmingResign.current = confirmingResign;
  }, [confirmingResign]);
  const [singleKeys, setSingleKeys] = useState(() => {
    try { return localStorage.getItem(SINGLE_KEYS_STORAGE_KEY) !== 'off'; } catch { return true; }
  });
  // An earlier position on the board. It belongs to one exact game, so a new move returns to the game.
  const [browsed, setBrowsed] = useState<{ ply: number; pgn: string } | null>(null);
  const view = useMemo(() => {
    if (!browsed || browsed.pgn !== boardPosition.pgn || browsed.ply >= moves.length) return null;
    const game = new Chess(moves[0].before);
    for (const move of moves.slice(0, browsed.ply)) game.move(move.san);
    const last = moves[browsed.ply - 1];
    return { ply: browsed.ply, fen: game.fen(), pgn: browsed.ply ? game.pgn() : undefined, label: last
      ? `Earlier position, ${last.before.split(' ')[5]}${last.color === 'w' ? '.' : '...'} ${last.san}.` : 'Earlier position, the start.' };
  }, [browsed, boardPosition.pgn, moves]);
  const currentPly = view?.ply ?? moves.length;
  const showPly = useCallback((ply: number) => {
    const target = Math.max(0, Math.min(ply, moves.length));
    if (target === currentPly + 1) playMoveSound(moves[target - 1]);
    setBrowsed(target === moves.length ? null : { ply: target, pgn: boardPosition.pgn });
  }, [moves, currentPly, boardPosition.pgn]);
  useEffect(() => {
    if (!currentSessionId || criticalInterruption) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target instanceof HTMLElement ? event.target : document.body;
      // The app's drawer, dialogs and other screens keep their own keys.
      if (target !== document.body && !target.closest('.play-screen, main')) return;
      if (target.closest('[role="alertdialog"], dialog')) return;
      const field = target.closest('input:not([type="checkbox"]), textarea, select, [contenteditable="true"]');
      const moveField = field instanceof HTMLInputElement && !!field.closest('form[aria-label="Enter chess move"]') ? field : null;
      if (event.key === 'Escape' && moveField) { moveField.blur(); return; }
      if (field && (!moveField || moveField.value)) return;
      const steps: Record<string, number> = { ArrowLeft: currentPly - 1, ArrowRight: currentPly + 1, Home: 0, End: moves.length };
      if (event.key in steps && !event.shiftKey) {
        if (!moves.length) return;
        event.preventDefault();
        showPly(steps[event.key]);
      } else if (!field && singleKeys && event.key === '/') {
        const input = document.querySelector<HTMLInputElement>('.play-game form[aria-label="Enter chess move"] input');
        if (!input) return;
        event.preventDefault();
        setBrowsed(null);
        input.focus();
      } else if (!field && singleKeys && event.key.toLowerCase() === 'f' && !event.repeat) {
        event.preventDefault();
        setFlipped(value => !value);
      }
    };
    document.addEventListener('keydown', onKey);
    return () => document.removeEventListener('keydown', onKey);
  }, [currentSessionId, criticalInterruption, currentPly, moves, showPly, singleKeys]);
  const legalCandidates = useMemo(() => new Chess(boardPosition.fen).moves({ verbose: true }).map(move => ({
    move: `${move.from}${move.to}${move.promotion ?? ''}`, san: move.san,
  })), [boardPosition.fen]);
  const [online, setOnline] = useState(() => navigator.onLine);
  useEffect(() => {
    const updateOnline = () => setOnline(navigator.onLine);
    window.addEventListener('online', updateOnline);
    window.addEventListener('offline', updateOnline);
    return () => {
      window.removeEventListener('online', updateOnline);
      window.removeEventListener('offline', updateOnline);
    };
  }, []);
  const [resigning, setResigning] = useState(false);
  const [resigned, setResigned] = useState(false);
  const [hintPreview, setHintPreview] = useState<HintPreview | null>(null);
  const currentHint = hintPreview?.sourceFen === boardPosition.fen ? hintPreview : null;
  const updateBoard = useCallback(() => {
    positionRevision.current += 1;
    clearAssistance();
    setCandidateMoves([]);
    setBoardPosition(readBoardPosition(chessRef.current));
  }, [clearAssistance]);
  useEffect(() => {
    clearAssistance();
    setCandidateMoves([]);
    return () => { assistanceRequest.current += 1; };
  }, [online, currentSessionId, currentSessionStatus, session?.player_id, clearAssistance]);
  const handleHintPreview = useCallback((preview: HintPreview | null) => {
    setHintPreview(preview);
    if (preview) clearAssistance();
  }, [clearAssistance]);
  // Assistance belongs to the live position. A move that blunder guard is still checking stays in progress.
  const browsing = view !== null;
  useEffect(() => {
    const current = assistanceRef.current;
    if (browsing && current && !(current.pending && current.mode === 'guard')) clearAssistance();
  }, [browsing, clearAssistance]);

  const refreshConversionResult = useCallback(async (sessionId: string) => {
    setConversionRefreshing(true);
    setConversionRefreshFailed(false);
    try {
      const fresh = await ApiClient.getPlaySession(sessionId);
      if (sessionRef.current?.id !== sessionId) return;
      // Initially linked terminal conversions still start at the source FEN.
      if (initialSession?.sparring && initialSession.id === sessionId && initialSession.status !== 'active') {
        if (!fresh.game_id) throw new Error('Conversion game record is unavailable.');
        const game = await ApiClient.getGame(fresh.game_id);
        if (sessionRef.current?.id !== sessionId) return;
        const restoredChess = new Chess();
        restoredChess.loadPgn(game.pgn);
        chessRef.current = restoredChess;
        updateBoard();
      }
      sessionRef.current = fresh;
      setSession(fresh);
      setError(null);
    } catch (caught) {
      if (sessionRef.current?.id !== sessionId) return;
      setConversionRefreshFailed(true);
      setError(errorNotice(caught, 'show your result'));
    } finally {
      if (sessionRef.current?.id === sessionId) setConversionRefreshing(false);
    }
  }, [initialSession, updateBoard]);
  const isConversion = Boolean(session?.sparring);
  useEffect(() => {
    if (isConversion && currentSessionId && currentSessionStatus !== 'active') {
      void refreshConversionResult(currentSessionId);
    }
  }, [isConversion, currentSessionId, currentSessionStatus, refreshConversionResult]);

  const retryConversion = async () => {
    const previous = sessionRef.current;
    if (!previous?.sparring || previous.status === 'active' || conversionRetryPending.current ||
      conversionRefreshing || conversionRefreshFailed) return;
    conversionRetryPending.current = true;
    setConversionRetrying(true);
    setError(null);
    try {
      const pid = await ensurePlayerAuthorization(previous.player_id);
      const fresh = await ApiClient.createPlaySession({
        player_id: pid,
        opponent_config: { provider: 'stockfish', bot_level: botLevel },
        sparring_source: { game_id: previous.sparring.source_game_id, ply: previous.sparring.source_ply },
      });
      if (!fresh.sparring) throw new Error('Conversion practice metadata is unavailable.');
      const chess = new Chess(fresh.sparring.source_fen);
      if (fresh.opponent_move) chess.move(fresh.opponent_move);
      chessRef.current = chess;
      sessionRef.current = fresh;
      setSession(fresh);
      setActivePlayerId(fresh.player_id);
      setPlayerId(fresh.player_id);
      setResigned(false);
      setHintPreview(null);
      setRefreshSessionId(null);
      setSyncRetrySessionId(null);
      criticalInterruptionRef.current = null;
      timedInterruptionRef.current = null;
      setCriticalInterruption(null);
      updateBoard();
    } catch (caught) {
      setError(errorNotice(caught, 'retry this position'));
    } finally {
      conversionRetryPending.current = false;
      setConversionRetrying(false);
    }
  };


  const startGame = async () => {
    if (awaitingPlayer || !playerId || !botChoiceReady || botChoicePending || startPendingRef.current) return;
    startPendingRef.current = true;
    setStartingGame(true);
    try {
      setError(null);
      setBotPlayNotice(null);
      const pid = await ensurePlayerAuthorization(playerId);
      setPlayerId(pid);
      setActivePlayerId(pid);
      
      const control = TIME_CONTROLS[Number(timeControlChoice)].control;
      const newSession = await ApiClient.createPlaySession({
        player_id: pid,
        opponent_config: { provider: 'stockfish', bot_level: botLevel },
        player_color: playerColor,
        coach_mode: coachMode,
        ...(control ? { clock_config: control } : {}),
      });
      sessionRef.current = newSession;
      criticalInterruptionRef.current = null;
      timedInterruptionRef.current = null;
      setCriticalInterruption(null);
      setSession(newSession);
      chessRef.current.reset();
      if (newSession.clock) {
        if (newSession.pgn == null) throw new Error('Missing timed game snapshot.');
        chessRef.current.loadPgn(newSession.pgn);
        setClockSnapshotAt(performance.now());
        setServerResult(newSession.result ?? null);
      } else if (newSession.opponent_move) {
        const move = newSession.opponent_move;
        chessRef.current.move({ from: move.slice(0, 2), to: move.slice(2, 4), promotion: move[4] });
      }
      updateBoard();
      if (newSession.clock) await refreshQueuedSession(newSession.id);
    } catch (e: unknown) {
      setError(errorNotice(e, 'start the game'));
    } finally {
      startPendingRef.current = false;
      setStartingGame(false);
    }
  };


  const applyMoveResponse = useCallback((response: PlayMoveResponse): boolean => {
    const currentSession = sessionRef.current;
    const interruption =
      currentSession?.coach_mode === true ? response.critical_interruption ?? null : null;
    if (interruption !== null) {
      criticalInterruptionRef.current = interruption;
      setCriticalInterruption(interruption);
    }
    if (response.opponent_move) {
      const from = response.opponent_move.slice(0, 2);
      const to = response.opponent_move.slice(2, 4);
      const promotion =
        response.opponent_move.length > 4 ? response.opponent_move.slice(4) : undefined;
      try {
        chessRef.current.move({ from, to, promotion });
      } catch (error: unknown) {
        if (currentSession) {
          queuedMoveNeedsRefreshRef.current.add(currentSession.id);
          setRefreshSessionId(currentSession.id);
        }
        setError(
          errorNotice(error, 'let the bot move'),
        );
        return false;
      }
    }

    if (currentSession) {
      const updatedSession = { ...currentSession, status: response.status };
      sessionRef.current = updatedSession;
      setSession(updatedSession);
      if (response.status !== 'active' && !updatedSession.game_id && !updatedSession.sparring) {
        void (async () => {
          try {
            const persistedSession = await ApiClient.getPlaySession(updatedSession.id);
            if (sessionRef.current?.id !== updatedSession.id) return;
            const terminalSession = { ...sessionRef.current, game_id: persistedSession.game_id };
            sessionRef.current = terminalSession;
            setSession(terminalSession);
          } catch (caught) {
            if (sessionRef.current?.id !== updatedSession.id) return;
            setError(errorNotice(caught, 'open your review'));
          }
        })();
      }
    }
    updateBoard();
    setError(null);
    return true;
  }, [updateBoard]);
  const resumeAfterCriticalReview = useCallback(() => {
    criticalInterruptionRef.current = null;
    timedInterruptionRef.current = null;
    setCriticalInterruption(null);
    updateBoard();
  }, [updateBoard]);
  const canRefreshQueuedSession = useCallback((sessionId: string, generation: number, ownerId: string) => {
    if (refreshGenerationRef.current !== generation || sessionRef.current?.id !== sessionId) return false;
    if (getStoredPlayerId() !== ownerId || sessionRef.current.player_id !== ownerId) {
      setRefreshSessionId(sessionId);
      setError('Switch back to your profile to open your saved position.');
      return false;
    }
    return true;
  }, []);

  const refreshQueuedSession = useCallback(async (
    sessionId: string, generation = ++refreshGenerationRef.current, afterClockVersion?: number,
  ) => {
    if (sessionRef.current?.id !== sessionId || refreshGenerationRef.current !== generation) return false;
    const ownerId = sessionRef.current.player_id;
    queuedMoveNeedsRefreshRef.current.add(sessionId);
    updateBoard();
    if (!canRefreshQueuedSession(sessionId, generation, ownerId)) return false;
    try {
      const refreshedSession = await (afterClockVersion === undefined
        ? ApiClient.getPlaySession(sessionId) : ApiClient.getPlaySession(sessionId, afterClockVersion));
      const receivedAt = performance.now();
      if (!canRefreshQueuedSession(sessionId, generation, ownerId)) return false;
      if (refreshedSession.id !== sessionId || refreshedSession.player_id !== ownerId) {
        throw new Error('The refreshed game does not match its owner and session.');
      }
      const refreshedChess = new Chess();
      let result: string | null = null;
      if (!refreshedSession.game_id && chessRef.current.history().length > 0) {
        throw new Error('Missing game record.');
      }
      if (refreshedSession.clock) {
        if (refreshedSession.pgn == null) throw new Error('Missing timed game snapshot.');
        refreshedChess.loadPgn(refreshedSession.pgn);
        result = refreshedSession.result ?? null;
      } else if (refreshedSession.game_id) {
        const game = await ApiClient.getGame(refreshedSession.game_id);
        if (!canRefreshQueuedSession(sessionId, generation, ownerId)) return false;
        refreshedChess.loadPgn(game.pgn);
        result = game.result;
      }
      chessRef.current = refreshedChess;
      sessionRef.current = refreshedSession;
      queuedMoveNeedsRefreshRef.current.delete(sessionId);
      setSession(refreshedSession);
      setClockSnapshotAt(receivedAt);
      const refreshedClock = refreshedSession.clock;
      if (refreshedSession.status === 'active' && refreshedClock?.active_color) {
        const remaining = refreshedClock.active_color === 'white'
          ? refreshedClock.white_remaining_ms : refreshedClock.black_remaining_ms;
        if (remaining > 0) refreshedDeadlines.current.delete(`${sessionId}:${refreshedClock.version}`);
      }
      setServerResult(result);
      setHintPreview(null);
      setOpponentRetry(!!refreshedSession.clock?.active_color && refreshedSession.status === 'active' &&
        refreshedSession.clock.active_color !== sessionPlayerColor(refreshedSession) &&
        failedOpponentVersions.current.has(`${sessionId}:${refreshedSession.clock.version}`));
      const timedInterruption = timedInterruptionRef.current;
      if (timedInterruption?.sessionId === sessionId && timedInterruption.playerId === ownerId) {
        const matches = refreshedSession.status === 'active' && refreshedSession.coach_mode &&
          refreshedSession.clock?.version === timedInterruption.clockVersion;
        criticalInterruptionRef.current = matches ? timedInterruption.interruption : null;
        setCriticalInterruption(criticalInterruptionRef.current);
        if (refreshedSession.status !== 'active' || !refreshedSession.coach_mode ||
          (refreshedSession.clock && refreshedSession.clock.version > timedInterruption.clockVersion)) {
          timedInterruptionRef.current = null;
        }
      } else if (refreshedSession.status !== 'active') {
        timedInterruptionRef.current = null;
        criticalInterruptionRef.current = null;
        setCriticalInterruption(null);
      }
      updateBoard();
      setSyncRetrySessionId(null);
      setRefreshSessionId(null);
      setError(null);
      return true;
    } catch (error: unknown) {
      if (!canRefreshQueuedSession(sessionId, generation, ownerId)) return false;
      setRefreshSessionId(sessionId);
      setError(errorNotice(error, 'open your saved position'));
      return false;
    }
  }, [canRefreshQueuedSession, updateBoard]);

  const onClockDeadline = useCallback((version: number) => {
    const current = sessionRef.current;
    if (!current?.clock || current.clock.version !== version || current.status !== 'active') return;
    const key = `${current.id}:${current.clock.version}`;
    if (refreshedDeadlines.current.has(key)) return;
    refreshedDeadlines.current.add(key);
    void refreshQueuedSession(current.id, undefined, current.clock.version);
  }, [refreshQueuedSession]);

  const resumeOpponent = useCallback(async () => {
    const current = sessionRef.current;
    if (!current?.clock || current.status !== 'active' || !navigator.onLine ||
      current.player_id !== getStoredPlayerId() ||
      !current.clock.active_color || current.clock.active_color === sessionPlayerColor(current) ||
      opponentPendingRef.current || movePendingRef.current ||
      queuedMoveNeedsRefreshRef.current.has(current.id)) return;
    resumedClockVersions.current.add(`${current.id}:${current.clock.version}`);
    const clockVersion = current.clock.version;
    const versionKey = `${current.id}:${current.clock.version}`;
    failedOpponentVersions.current.delete(versionKey);
    opponentPendingRef.current = true;
    setOpponentPending(true);
    setOpponentRetry(false);
    setError(null);
    let failure: ReactNode | null = null;
    let conflict = false;
    try {
      await ApiClient.resumePlaySessionOpponentMove(current.id, current.clock.version);
    } catch (cause) {
      conflict = cause instanceof ApiRequestError && cause.status === 409;
      failure = errorNotice(cause, 'let the bot move');
      failedOpponentVersions.current.add(versionKey);
    }
    let refreshed = await refreshQueuedSession(current.id);
    const sameOpponentTurn = () => sessionRef.current?.id === current.id &&
      sessionRef.current.player_id === current.player_id && getStoredPlayerId() === current.player_id &&
      sessionRef.current.status === 'active' && sessionRef.current.clock?.version === clockVersion &&
      sessionRef.current.clock.active_color !== null &&
      sessionRef.current.clock.active_color !== sessionPlayerColor(sessionRef.current);
    if (conflict && refreshed && sameOpponentTurn()) {
      refreshed = await refreshQueuedSession(current.id, undefined, current.clock.version);
      if (refreshed && sameOpponentTurn()) {
        setOpponentRetry(true);
        setRefreshSessionId(current.id);
        setError('Open your saved position to see if the bot has moved.');
      }
    } else if (failure && !conflict && sessionRef.current?.id === current.id &&
      sessionRef.current.player_id === current.player_id && getStoredPlayerId() === current.player_id) {
      setError(failure);
      setOpponentRetry(refreshed && sameOpponentTurn());
    }
    opponentPendingRef.current = false;
    setOpponentPending(false);
  }, [refreshQueuedSession]);

  useEffect(() => {
    if (!initialSession?.clock || initialClockRefreshed.current) return;
    initialClockRefreshed.current = true;
    void refreshQueuedSession(initialSession.id);
    return () => { initialClockRefreshed.current = false; };
  }, [initialSession, refreshQueuedSession]);

  useEffect(() => {
    if (!session?.clock || session.status !== 'active' || resuming || movePending ||
      opponentPending || !online || queuedMoveNeedsRefreshRef.current.has(session.id) ||
      !session.clock.active_color || session.clock.active_color === sessionPlayerColor(session)) return;
    if (!resumedClockVersions.current.has(`${session.id}:${session.clock.version}`)) void resumeOpponent();
  }, [session, resuming, movePending, opponentPending, online, resumeOpponent]);

  const synchronizeQueuedSession = useCallback((sessionId: string) => {
    if (sessionRef.current?.id !== sessionId || legacyDiscardPendingRef.current) return;
    if (sessionRef.current.clock) {
      void refreshQueuedSession(sessionId);
      return;
    }
    const ownerId = sessionRef.current.player_id;
    const generation = ++refreshGenerationRef.current;
    queuedMoveNeedsRefreshRef.current.add(sessionId);
    updateBoard();
    setRefreshSessionId(null);
    if (!canRefreshQueuedSession(sessionId, generation, ownerId)) return;
    void (async () => {
      try {
        await syncQueuedMoves();
        if (!canRefreshQueuedSession(sessionId, generation, ownerId)) return;
        const queuedMoves = await getQueuedMoves();
        if (!canRefreshQueuedSession(sessionId, generation, ownerId)) return;
        const legacyMoves = queuedMoves.filter(
          queuedMove => queuedMove.sessionId === sessionId && typeof queuedMove.sourcePgn !== 'string',
        );
        setLegacyQueuedMoves(previous =>
          previous.length === 0 && legacyMoves.length === 0 ? previous : legacyMoves,
        );
        if (queuedMoves.some((queuedMove) => queuedMove.sessionId === sessionId)) {
          setSyncRetrySessionId(sessionId);
          setError('Your saved moves could not be played.');
          return;
        }
        setSyncRetrySessionId(null);
        refreshQueuedSession(sessionId, generation);
      } catch (error: unknown) {
        if (!canRefreshQueuedSession(sessionId, generation, ownerId)) return;
        setSyncRetrySessionId(sessionId);
        setError(
          errorNotice(error, 'play your saved moves'),
        );
      }
    })();
  }, [canRefreshQueuedSession, refreshQueuedSession, updateBoard]);

  const discardLegacyQueuedMoves = async () => {
    const confirmation = legacyDiscard;
    const current = sessionRef.current;
    if (!confirmation || !current || current.id !== confirmation.sessionId ||
      current.player_id !== confirmation.playerId || legacyDiscardPendingRef.current ||
      !navigator.onLine) return;
    if (getStoredPlayerId() !== confirmation.playerId) {
      setError('Switch back to your profile to discard these moves.');
      return;
    }
    legacyDiscardPendingRef.current = true;
    setDiscardingLegacy(true);
    const generation = ++refreshGenerationRef.current;
    const stillCurrent = () => refreshGenerationRef.current === generation &&
      sessionRef.current?.id === confirmation.sessionId &&
      sessionRef.current.player_id === confirmation.playerId &&
      getStoredPlayerId() === confirmation.playerId;
    try {
      // Let any existing drain finish before removing only the confirmed local entries.
      await syncQueuedMoves();
      if (!stillCurrent()) return;
      const queuedMoves = await getQueuedMoves();
      if (!stillCurrent()) return;
      const confirmedLegacyMoves = queuedMoves.filter(queuedMove =>
        queuedMove.sessionId === confirmation.sessionId &&
        typeof queuedMove.sourcePgn !== 'string' &&
        confirmation.moves.some(confirmed =>
          confirmed.sessionId === queuedMove.sessionId && confirmed.move === queuedMove.move &&
          confirmed.timestamp === queuedMove.timestamp,
        ),
      );
      for (const queuedMove of confirmedLegacyMoves) {
        if (!stillCurrent()) return;
        await removeQueuedMove(queuedMove.sessionId, queuedMove.move, queuedMove.timestamp);
      }
      if (!stillCurrent()) return;
      setLegacyDiscard(null);
    } catch (cause) {
      if (stillCurrent()) setError(
        errorNotice(cause, 'discard your unsent moves'),
      );
      return;
    } finally {
      legacyDiscardPendingRef.current = false;
      setDiscardingLegacy(false);
    }
    // Keep the existing move lock until remaining intents and the canonical game are checked.
    synchronizeQueuedSession(confirmation.sessionId);
  };

  useEffect(() => {
    // A resumed conversion may already contain moves beyond its source FEN.
    // Reconstruct from the persisted custom game, never from the original review.
    if (initialSession?.sparring && initialSession.status === 'active') {
      synchronizeQueuedSession(initialSession.id);
    }
  }, [initialSession, synchronizeQueuedSession]);
  const retainTimedInterruption = useCallback((source: PlaySessionRead, response: PlayMoveResponse) => {
    if (sessionRef.current?.id === source.id && sessionRef.current.player_id === source.player_id &&
      source.coach_mode && response.clock && response.critical_interruption) {
      timedInterruptionRef.current = {
        sessionId: source.id, playerId: source.player_id,
        clockVersion: response.clock.version, interruption: response.critical_interruption,
      };
    }
  }, []);


  const sourceIsCurrent = useCallback((source: AssistanceSource) => {
    const activeSession = sessionRef.current;
    const color = sessionPlayerColor(activeSession);
    return activeSession?.id === source.sessionId && activeSession.player_id === source.playerId &&
      activeSession.status === 'active' && getStoredPlayerId() === source.playerId &&
      activeSession.clock?.version === source.clockVersion &&
      (!activeSession.clock || activeSession.clock.active_color === color) && !opponentPendingRef.current &&
      chessRef.current.fen() === source.fen && positionRevision.current === source.revision &&
      (color === undefined || chessRef.current.turn() === (color === 'white' ? 'w' : 'b')) &&
      criticalInterruptionRef.current === null && !takebackPendingRef.current &&
      !queuedMoveNeedsRefreshRef.current.has(source.sessionId);
  }, []);

  const requireProtectedRefresh = useCallback((source: Pick<AssistanceSource, 'sessionId' | 'playerId'>) => {
    if (sessionRef.current?.id !== source.sessionId || sessionRef.current.player_id !== source.playerId) return;
    queuedMoveNeedsRefreshRef.current.add(source.sessionId);
    setRefreshSessionId(source.sessionId);
  }, []);

  const commitProtectedMove = useCallback(async (move: string, graded: AssistanceState) => {
    if (graded.pending || assistanceRef.current !== graded || movePendingRef.current) return;
    if (!sourceIsCurrent(graded.source) || !navigator.onLine) {
      clearAssistance();
      setAssistanceError(navigator.onLine ? 'Check your move again.' : 'Reconnect to check your move again.');
      return;
    }
    if (!graded.result.grades.some(grade => grade.move === move)) return;
    movePendingRef.current = true;
    setMovePending(true);
    clearAssistance();
    try {
      const response = await ApiClient.makePlaySessionMove(graded.source.sessionId, {
        move, expected_generation: graded.result.generation,
        ...(graded.source.clockVersion !== undefined ? { expected_clock_version: graded.source.clockVersion } : {}),
      });
      if (graded.source.clockVersion !== undefined) {
        const current = sessionRef.current;
        if (current?.id === graded.source.sessionId && current.player_id === graded.source.playerId) {
          retainTimedInterruption(current, response);
        }
        if (current?.id !== graded.source.sessionId || current.player_id !== graded.source.playerId ||
          getStoredPlayerId() !== graded.source.playerId) {
          requireProtectedRefresh(graded.source);
          return;
        }
        await refreshQueuedSession(graded.source.sessionId);
      } else {
        if (!sourceIsCurrent(graded.source)) {
          requireProtectedRefresh(graded.source);
          return;
        }
        chessRef.current.move({ from: move.slice(0, 2), to: move.slice(2, 4), promotion: move[4] });
        flushSync(updateBoard);
        applyMoveResponse(response);
      }
    } catch (caught) {
      if (graded.source.clockVersion !== undefined) {
        await refreshQueuedSession(graded.source.sessionId);
        setAssistanceError(errorNotice(caught, 'save your move'));
        return;
      }
      if (!sourceIsCurrent(graded.source)) {
        requireProtectedRefresh(graded.source);
        return;
      }
      // A stale generation or an uncertain commit must be reconciled, never queued or replayed.
      if (!(caught instanceof ApiRequestError) || caught.status === 409 || caught.status >= 500) {
        queuedMoveNeedsRefreshRef.current.add(graded.source.sessionId);
        setRefreshSessionId(graded.source.sessionId);
      }
      if (caught instanceof BotPlayUnavailableError) {
        // The server saved the player's move before the bot failed; the refresh shows it.
        setAssistanceError(null);
        setBotPlayNotice(errorNotice(caught, 'let the bot move'));
        return;
      }
      setAssistanceError(errorNotice(caught, 'save your move', 'Open your saved position to see if your move is there.'));
    } finally {
      movePendingRef.current = false;
      setMovePending(false);
    }
  }, [applyMoveResponse, clearAssistance, refreshQueuedSession, requireProtectedRefresh, retainTimedInterruption, sourceIsCurrent, updateBoard]);

  const resumeBotTurn = async () => {
    const current = sessionRef.current;
    const color = sessionPlayerColor(current);
    if (!current || current.clock || current.status !== 'active' || !current.game_id || color === undefined ||
      chessRef.current.turn() === (color === 'white' ? 'w' : 'b') || !navigator.onLine ||
      current.player_id !== getStoredPlayerId() || movePendingRef.current || resigning ||
      takebackPendingRef.current || criticalInterruptionRef.current !== null ||
      queuedMoveNeedsRefreshRef.current.has(current.id)) return;
    const source: AssistanceSource = {
      sessionId: current.id, playerId: current.player_id,
      fen: chessRef.current.fen(), revision: positionRevision.current,
    };
    movePendingRef.current = true;
    setMovePending(true);
    clearAssistance();
    try {
      const response = await ApiClient.resumePlaySession(current.id, current.player_id);
      if (sessionRef.current?.id !== source.sessionId ||
        sessionRef.current.player_id !== source.playerId || getStoredPlayerId() !== source.playerId ||
        chessRef.current.fen() !== source.fen || positionRevision.current !== source.revision) {
        requireProtectedRefresh(source);
        return;
      }
      applyMoveResponse(response);
    } catch (caught) {
      requireProtectedRefresh(source);
      if (getStoredPlayerId() === source.playerId) {
        if (caught instanceof BotPlayUnavailableError) setBotPlayNotice(errorNotice(caught, 'let the bot move'));
        else setError(errorNotice(caught, 'let the bot move', 'Open your saved position to see if your move is there.'));
      }
    } finally {
      movePendingRef.current = false;
      setMovePending(false);
    }
  };

  const gradeMoves = useCallback(async (mode: PlayAssistanceMode, moves: string[]) => {
    const activeSession = sessionRef.current;
    if (!activeSession || movePendingRef.current || opponentPendingRef.current || assistanceRef.current?.pending || resigning ||
      takebackPendingRef.current || moves.length < 1 || moves.length > 3) return;
    const source: AssistanceSource = {
      sessionId: activeSession.id, playerId: activeSession.player_id,
      fen: chessRef.current.fen(), revision: positionRevision.current, clockVersion: activeSession.clock?.version,
    };
    clearAssistance();
    if (!navigator.onLine || !sourceIsCurrent(source)) {
      setAssistanceError('Check a move on your turn while you’re online.');
      return;
    }
    const request = ++assistanceRequest.current;
    const pending: AssistanceState = { source, mode, pending: true };
    assistanceRef.current = pending;
    setAssistance(pending);
    setHintPreview(null);
    try {
      const result = await ApiClient.gradePlayMoves(source.sessionId, {
        player_id: source.playerId, fen: source.fen, moves, mode,
      });
      // Cancellation hides the verdict, not assistance already durably recorded for this position.
      if (request !== assistanceRequest.current) return;
      if (!sourceIsCurrent(source) || !navigator.onLine || result.fen !== source.fen || result.mode !== mode) {
        clearAssistance();
        setAssistanceError('Check a move in the new position.');
        return;
      }
      if (!Number.isSafeInteger(result.generation) || result.generation < 0 ||
        result.grades.length !== moves.length || result.grades.some((grade, index) =>
          grade.move !== moves[index] || !['sound', 'inaccuracy', 'mistake', 'blunder'].includes(grade.band))) {
        throw new Error('Your move could not be checked. Try again.');
      }
      const graded: AssistanceState = { source, mode, pending: false, result };
      assistanceRef.current = graded;
      setAssistance(graded);
      // A blunder warning is about the live position, so show that position.
      if (mode === 'guard') setBrowsed(null);
      if (mode === 'guard' && result.grades[0].band !== 'blunder') {
        await commitProtectedMove(moves[0], graded);
      }
    } catch (caught) {
      if (request !== assistanceRequest.current) return;
      clearAssistance();
      if (caught instanceof ApiRequestError && caught.status === 409) {
        queuedMoveNeedsRefreshRef.current.add(source.sessionId);
        setRefreshSessionId(source.sessionId);
      }
      setAssistanceError(caught instanceof ApiRequestError && caught.status === 503
        ? 'Your move could not be checked. Try again.'
        : errorNotice(caught, 'check your move', 'Your move stays unplayed.'));
    }
  }, [clearAssistance, commitProtectedMove, resigning, sourceIsCurrent]);

  const handleMove = useCallback(async (lan: string) => {
    const activeSession = sessionRef.current;
    const color = sessionPlayerColor(activeSession);
    if (!activeSession || activeSession.status !== 'active' || takebackPendingRef.current || movePendingRef.current || opponentPendingRef.current || assistanceRef.current !== null ||
      (activeSession.clock && (!navigator.onLine || activeSession.clock.active_color !== color)) ||
      (color !== undefined && chessRef.current.turn() !== (color === 'white' ? 'w' : 'b')) ||
      criticalInterruptionRef.current !== null ||
      queuedMoveNeedsRefreshRef.current.has(activeSession.id)) return;
    if (guardEnabledRef.current) {
      void gradeMoves('guard', [lan]);
      return;
    }
    clearAssistance();
    movePendingRef.current = true;
    let moveApplied = false;
    setMovePending(true);
    const sourcePgn = chessRef.current.pgn();
    try {
      chessRef.current.move({ from: lan.slice(0, 2), to: lan.slice(2, 4), promotion: lan[4] });
      moveApplied = true;
      updateBoard();
      try {
        const response = await ApiClient.makePlaySessionMove(activeSession.id, {
          move: lan,
          ...(activeSession.clock ? { expected_clock_version: activeSession.clock.version } : {}),
        });
        if (activeSession.clock) {
          retainTimedInterruption(activeSession, response);
          if (sessionRef.current?.id !== activeSession.id ||
            sessionRef.current.player_id !== activeSession.player_id || getStoredPlayerId() !== activeSession.player_id) {
            requireProtectedRefresh({
              sessionId: activeSession.id, playerId: activeSession.player_id,
            });
            return;
          }
          await refreshQueuedSession(activeSession.id);
        } else applyMoveResponse(response);
      } catch (error: unknown) {
        if (!activeSession.clock && !navigator.onLine) {
          await queueMove(activeSession.id, lan, sourcePgn);
          queuedMoveNeedsRefreshRef.current.add(activeSession.id);
          setError(OFFLINE_MOVES);
          return;
        }
        throw error;
      }
    } catch (error: unknown) {
      if (activeSession.clock && moveApplied) {
        await refreshQueuedSession(activeSession.id);
      } else {
        if (moveApplied) chessRef.current.undo();
        if (moveApplied && sessionRef.current?.id === activeSession.id &&
          (!(error instanceof ApiRequestError) || error.status === 409 || error.status >= 500)) {
          queuedMoveNeedsRefreshRef.current.add(activeSession.id);
          setRefreshSessionId(activeSession.id);
        }
        updateBoard();
      }
      setError(errorNotice(error, 'save your move'));
    } finally {
      movePendingRef.current = false;
      setMovePending(false);
    }
  }, [applyMoveResponse, clearAssistance, gradeMoves, refreshQueuedSession, requireProtectedRefresh, retainTimedInterruption, updateBoard]);

  const takeback = async () => {
    const activeSession = sessionRef.current;
    if (!activeSession || activeSession.status !== 'active' || activeSession.coach_mode || activeSession.clock ||
      movePending || resigning || assistanceRef.current?.pending || takebackPendingRef.current || !navigator.onLine ||
      queuedMoveNeedsRefreshRef.current.has(activeSession.id) ||
      chessRef.current.history().length < 2) return;
    clearAssistance();
    takebackPendingRef.current = true;
    setTakingBack(true);
    let needsAuthoritativeRefresh = false;
    try {
      const queued = await getQueuedMoves();
      if (queued.some(move => move.sessionId === activeSession.id)) {
        queuedMoveNeedsRefreshRef.current.add(activeSession.id);
        setError('Play your saved moves before taking back.');
        return;
      }
      if (!navigator.onLine || sessionRef.current?.id !== activeSession.id ||
        queuedMoveNeedsRefreshRef.current.has(activeSession.id)) return;
      const restoredSession = await ApiClient.takebackPlaySession(activeSession.id);
      needsAuthoritativeRefresh = true;
      if (!restoredSession.game_id) throw new Error('Takeback response is missing the game record.');
      const game = await ApiClient.getGame(restoredSession.game_id);
      if (sessionRef.current?.id !== activeSession.id) return;
      const restoredChess = new Chess();
      restoredChess.loadPgn(game.pgn);
      chessRef.current = restoredChess;
      sessionRef.current = restoredSession;
      setSession(restoredSession);
      updateBoard();
      setError(null);
    } catch (caught) {
      const definiteRejection = caught instanceof ApiRequestError && caught.status >= 400 && caught.status < 500;
      if ((needsAuthoritativeRefresh || !definiteRejection) && sessionRef.current?.id === activeSession.id) {
        queuedMoveNeedsRefreshRef.current.add(activeSession.id);
        setRefreshSessionId(activeSession.id);
      }
      setError(errorNotice(caught, 'take back your move'));
    } finally {
      takebackPendingRef.current = false;
      setTakingBack(false);
    }
  };

  const newGame = () => {
    sessionRef.current = null;
    chessRef.current = new Chess(initialFen);
    setSession(null);
    setResigned(false);
    setServerResult(null);
    setHintPreview(null);
    setBrowsed(null);
    setFlipped(false);
    setGuardEnabled(false);
    setOpponentRetry(false);
    setRefreshSessionId(null);
    setSyncRetrySessionId(null);
    setError(null);
    setBotPlayNotice(null);
    updateBoard();
  };

  const resign = async () => {
    const activeSession = sessionRef.current;
    if (!activeSession || activeSession.status !== 'active' || movePending || resigning || assistanceRef.current?.pending || takebackPendingRef.current ||
      queuedMoveNeedsRefreshRef.current.has(activeSession.id)) return;
    clearAssistance();
    setResigning(true);
    try {
      const endedSession = await ApiClient.resignPlaySession(activeSession.id);
      if (endedSession.clock) {
        if (endedSession.pgn == null) throw new Error('Missing timed game snapshot.');
        const endedChess = new Chess();
        endedChess.loadPgn(endedSession.pgn);
        chessRef.current = endedChess;
        setClockSnapshotAt(performance.now());
        setServerResult(endedSession.result ?? null);
        updateBoard();
      }
      sessionRef.current = endedSession;
      setSession(endedSession);
      if (activeSession.clock) await refreshQueuedSession(activeSession.id);
      setResigned(true);
      criticalInterruptionRef.current = null;
      timedInterruptionRef.current = null;
      setCriticalInterruption(null);
      if (!activeSession.clock) setError(null);
    } catch (caught) {
      if (activeSession.clock) await refreshQueuedSession(activeSession.id);
      setError(errorNotice(caught, 'resign'));
    } finally {
      setResigning(false);
    }
  };

  useEffect(() => {
    if (initialSession || sessionRef.current) {
      setResuming(false);
      return;
    }

    const activeSessionId = restoreRetry?.sessionId || requestedSessionId || localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY);
    if (!activeSessionId) {
      setResuming(false);
      return;
    }

    setResuming(true);
    setRefreshSessionId(null);
    setError(null);
    let cancelled = false;
    let sessionResolved = false;
    void (async () => {
      try {
        const resumedSession = await ApiClient.getPlaySession(activeSessionId);
        const receivedAt = performance.now();
        sessionResolved = true;
        if (cancelled || sessionRef.current) return;
        if (resumedSession.status !== 'active' && !resumedSession.sparring &&
          (!resumedSession.clock || (requestedSessionId === activeSessionId && preservedSessionId.current))) {
          if (localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY) === activeSessionId) {
            localStorage.removeItem(ACTIVE_PLAY_SESSION_STORAGE_KEY);
          }
          setRestoreRetry(null);
          if (requestedSessionId) consumeRequestedSession();
          return;
        }

        const resumedChess = new Chess();
        let result: string | null = null;
        if (resumedSession.clock) {
          if (resumedSession.pgn == null) throw new Error('Missing timed game snapshot.');
          resumedChess.loadPgn(resumedSession.pgn);
          result = resumedSession.result ?? null;
        } else if (resumedSession.game_id) {
          const game = await ApiClient.getGame(resumedSession.game_id);
          if (cancelled || sessionRef.current) return;
          result = game.result;
          resumedChess.loadPgn(game.pgn);
        }
        let hasQueuedMove = false;
        let queuedMoveError: ReactNode = null;
        if (resumedSession.status === 'active' && !resumedSession.clock) {
          try {
            const queuedMoves = await getQueuedMoves();
            if (cancelled || sessionRef.current) return;
            hasQueuedMove = queuedMoves.some((queuedMove) => queuedMove.sessionId === resumedSession.id);
          } catch (error: unknown) {
            queuedMoveError = errorNotice(error, 'check your saved moves');
          }
        }
        if (cancelled || sessionRef.current) return;
        const needsRefresh = hasQueuedMove || queuedMoveError !== null;

        chessRef.current = resumedChess;
        sessionRef.current = resumedSession;
        if (needsRefresh) {
          queuedMoveNeedsRefreshRef.current.add(resumedSession.id);
        } else {
          queuedMoveNeedsRefreshRef.current.delete(resumedSession.id);
        }
        setSession(resumedSession);
        setServerResult(result);
        setClockSnapshotAt(receivedAt);
        setActivePlayerId(resumedSession.player_id);
        if (resumedSession.sparring) {
          setPlayerId(resumedSession.player_id);
          setBotLevel(resumedSession.opponent_config.bot_level ?? DEFAULT_BOT_LEVEL);
        }
        updateBoard();
        setError(
          queuedMoveError ??
            (hasQueuedMove && !navigator.onLine ? OFFLINE_MOVES : null),
        );
        if (needsRefresh && navigator.onLine) {
          synchronizeQueuedSession(resumedSession.id);
        }
      } catch (error: unknown) {
        if (cancelled || sessionRef.current) return;
        if (
          !sessionResolved &&
          error instanceof ApiRequestError &&
          (error.status === 404 || error.status === 422)
        ) {
          if (localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY) === activeSessionId) {
            localStorage.removeItem(ACTIVE_PLAY_SESSION_STORAGE_KEY);
          }
          setRestoreRetry(null);
          if (requestedSessionId) consumeRequestedSession();
          setError('You can’t open your last game. Start a new game.');
          return;
        }
        setRefreshSessionId(activeSessionId);
        setError(errorNotice(error, 'resume the game'));
      } finally {
        if (!cancelled) setResuming(false);
      }
    })();

    return () => {
      cancelled = true;
    };
  }, [initialSession, requestedSessionId, restoreRetry, consumeRequestedSession, synchronizeQueuedSession, updateBoard]);

  useEffect(() => {
    if (!currentSessionId || !currentSessionStatus) return;
    if (currentSessionStatus === 'active') {
      if (currentSessionId !== requestedSessionId || !preservedSessionId.current) {
        localStorage.setItem(ACTIVE_PLAY_SESSION_STORAGE_KEY, currentSessionId);
      }
    } else if (localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY) === currentSessionId) {
      localStorage.removeItem(ACTIVE_PLAY_SESSION_STORAGE_KEY);
    }
    if (currentSessionStatus !== 'active' && currentSessionId === requestedSessionId) {
      consumeRequestedSession();
    }
  }, [currentSessionId, currentSessionStatus, requestedSessionId, consumeRequestedSession]);

  useEffect(() => {
    const testWindow = window as unknown as Record<string, unknown>;
    if (!import.meta.env.DEV || testWindow.__e2e_offline_move !== true) return;
    testWindow.__e2e_move = async (from = 'e2', to = 'e4') => {
      await handleMove(`${from}${to}`);
    };
    return () => {
      delete testWindow.__e2e_move;
    };
  }, [handleMove]);

  useEffect(() => {
    const handleSyncSuccess = (event: Event) => {
      const { queuedMove, response, botPlayUnavailable } =
        (event as CustomEvent<QueuedMoveSyncSuccess>).detail;
      const currentSession = sessionRef.current;
      if (queuedMove.sessionId !== currentSession?.id) return;
      if (currentSession.clock) return;
      queuedMoveNeedsRefreshRef.current.add(queuedMove.sessionId);
      if (response !== null) applyMoveResponse(response);
      if (botPlayUnavailable !== undefined) setBotPlayNotice(errorNotice(botPlayUnavailable, 'let the bot move'));
    };
    const handleSyncFailure = (event: Event) => {
      const { queuedMove, error } =
        (event as CustomEvent<QueuedMoveSyncFailure>).detail;
      if (!queuedMove || queuedMove.sessionId === sessionRef.current?.id) {
        if (queuedMove && queuedMoveNeedsRefreshRef.current.has(queuedMove.sessionId)) {
          setSyncRetrySessionId(queuedMove.sessionId);
        }
        setError(errorNotice(error, 'play your saved move', 'Reconnect to try again.'));
      }
    };

    window.addEventListener(QUEUED_MOVE_SYNC_SUCCEEDED, handleSyncSuccess);
    window.addEventListener(QUEUED_MOVE_SYNC_FAILED, handleSyncFailure);
    return () => {
      refreshGenerationRef.current += 1;
      window.removeEventListener(QUEUED_MOVE_SYNC_SUCCEEDED, handleSyncSuccess);
      window.removeEventListener(QUEUED_MOVE_SYNC_FAILED, handleSyncFailure);
    };
  }, [applyMoveResponse]);

  useEffect(() => {
    const synchronizeOnReconnect = () => {
      const activeSessionId = sessionRef.current?.id;
      if (activeSessionId && queuedMoveNeedsRefreshRef.current.has(activeSessionId)) {
        if (sessionRef.current?.clock) void refreshQueuedSession(activeSessionId);
        else synchronizeQueuedSession(activeSessionId);
      }
    };
    window.addEventListener('online', synchronizeOnReconnect);
    return () => {
      window.removeEventListener('online', synchronizeOnReconnect);
    };
  }, [refreshQueuedSession, synchronizeQueuedSession]);
  const [sessionAnnouncement, setSessionAnnouncement] = useState('');
  const sessionId = session?.id;
  useEffect(() => {
    if (!sessionId) { setSessionAnnouncement(''); return; }
    const chess = chessRef.current;
    const lastMove = chess.history().at(-1);
    const whiteToMove = chess.turn() === 'w';
    const turn = `${whiteToMove ? 'White' : 'Black'} to move.`;
    const number = chess.moveNumber();
    setSessionAnnouncement(lastMove
      ? `Last move: ${whiteToMove ? `${number - 1}...` : `${number}.`} ${lastMove}. ${turn}`
      : turn);
  }, [sessionId]);


  const assistanceBlocked = browsing || movePending || opponentPending || resigning || takingBack || !online ||
    criticalInterruption !== null || !session || session.player_id !== getStoredPlayerId() ||
    (sessionPlayerColor(session) !== undefined && chessRef.current.turn() !==
      (sessionPlayerColor(session) === 'white' ? 'w' : 'b')) ||
    queuedMoveNeedsRefreshRef.current.has(session.id);
  const botTurnPending = !session?.clock && session?.status === 'active' && sessionPlayerColor(session) !== undefined &&
    session.player_id === getStoredPlayerId() && chessRef.current.turn() !==
      (sessionPlayerColor(session) === 'white' ? 'w' : 'b') &&
    !queuedMoveNeedsRefreshRef.current.has(session.id);

  const selectedBot = bots.find(bot => String(bot.level) === botLevel);
  const score = !session || session.status === 'active' ? null
    : session.sparring ? session.sparring.result ?? null
    : session.clock ? serverResult
    : resigned ? (sessionPlayerColor(session) === 'black' ? '1-0' : '0-1')
    : chessRef.current.isCheckmate() ? (chessRef.current.turn() === 'w' ? '0-1' : '1-0')
    : chessRef.current.isDraw() ? '1/2-1/2' : null;

  const playerSide = sessionPlayerColor(session) ?? 'white';
  const bottomSide = flipped ? (playerSide === 'white' ? 'black' : 'white') : playerSide;
  // A linked game, a drill, or a visit that left another game unfinished has its own way back.
  const canStartNewGame = !initialSession && !session?.sparring && !preservedSessionId.current;

  const dock = session ? <div className="play-dock">
      <MoveSteps count={moves.length} current={currentPly} onSelect={showPly} />
      {session.status === 'active' && confirmingResign ? <div className="play-confirm" role="group" aria-label="Confirm resignation"
        onKeyDown={event => { if (event.key === 'Escape') { event.preventDefault(); setConfirmingResign(false); } }}>
        <p>Resign this game?</p>
        <Button ref={keepPlayingButton} type="button" onClick={() => setConfirmingResign(false)} disabled={resigning}>Keep playing</Button>
        <Button type="button" className="play-confirm__resign" onClick={() => void resign()}
          disabled={movePending || resigning || takingBack || assistance?.pending || queuedMoveNeedsRefreshRef.current.has(session.id)}>
          {resigning ? 'Resigning…' : 'Resign game'}
        </Button>
      </div> : <div className="play-controls">
        <Button type="button" title="Flip board" aria-pressed={flipped} onClick={() => setFlipped(value => !value)}><Icon name="flip" /><span>Flip board</span></Button>
        {session.status === 'active' && !session.coach_mode && <Button type="button"
          data-testid="takeback-btn" onClick={() => void takeback()}
          disabled={!!session.clock || movePending || resigning || takingBack || assistance?.pending || !navigator.onLine ||
            chessRef.current.history().length < 2 || queuedMoveNeedsRefreshRef.current.has(session.id)}>
          <Icon name="takeback" /><span>{takingBack ? 'Taking back…' : 'Take back'}</span>
        </Button>}
        {session.status === 'active' && <Button ref={resignButton} type="button" onClick={() => setConfirmingResign(true)}
          disabled={movePending || resigning || takingBack || assistance?.pending || queuedMoveNeedsRefreshRef.current.has(session.id)}>
          <Icon name="resign" /><span>{resigning ? 'Resigning…' : 'Resign'}</span>
        </Button>}
      </div>}
      </div> : null;

  // The choice opens complete: the bot, its level and Start stay where they first appear.
  const [setupReady, setSetupReady] = useState(false);
  if (!setupReady && botsRead && (botChoiceReady || botChoiceError !== null)) setSetupReady(true);

  useBoardChrome(resuming ? { title: 'Play', desk: true } : session ? { title: session.sparring ? 'Convert the win' : `You – ${bots.find(bot => String(bot.level) === session.opponent_config.bot_level)?.name ?? 'Bot'}`, desk: true } : null);

  return (
    <div className="play-screen working-screen" data-testid="play-screen">
      <h1 ref={heading} tabIndex={-1}>{session?.sparring ? 'Convert the win' : 'Play a bot'}</h1>
      <div className="visually-hidden" role="status" aria-label="Game position">{sessionAnnouncement}</div>
      {resuming ? <LoadingLine data-testid="resuming-game">Opening your saved game…</LoadingLine> : null}
      <div className={session ? 'board-workspace play-game' : 'play-setup'}>
      {!session && !resuming && !refreshSessionId && <SetupBoard bottom={playerColor === 'black' ? 'black' : 'white'} />}
      {session && <div className="board-workspace__board">
      <CoachBoard
        fen={boardPosition.fen} pgn={boardPosition.pgn} frameRef={boardFrame}
        showMoves={false}
        controls={dock}
        {...(currentHint ? { fen: currentHint.fen, pgn: currentHint.fen === boardPosition.fen ? boardPosition.pgn : undefined, visualizations: currentHint.visualizations } : {})}
        testId="chessground-board"
        {...(view ? { fen: view.fen, pgn: view.pgn, previewLabel: view.label, visualizations: [] } : {})}
        preview={view !== null || (currentHint !== null && currentHint.fen !== boardPosition.fen)}
        orientation={bottomSide}
        gameEnded={session.status !== 'active'}
        deferMoveToParent={guardEnabled}
        premoveColor={!view && online && session.status === 'active' && !resigning && !takingBack &&
          criticalInterruption === null && !currentHint && assistance === null && (!!session.clock || !queuedMoveNeedsRefreshRef.current.has(session.id))
          ? sessionPlayerColor(session) : undefined}
        disabled={session.status !== 'active' || movePending || opponentPending || resigning || takingBack || assistance !== null ||
          (!!session.clock && (!online || session.clock.active_color !== sessionPlayerColor(session))) ||
          (sessionPlayerColor(session) !== undefined && chessRef.current.turn() !==
            (sessionPlayerColor(session) === 'white' ? 'w' : 'b')) ||
          criticalInterruption !== null || (currentHint !== null && currentHint.fen !== boardPosition.fen) ||
          queuedMoveNeedsRefreshRef.current.has(session.id)}
        onMove={session.status === 'active' ? handleMove : undefined}
      />
      </div>}
      <div className="board-workspace__side">
      {!session && !resuming && !refreshSessionId && (setupReady ?
        <Panel className="player-setup" title="Your bot">
          {selectedBot ? <OpponentCard bot={selectedBot} total={bots.length} /> : null}
          <div className="player-setup__launch">
            <label>Bot level
              <select data-testid="bot-level-select" value={botLevel} disabled={!playerId || !botChoiceReady || botChoicePending}
                onChange={event => void chooseBotLevel(event.target.value)}>
                {bots.map(bot => <option key={bot.level} value={String(bot.level)}>{bot.level}. {bot.name}</option>)}
              </select>
            </label>
            <Button variant="primary" onClick={startGame} disabled={awaitingPlayer || !playerId || !botChoiceReady || botChoicePending || startingGame} data-testid="start-btn">Start game</Button>
          </div>
          {botChoiceError ? <div role="alert"><p>{botChoiceError}</p><Button onClick={() => setBotChoiceRequest(value => value + 1)}>Get your bot level</Button></div> : null}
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
        </Panel> : <LoadingLine>Getting your bot ready…</LoadingLine>
      )}
      {playerError}
      {botPlayNotice && <div className="error report-error" role="alert">{botPlayNotice}</div>}
      {error && <div className="error report-error" role="alert">{error}</div>}
      {syncRetrySessionId ? (
        <>
          <Button
            type="button"
            data-testid="retry-move-sync"
            disabled={!online || discardingLegacy || legacyDiscard?.sessionId === syncRetrySessionId}
            onClick={() => synchronizeQueuedSession(syncRetrySessionId)}
          >
            Play saved moves
          </Button>
          {session && legacyQueuedMoves.some(move => move.sessionId === session.id) && (
            <Button type="button" disabled={discardingLegacy || !online || legacyDiscard !== null}
              onClick={() => setLegacyDiscard({
                sessionId: session.id, playerId: session.player_id, moves: legacyQueuedMoves,
              })}>
              Discard older moves…
            </Button>
          )}
        </>
      ) : null}
      {legacyDiscard && legacyDiscard.sessionId === session?.id && (
        <div role="region" aria-label="Discard older moves" aria-busy={discardingLegacy}>
          <p>You lose only the older unsent moves from this game. Your other moves stay saved.</p>
          <Button type="button" disabled={discardingLegacy || !online}
            onClick={() => void discardLegacyQueuedMoves()}>
            Discard older moves
          </Button>
          <Button type="button" disabled={discardingLegacy} onClick={() => setLegacyDiscard(null)}>
            Keep moves
          </Button>
        </div>
      )}
      {refreshSessionId ? (
        <Button
          type="button"
          data-testid="retry-game-refresh"
          onClick={() => {
            if (sessionRef.current) synchronizeQueuedSession(refreshSessionId);
            else setRestoreRetry({ sessionId: refreshSessionId });
          }}
        >
          Open saved position
        </Button>
      ) : null}
      {session?.clock && session.status === 'active' && !online ? <p role="status">Reconnect to move. Your clock keeps running.</p> : null}
      {opponentRetry && !opponentPending && session?.status === 'active' ? <Button type="button"
        disabled={!online || queuedMoveNeedsRefreshRef.current.has(session.id)}
        onClick={() => void resumeOpponent()}>Let the bot move</Button> : null}
      {session && <Panel title="Current game" className="play-table">
        <PlayerStrips bottom={bottomSide} player={playerSide} active={session.status === 'active'}
          bot={bots.find(bot => String(bot.level) === session.opponent_config.bot_level)}
          thinking={session.status === 'active' && (opponentPending || movePending)}
          moves={moves} fen={boardPosition.fen} turn={chessRef.current.turn()}
          clock={session.clock} snapshotAt={clockSnapshotAt} onDeadline={onClockDeadline} />
        <div className="play-sheet">
        <p className="play-sheet__caption">
          <span className="visually-hidden" role="status">{opponentPending || movePending ? 'The bot is thinking…' : ''}</span>
          {view ? <span>Earlier position</span>
            : session.status !== 'active' ? <span>Game over</span>
            : sessionPlayerColor(session) === undefined ? <span>Game in progress</span>
            : <span>{chessRef.current.turn() === (playerSide === 'white' ? 'w' : 'b') ? 'Your move' : 'Bot to move'}</span>}
          {session.sparring ? (session.status === 'active' ? <span>Win this position.</span> : null)
            : session.clock ? <span>{session.clock.initial_seconds / 60} min + {session.clock.increment_seconds} s</span> : <span>Untimed</span>}
          <span className="visually-hidden" aria-hidden="true" data-testid="session-info">Status: {session.status}</span></p>
        <MoveSheet moves={moves} current={currentPly} onSelect={showPly} testId="chessground-board-san-move-list" />
      {botTurnPending && !movePending && <div className="play-sheet__wait" role="status">
        <Button type="button" onClick={() => void resumeBotTurn()}
          disabled={resigning || takingBack || !online || criticalInterruption !== null}>
          Let the bot move
        </Button>
      </div>}
      {session && session.status !== 'active' && <div ref={resultPanel} role={resigned ? 'status' : undefined} data-testid="game-result" className="play-result">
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
        </> : resigned ? 'You resign. The bot wins.' : chessRef.current.isCheckmate()
          ? `Checkmate. ${chessRef.current.turn() === 'w' ? 'Black' : 'White'} wins.`
          : chessRef.current.isStalemate() ? 'Draw by stalemate.'
          : chessRef.current.isDraw() ? 'Draw.' : 'Game ended.'}
        </div>
        {session.game_id && <PlayReviewStatus key={session.game_id} gameId={session.game_id} />}
        <div className="play-result__actions">
        {session.game_id && <AppLink className="play-result__review" path={`/games/${encodeURIComponent(session.game_id)}/analysis`}
          onNavigate={onNavigate}>Review game</AppLink>}
        {canStartNewGame ? <Button type="button" onClick={newGame}>New game</Button> : null}
        </div>
      </div>}
        </div>
      </Panel>}
      </div>
      <div className="play-panel">
      {session?.status === 'active' && <HintPanel playerId={session.player_id} sessionId={session.id} board={boardFrame}
        fen={boardPosition.fen} onPreview={handleHintPreview}
        disabled={browsing || movePending || opponentPending || resigning || takingBack || assistance !== null || criticalInterruption !== null ||
          (sessionPlayerColor(session) !== undefined && chessRef.current.turn() !==
            (sessionPlayerColor(session) === 'white' ? 'w' : 'b')) ||
          queuedMoveNeedsRefreshRef.current.has(session.id)} />}
      {session?.status === 'active' && <Panel title="Move assistance" aria-label="Move assistance" className="play-assist">
        <label>
          <input ref={guardToggle} type="checkbox" checked={guardEnabled} disabled={movePending || resigning || takingBack}
            onChange={event => { clearAssistance(); setGuardEnabled(event.target.checked); }} />
          Blunder guard
        </label>
        {browsing ? <p role="status">Go to the latest move to ask for help.</p> : null}
        {!online && guardEnabled ? <p role="status">Turn off blunder guard to move offline.</p> : null}
        <label>Add candidate move
          <select aria-label="Add candidate move" value="" disabled={assistanceBlocked || assistance?.pending || candidateMoves.length >= 3}
            onChange={event => {
              const move = event.target.value;
              if (!move || candidateMoves.includes(move) || candidateMoves.length >= 3) return;
              clearAssistance();
              setCandidateMoves(previous => [...previous, move]);
            }}>
            <option value="">Choose…</option>
            {legalCandidates.filter(candidate => !candidateMoves.includes(candidate.move)).map(candidate =>
              <option key={candidate.move} value={candidate.move}>{candidate.san}</option>)}
          </select>
        </label>
        {candidateMoves.length > 0 ? <ul aria-label="Selected candidates">
          {candidateMoves.map(move => <li key={move}>
            {legalCandidates.find(candidate => candidate.move === move)?.san}
            {' '}<Button type="button" disabled={movePending || assistance?.pending}
              onClick={() => { clearAssistance(); setCandidateMoves(previous => previous.filter(value => value !== move)); }}>
              Remove {legalCandidates.find(candidate => candidate.move === move)?.san}
            </Button>
          </li>)}
        </ul> : null}
        <Button type="button" disabled={assistanceBlocked || assistance?.pending || candidateMoves.length === 0}
          onClick={() => void gradeMoves('candidates', candidateMoves)}>Check moves</Button>
        {candidateMoves.length > 0 || assistance ? <Button type="button" disabled={movePending}
          onClick={() => { clearAssistance(); setCandidateMoves([]); }}>
          {assistance?.pending ? 'Cancel check' : 'Clear moves'}
        </Button> : null}
        {assistance?.pending ? <p role="status" aria-live="polite">
          Checking your {assistance.mode === 'guard' ? 'move' : 'moves'}…
        </p> : null}
        {assistanceError ? <p role="alert">{assistanceError}</p> : null}
        {assistance && !assistance.pending && assistance.mode === 'candidates' ? <ul aria-label="Candidate grades">
          {assistance.result.grades.map(grade => <li key={grade.move}>
            <strong>{chessRef.current.moveNumber()}{chessRef.current.turn() === 'w' ? '. ' : '... '}{grade.san}: {grade.band === 'sound' ? 'good move' : grade.band}</strong>
            {' '}<Button type="button" disabled={assistanceBlocked}
              onClick={() => void commitProtectedMove(grade.move, assistance)}>Play {grade.san}</Button>
          </li>)}
        </ul> : null}
        {assistance && !assistance.pending && assistance.mode === 'guard' ? <div role="alertdialog" className="play-warning"
          aria-label="Blunder warning" aria-describedby="play-blunder-warning" onKeyDown={event => {
            if (event.key === 'Escape') { clearAssistance(); guardToggle.current?.focus(); }
          }}>
          <p id="play-blunder-warning"><strong>{chessRef.current.moveNumber()}{chessRef.current.turn() === 'w' ? '. ' : '... '}{assistance.result.grades[0].san} is a blunder.</strong></p>
          <Button ref={guardCancel} type="button" variant="primary" onClick={() => { clearAssistance(); guardToggle.current?.focus(); }}>Cancel</Button>
          <Button type="button" disabled={assistanceBlocked}
            onClick={() => void commitProtectedMove(assistance.result.grades[0].move, assistance)}>Play anyway</Button>
        </div> : null}
        <details className="play-how">
          <summary>How this works</summary>
          {session.clock ? <p>In a timed game, you cannot take back, and asking for help does not stop your clock.</p> : null}
          <p>Moves you check or play with a hint don’t count as good moves, even after a take back.</p>
          <p>Blunder guard asks before you play a blunder.</p>
          <p>Choose up to three moves to check before you play.</p>
          <p>Turn on “Count the meters as a hint” to count a reading on your turn.</p>
        </details>
      </Panel>}
      {session?.status === 'active' && <PlayHealth playerId={session.player_id} sessionId={session.id}
        fen={boardPosition.fen} previousFen={boardPosition.previousFen} learner={sessionPlayerColor(session)}
        learnerToMove={sessionPlayerColor(session) !== undefined && chessRef.current.turn() ===
          (sessionPlayerColor(session) === 'white' ? 'w' : 'b')}
        browsing={browsing} />}
      {session ? <KeyboardHelp letters={singleKeys} onLettersChange={on => {
        setSingleKeys(on);
        try { localStorage.setItem(SINGLE_KEYS_STORAGE_KEY, on ? 'on' : 'off'); } catch { /* The choice lasts for this visit. */ }
      }} /> : null}
      </div>
      </div>
      {criticalInterruption ? (
        <div className="play-review" ref={interruptionPanel} tabIndex={-1} role="region" aria-label="Coach review">
        <CriticalMomentReview
          lesson={criticalInterruption.lesson}
          evidence={criticalInterruption}
          opportunityId={criticalInterruption.opportunity_id}
          sessionId={criticalInterruption.study_session_id}
          onComplete={resumeAfterCriticalReview}
        />
        </div>
      ) : null}
    </div>
  );
}
