import { useEffect, useEffectEvent, useState, type ReactNode, type RefObject } from 'react';
import { ApiClient, ApiRequestError } from '../api/client';
import type { GameMoveReviewRead, ReviewComparisonRead, SentenceEvidence, Visualization } from '../api/types';
import { readCoachTone } from '../experimentalCoach';
import { errorNotice } from './ErrorNotice';
import { ExplanationSentences } from './ExplanationSentences';
import { Button, LoadingLine } from './Primitives';
import { BUSY_RETRY_DELAYS_MS } from './useEngine';

type Told = NonNullable<ReviewComparisonRead['lesson']>;
type Drawn = NonNullable<Told['threat']>;
type Lesson = { told: Told | null } | { error: ReactNode };

/** The engine serves one request at a time, so a busy answer is tried again before it shows. */
async function readLesson(gameId: string, move: GameMoveReviewRead, signal: AbortSignal): Promise<Lesson | undefined> {
  for (let tries = 0; ; tries += 1) {
    try {
      const read = await ApiClient.explainReviewMove(gameId, move.ply, { coach: 'experimental', tone: readCoachTone(), signal });
      const current = read?.source_fen === move.source_fen && read.played.moves[0]?.uci === move.move_uci;
      return { told: current ? read.lesson : null };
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

/** The moves as arrows, numbered when there are several, and the pieces they go for. */
function drawn({ moves, squares }: Drawn, intent: 'better' | 'played', first: string, target: string): Visualization[] {
  return [
    ...moves.map((move, index) => ({ command: 'draw_arrow' as const, intent, origin: move.slice(0, 2), target: move.slice(2, 4),
      description: index === 0 ? first : 'What comes next' })),
    ...squares.map(square => ({ command: 'highlight_square' as const, square, description: target })),
  ];
}

/** The sentences up to and with each one that plays on the board, so its button ends a paragraph. */
function steps(text: SentenceEvidence[]): SentenceEvidence[][] {
  const found: SentenceEvidence[][] = [[]];
  for (const sentence of text) {
    found.at(-1)!.push(sentence);
    if (sentence.moves.length > 0) found.push([]);
  }
  return found.filter(step => step.length > 0);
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
    if (!read || !('told' in read) || !read.told) return;
    const { threat, chance } = read.told;
    if (threat) onReady(drawn(threat, 'played', 'What your opponent can do', 'What it goes for'), 'after');
    else if (chance) onReady(drawn(chance, 'better', 'Better move', 'The attack'), 'before');
  });
  useEffect(() => {
    const controller = new AbortController();
    void readLesson(gameId, move, controller.signal).then(read => { if (!controller.signal.aborted) arrived(read); });
    return () => controller.abort();
  }, [gameId, move, attempt]);

  // The lines below say what happened when the coach has nothing to add.
  if (lesson && 'told' in lesson && !lesson.told) return null;
  const told = lesson && 'told' in lesson ? lesson.told : null;
  const sentences = (shown: SentenceEvidence[]) => <ExplanationSentences sentences={shown} selected={pinnedSentence}
    label="Evidence: Experimental coach" returnLabel="Return to game" board={board}
    onPreview={(moves, sentence, marks) => onPreview(moves, marks, sentence)} />;
  return <section className="review-coach" aria-label="Experimental coach">
    <h4>Experimental coach</h4>
    {!lesson ? <LoadingLine>Looking for the reason…</LoadingLine>
      : 'error' in lesson ? <>{lesson.error}<Button onClick={() => { setLesson(undefined); setAttempt(count => count + 1); }}>Try again</Button></>
        : told && <>
          <div className="review-coach__headline">{sentences([told.headline])}</div>
          {steps(told.text).map((step, index) => <div key={index}>{sentences(step)}</div>)}
          {told.habit && <p className="review-coach__habit">{told.habit}</p>}
          {told.question && <details>
            <summary>{told.question.text}</summary>
            <p>{told.question.answer}</p>
          </details>}
          {told.also && <div className="review-coach__also">{sentences([told.also])}</div>}
        </>}
  </section>;
}
