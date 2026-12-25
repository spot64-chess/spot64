import { useEffect, useState, type ReactNode } from 'react';
import { Chess } from 'chess.js';
import { ApiClient, ApiRequestError, ensurePlayerAuthorization, getActivePlayerId } from '../api/client';
import { ACTIVE_PLAY_SESSION_STORAGE_KEY } from '../api/playSessionStorage';
import type { PuzzleMistakesRead } from '../api/types';
import { AppLink } from './AppLink';
import { BoardPicture } from './BoardPicture';
import { errorNotice } from './ErrorNotice';
import { gamePlayers, resultText } from './gameLabel';
import { Column } from './Layout';
import { Button, LoadingLine } from './Primitives';
import { puzzleRatingText } from './puzzleRating';
import { mistakeName, ProvisionalNote } from './provisional';
import './TodayProgress.css';

interface TodayLine {
  title: string;
  text: ReactNode;
  action: string;
  path: string;
  provisional?: boolean;
}

interface TodayData {
  first: TodayLine;
  board: string | null;
  lines: TodayLine[];
  startPuzzle: boolean;
  errors: ReactNode[];
}

const START = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR';
const FIRST_GAME: TodayLine = { title: 'Your game', text: null, action: 'Play your first game', path: '/play' };

async function activeGame(playerId: string) {
  const id = localStorage.getItem(ACTIVE_PLAY_SESSION_STORAGE_KEY);
  if (!id) return null;
  try {
    const game = await ApiClient.getPlaySession(id);
    return game.player_id === playerId && game.status === 'active' ? game : null;
  } catch (cause) {
    if (cause instanceof ApiRequestError && (cause.status === 404 || cause.status === 422)) return null;
    throw cause;
  }
}

function ranks(pgn: string | null): string {
  if (!pgn) return START;
  const board = new Chess();
  board.loadPgn(pgn);
  return board.fen().split(' ')[0];
}

async function nextLesson(): Promise<TodayLine | null> {
  let offset = 0;
  let lesson: PuzzleMistakesRead['items'][number] | undefined;
  while (!lesson) {
    const page = await ApiClient.getPuzzleMistakes(offset);
    lesson = page.items.find(item => item.due && item.attempts_remaining > 0);
    if (!lesson && !page.has_more) return null;
    offset = page.offset + page.limit;
  }
  // The review only names the move: without it the lesson still opens.
  const review = await ApiClient.getGameReview(lesson.game_id).catch(() => null);
  const move = review?.moves.find(move => move.ply === lesson.ply);
  const query = new URLSearchParams({ lesson: lesson.lesson_id, game: lesson.game_id });
  const label = move ? mistakeName(`${Math.ceil(move.ply / 2)}${move.ply % 2 ? '.' : '…'} ${move.san}`, lesson.provisional) : null;
  return { title: 'Today’s lesson', text: label ? `Find a better move than ${label}.` : 'Find a better move.',
    action: 'Practise', path: `/puzzles?${query}`, provisional: Boolean(label && lesson.provisional) };
}

