import { useRef, useState } from 'react';
import { Chess } from 'chess.js';
import type { SentenceEvidence, Visualization } from '../api/types';

interface Preview {
  lesson: string;
  sentence: SentenceEvidence;
  fen: string;
  lastMove?: string;
  marks?: Visualization[];
}

/** The lesson's own board position and answer are never inputs to the example. */
export function useLessonEvidence(lesson: string | null) {
  const board = useRef<HTMLDivElement>(null);
  const [example, setExample] = useState<Preview | null>(null);
  const preview = example?.lesson === lesson ? example : null;
  if (example && !preview) setExample(null);
  const clear = () => setExample(null);
  const onPreview = (moves: string[] | null, sentence?: SentenceEvidence, marks?: Visualization[]) => {
    if (moves === null) return clear();
    if (lesson === null || !sentence?.origin_fen) return;
    const chess = new Chess(sentence.origin_fen);
    for (const move of moves) chess.move(move);
    setExample({ lesson, sentence, fen: chess.fen(), lastMove: moves.at(-1), marks });
  };
  return { preview, board, clear, onPreview };
}
