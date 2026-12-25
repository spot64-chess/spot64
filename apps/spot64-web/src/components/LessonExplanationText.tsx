import type { ComponentProps } from 'react';
import type { LessonExplanationRead, LessonSpec } from '../api/types';
import { ExplanationSentences } from './ExplanationSentences';

interface Props extends Pick<ComponentProps<typeof ExplanationSentences>, 'board' | 'selected' | 'onPreview'> {
  lesson: LessonSpec;
  evidence?: LessonExplanationRead;
  returnLabel?: string;
}

export function LessonExplanationText({ lesson, evidence, returnLabel = 'Return to lesson', ...playback }: Props) {
  const text = lesson.explanation?.text;
  if (!text) return null;
  if (lesson.source.kind !== 'player_game') return <p>{text}</p>;
  const supplied = evidence?.explanation_sentences;
  const sentences = supplied?.length ? supplied
    : [{ text, kind: 'unavailable' as const, moves: [], detail: null, origin_fen: null, squares: [], premises: [] }];
  const outcome = evidence?.explanation_outcome;
  return <>
    <ExplanationSentences {...playback} sentences={sentences} label="Lesson line" returnLabel={returnLabel} />
    {outcome?.kind === 'accepted' && <p className="meta">Written by your local model</p>}
  </>;
}
