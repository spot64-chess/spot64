import { useId, type ReactNode } from 'react';
import type { GameReviewRead, ReviewBand } from '../api/types';
import { numberedMove, reviewGrade } from '../labels';
import { LoadingLine } from './Primitives';
import { mistakeName } from './provisional';

type Move = GameReviewRead['moves'][number];
type Moment = GameReviewRead['key_moments'][number];

interface Entry { move: Move; band?: ReviewBand | null; provisional?: boolean }
interface Props {
  entries: readonly Entry[];
  move: Move | undefined;
  band?: ReviewBand | null;
  moment: Moment | undefined;
  good: GameReviewRead['good_moments'][number] | undefined;
  pending: boolean;
  answer?: ReactNode;
  action?: ReactNode;
  detail?: ReactNode;
  onSelect: (ply: number) => void;
}

export function ReviewMistakes({ entries, move, band, moment, good, pending, answer, action, detail, onSelect }: Props) {
  const name = useId();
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
      </fieldset> : <LoadingLine>Checking your moves…</LoadingLine>}
    </div></>}
    {opened && <div className="review-mistakes__detail">
      {detail ?? (move && <div className="review-detail">
        <div className="review-retry__head">
          <h4>{mistakeName(numberedMove(move.source_fen, move.san), moment?.provisional ?? false)} <span>{good ? 'Good move' : reviewGrade(band)}</span></h4>
          {action}
        </div>
        {answer}
        {good && <p>{good.explanation}</p>}
      </div>)}
    </div>}
  </section>;
}
