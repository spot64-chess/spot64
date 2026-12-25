import { useId, type ComponentProps, type ReactNode } from 'react';
import type { GameReviewRead, ReviewBand } from '../api/types';
import { numberedMove } from '../labels';
import { ExplanationSentences } from './ExplanationSentences';
import { Mistake } from './Mistake';
import { mistakeName } from './provisional';

type Move = GameReviewRead['moves'][number];
type Moment = GameReviewRead['key_moments'][number];
const GRADES = { inaccuracy: 'Inaccuracy', mistake: 'Mistake', blunder: 'Blunder' } as const;

export function reviewGrade(band: ReviewBand | null | undefined) {
  return band === 'inaccuracy' || band === 'mistake' || band === 'blunder' ? GRADES[band] : undefined;
}

interface Entry { move: Move; band?: ReviewBand | null; provisional?: boolean }
interface Props extends Pick<ComponentProps<typeof ExplanationSentences>, 'board' | 'selected' | 'onPreview'> {
  entries: readonly Entry[];
  move: Move | undefined;
  band?: ReviewBand | null;
  moment: Moment | undefined;
  good: GameReviewRead['good_moments'][number] | undefined;
  pending: boolean;
  complete: boolean;
  action?: ReactNode;
  detail?: ReactNode;
  onSelect: (ply: number) => void;
}

const sentences = new Intl.Segmenter('en', { granularity: 'sentence' });

export function ReviewMistakes({ entries, move, band, moment, good, pending, complete, action, detail, onSelect, ...playback }: Props) {
  const name = useId();
  const first = moment?.explanation_sentences[0];
  const text = moment?.lesson.explanation?.text;
  const firstText = text && sentences.segment(text)[Symbol.iterator]().next().value?.segment.trim();
  const best = moment?.lesson.interaction.accepted_moves[0];
  return <section className="review-mistakes" aria-label="Your mistakes">
    <h3>Your mistakes</h3>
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
      </fieldset> : <p>{pending ? 'Checking your moves…' : complete ? 'No mistakes to explain.' : 'Analyse the game to see your mistakes.'}</p>}
    </div>
    {(detail || (move && (moment || good || reviewGrade(band)))) && <div className="review-mistakes__detail">
      {detail ?? (move && (good ? <div className="mistake"><h4>{numberedMove(move.source_fen, move.san)} <span>Good move</span></h4><p>{good.explanation}</p></div>
        : <Mistake move={mistakeName(numberedMove(move.source_fen, move.san), moment?.provisional ?? false)} grade={reviewGrade(band)}
          sentence={first ? <ExplanationSentences {...playback} sentences={[first]} label="Lesson line" returnLabel="Return to game" /> : firstText ? <p>{firstText}</p> : null}
          betterMove={best ? numberedMove(move.source_fen, best.san) : undefined} action={action} />))}
    </div>}
  </section>;
}
