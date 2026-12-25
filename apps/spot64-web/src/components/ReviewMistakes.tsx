import { useId, type ComponentProps, type ReactNode } from 'react';
import type { GameReviewRead, ReviewBand } from '../api/types';
import { numberedMove, reviewGrade } from '../labels';
import { ExplanationSentences } from './ExplanationSentences';
import { Mistake } from './Mistake';
import { mistakeName } from './provisional';

type Move = GameReviewRead['moves'][number];
type Moment = GameReviewRead['key_moments'][number];

interface Entry { move: Move; band?: ReviewBand | null; provisional?: boolean }
interface Props extends Pick<ComponentProps<typeof ExplanationSentences>, 'board' | 'selected' | 'onPreview'> {
  entries: readonly Entry[];
  move: Move | undefined;
  band?: ReviewBand | null;
  moment: Moment | undefined;
  good: GameReviewRead['good_moments'][number] | undefined;
  pending: boolean;
  action?: ReactNode;
  detail?: ReactNode;
  onSelect: (ply: number) => void;
}

const sentences = new Intl.Segmenter('en', { granularity: 'sentence' });

export function ReviewMistakes({ entries, move, band, moment, good, pending, action, detail, onSelect, ...playback }: Props) {
  const name = useId();
  const first = moment?.explanation_sentences[0];
  const text = moment?.lesson.explanation?.text;
  const firstText = text && sentences.segment(text)[Symbol.iterator]().next().value?.segment.trim();
  const best = moment?.lesson.interaction.accepted_moves[0];
  const listed = entries.length > 0 || pending;
  const opened = detail || (move && (moment || good || reviewGrade(band)));
  if (!listed && !opened) return null;
  return <section className="review-mistakes" aria-label={listed ? 'Your mistakes' : 'This move'}>
    {listed && <><h3>Your mistakes</h3>
    <div className="review-mistakes__choices">
      {entries.length ? <fieldset>
        <legend className="visually-hidden">Choose a mistake</legend>
        {entries.map(entry => {
          const label = mistakeName(numberedMove(entry.move.source_fen, entry.move.san), entry.provisional ?? false);
          const grade = reviewGrade(entry.band);
          return <label key={entry.move.ply} data-testid={`review-key-moment-${entry.move.ply}`}>
            <input type="radio" name={name} aria-label={grade ? `${label}, ${grade}` : label}
              checked={entry.move.ply === move?.ply} onChange={() => onSelect(entry.move.ply)} />
            <span>{label}</span>
          </label>;
        })}
      </fieldset> : <p>Checking your moves…</p>}
    </div></>}
    {opened && <div className="review-mistakes__detail">
      {detail ?? (move && (good ? <div className="mistake"><h4>{numberedMove(move.source_fen, move.san)} <span>Good move</span></h4><p>{good.explanation}</p></div>
        : <Mistake move={mistakeName(numberedMove(move.source_fen, move.san), moment?.provisional ?? false)} grade={reviewGrade(band)}
          sentence={first ? <ExplanationSentences {...playback} sentences={[first]} label="Lesson line" returnLabel="Return to game" /> : firstText ? <p>{firstText}</p> : null}
          betterMove={best ? numberedMove(move.source_fen, best.san) : undefined} action={action} />))}
    </div>}
  </section>;
}