async function loadToday(): Promise<TodayData> {
  const playerId = await ensurePlayerAuthorization(getActivePlayerId());
  const [games, active] = await Promise.all([ApiClient.getPlayerGames(playerId), activeGame(playerId)]);
  const latest = games.items[0];
  if (!latest && !active) return { first: FIRST_GAME, board: START, lines: [], startPuzzle: false, errors: [] };
  const players = latest ? gamePlayers(latest, playerId) : null;
  const [board, lesson, puzzles, insights] = await Promise.allSettled([
    active ? Promise.resolve().then(() => ranks(active.pgn))
      : ApiClient.getGame(latest!.id).then(game => {
        // An import may hold a variant, or notation that only the server reads. Its review opens without the small board.
        try { return ranks(game.pgn); } catch { return null; }
      }),
    nextLesson(), ApiClient.getActivePuzzleRun(), ApiClient.getPlayerInsights(playerId),
  ]);
  const first: TodayLine = active ? { title: 'Your game', text: 'Your game against the bot is unfinished.', action: 'Continue', path: '/play' }
    : { title: 'Your game', text: <>{latest!.white === playerId ? 'You' : players!.white} – {latest!.black === playerId ? 'You' : players!.black}, {resultText(latest!.result)}.{latest!.diagnosis_count > 0 ? ` ${latest!.diagnosis_count} ${latest!.diagnosis_count === 1 ? 'mistake' : 'mistakes'} to look at.` : ''}</>,
      action: 'Review', path: `/games/${encodeURIComponent(latest!.id)}/analysis` };
  const lines: TodayLine[] = [];
  const puzzle = puzzles.status === 'fulfilled' ? puzzles.value : null;
  const run = puzzle?.run?.state === 'active' ? puzzle.run : null;
  // An active puzzle must end before Puzzles can open a lesson from a game.
  if (!run && lesson.status === 'fulfilled' && lesson.value) lines.push(lesson.value);
  const daily = puzzle?.daily;
  const startPuzzle = Boolean(!run && daily && daily.remaining > 0);
  if (run || startPuzzle) {
    const turn = run ? (run.fen.split(' ')[1] === 'w' ? 'White to move.' : 'Black to move.') : '';
    const count = daily && daily.total > 0 ? `${daily.completed} of ${daily.total} puzzles done.` : '';
    lines.push({ title: 'Today’s puzzle', text: `${turn} ${count}`.trim(), action: 'Solve', path: '/puzzles' });
  }
  const accuracy = insights.status === 'fulfilled' ? insights.value.overall.accuracy : null;
  lines.push({ title: 'Your progress', text: <>
    {insights.status === 'fulfilled' ? (accuracy === null ? 'Accuracy: Not enough games yet.' : `Accuracy: ${Math.round(accuracy)}%.`) : null}
    {daily?.rated_count ? ` Puzzle rating: ${puzzleRatingText(daily.rating, daily.rated_count, true)}.` : null}
  </>, action: 'See more', path: '/profile' });
  const errors: ReactNode[] = [];
  for (const [result, action] of [[board, 'show the game position'], [lesson, 'find a lesson'], [puzzles, 'load your puzzles'], [insights, 'load your accuracy']] as const) {
    if (result.status === 'rejected') errors.push(errorNotice(result.reason, action));
  }
  return { first, board: board.status === 'fulfilled' ? board.value : null, lines, startPuzzle, errors };
}

export function TodayScreen({ onNavigate }: { onNavigate: (path: string) => void }) {
  const [data, setData] = useState<TodayData | null>(null);
  const [error, setError] = useState<ReactNode>(null);
  const [request, setRequest] = useState(0);
  const [starting, setStarting] = useState(false);
  useEffect(() => {
    let cancelled = false;
    void loadToday().then(result => { if (!cancelled) setData(result); }).catch((cause: unknown) => {
      if (!cancelled) setError(errorNotice(cause, 'load Today'));
    });
    return () => { cancelled = true; };
  }, [request]);

  const solve = async () => {
    setStarting(true);
    setError(null);
    try {
      await ApiClient.startPuzzleRun({ mode: 'daily' });
      onNavigate('/puzzles');
    } catch (cause) {
      setError(errorNotice(cause, 'start your puzzle'));
    } finally { setStarting(false); }
  };
  return <Column className="today-screen" aria-labelledby="today-title">
    <header><h1 id="today-title">Today</h1></header>
    {data ? <ul className="today-lines" data-board={Boolean(data.board)}>
      <li className="today-first">
        <div><h2>{data.first.title}</h2>{data.first.text ? <p>{data.first.text}</p> : null}</div>
        <AppLink className="btn btn--primary today-first-action" path={data.first.path} onNavigate={onNavigate}>
          {data.first.action}{data.board ? <div className="today-board"><BoardPicture ranks={data.board} /></div> : null}
        </AppLink>
      </li>
      {data.lines.map(line => <li key={line.title}>
        <div><h2>{line.title}</h2>{line.text ? <p>{line.text}</p> : null}{line.provisional ? <ProvisionalNote /> : null}</div>
        {data.startPuzzle && line.path === '/puzzles' ? <Button disabled={starting} onClick={() => void solve()}>{line.action}</Button>
          : <AppLink className="btn" path={line.path} onNavigate={onNavigate}>{line.action}</AppLink>}
      </li>)}
    </ul> : !error ? <LoadingLine>Loading Today…</LoadingLine> : null}
    {error || data?.errors.length ? <div role="alert" className="report-error">
      {error ? <p>{error}</p> : null}{data?.errors.map((notice, index) => <p key={index}>{notice}</p>)}
      {!data || data.errors.length ? <Button onClick={() => { setError(null); setRequest(value => value + 1); }}>Try again</Button> : null}
    </div> : null}
  </Column>;
}
