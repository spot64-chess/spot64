import { useEffect, useEffectEvent, useState, type ReactNode, type RefObject } from 'react';
import { ApiClient, ApiRequestError } from '../api/client';
import type { GameMoveReviewRead, ReviewComparisonRead, SentenceEvidence, Visualization } from '../api/types';
import { readCoachTone } from '../experimentalCoach';
import { errorNotice } from './ErrorNotice';
import { ExplanationSentences } from './ExplanationSentences';
import { Button, LoadingLine } from './Primitives';
import { BUSY_RETRY_DELAYS_MS } from './useEngine';

type LessonThreat = NonNullable<ReviewComparisonRead['lesson_threat']>;
type Lesson = { told: SentenceEvidence[]; threat: LessonThreat | null } | { error: ReactNode };

/** The engine serves one request at a time, so a busy answer is tried again before it shows. */
async function readLesson(gameId: string, move: GameMoveReviewRead, signal: AbortSignal): Promise<Lesson | undefined> {
  for (let tries = 0; ; tries += 1) {
    try {
      const read = await ApiClient.explainReviewMove(gameId, move.ply, { coach: 'experimental', tone: readCoachTone(), signal });
      const current = read?.source_fen === move.source_fen && read.played.moves[0]?.uci === move.move_uci;
      return { told: current ? read.lesson ?? [] : [], threat: current ? read.lesson_threat : null };
    } catch (caught) {
      if (signal.aborted) return undefined;
      if (caught instanceof ApiRequestError && caught.status === 503 && tries < BUSY_RETRY_DELAYS_MS.length) {
        await new Promise<void>(resolve => { window.setTimeout(resolve, BUSY_RETRY_DELAYS_MS[tries]); });
        if (signal.aborted) return undefined;
        continue;
      }
      return { error: errorNotice(caught, 'explain this move') };
    }
  }
}

/** The better move as an arrow, with the pieces its sentence names. The moves of every sentence
 * start with the played move or with a better one, and the best one comes first. */
function betterMove(told: SentenceEvidence[], played: string): Visualization[] {
  const best = told.find(sentence => sentence.moves.length > 0 && sentence.moves[0] !== played)?.moves[0];
  if (!best) return [];
  const squares = told.flatMap(sentence => sentence.moves[0] === best ? sentence.squares : []);
  return [
    { command: 'draw_arrow', intent: 'better', origin: best.slice(0, 2), target: best.slice(2, 4), description: 'Better move' },
    ...squares.map(square => ({ command: 'highlight_square' as const, square, description: 'The attack' })),
  ];
}

/** What the opponent can do with the played move: numbered arrows on the board after it, and what they go for. */
function threatened({ moves, squares }: LessonThreat): Visualization[] {
  return [
    ...moves.map((move, index) => ({ command: 'draw_arrow' as const, intent: 'played' as const, origin: move.slice(0, 2), target: move.slice(2, 4),
      description: index === 0 ? 'What your opponent can do' : 'What comes next' })),
    ...squares.map(square => ({ command: 'highlight_square' as const, square, description: 'What it goes for' })),
  ];
}

interface Props {
  gameId: string;
  move: GameMoveReviewRead;
  pinnedSentence?: SentenceEvidence;
  onPreview: (moves: string[] | null, marks?: Visualization[], sentence?: SentenceEvidence) => void;
  /** The lesson is here: marks for the board after the move, or before it, unless it already shows something. */
  onReady: (marks: Visualization[], board: 'before' | 'after') => void;
  /** The review board the evidence shows on. */
  board?: RefObject<HTMLElement | null>;
}

/** The experimental coach's lesson for one move. Give it a key per move: it asks once, when it opens. */
export function CoachLesson({ gameId, move, pinnedSentence, onPreview, onReady, board }: Props) {
  const [attempt, setAttempt] = useState(0);
  const [lesson, setLesson] = useState<Lesson>();
  const arrived = useEffectEvent((read: Lesson | undefined) => {
    setLesson(read);
    if (!read || !('told' in read)) return;
    const better = betterMove(read.told, move.move_uci);
    if (read.threat) onReady(threatened(read.threat), 'after');
    else if (better.length > 0) onReady(better, 'before');
  });
  useEffect(() => {
    const controller = new AbortController();
    void readLesson(gameId, move, controller.signal).then(read => { if (!controller.signal.aborted) arrived(read); });
    return () => controller.abort();
  }, [gameId, move, attempt]);

  // The lines below say what happened when the coach has nothing to add.
  if (lesson && 'told' in lesson && !lesson.told.length) return null;
  const sentences = (shown: SentenceEvidence[]) => <ExplanationSentences sentences={shown} selected={pinnedSentence}
    label="Evidence: Experimental coach" returnLabel="Return to game" board={board}
    onPreview={(moves, sentence, marks) => onPreview(moves, marks, sentence)} />;
  return <section className="review-coach" aria-label="Experimental coach">
    <h4>Experimental coach</h4>
    {!lesson ? <LoadingLine>Looking for the reason…</LoadingLine>
      : 'error' in lesson ? <>{lesson.error}<Button onClick={() => { setLesson(undefined); setAttempt(count => count + 1); }}>Try again</Button></>
        : <>
          {sentences(lesson.told.slice(0, 1))}
          {lesson.told.length > 1 && <details>
            <summary>Why, and what was better</summary>
            {lesson.told.slice(1).map((sentence, index) => <div key={index}>{sentences([sentence])}</div>)}
          </details>}
        </>}
  </section>;
}
