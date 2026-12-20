import { Fragment, useId, useRef, useState, type RefObject } from 'react';
import type { SentenceEvidence, Visualization } from '../api/types';
import { LinePlayback } from './LinePlayback';
import { Button } from './Primitives';
import './ExplanationSentences.css';

interface Props {
  sentences: SentenceEvidence[];
  selected?: SentenceEvidence;
  label: string;
  returnLabel: string;
  board?: RefObject<HTMLElement | null>;
  onPreview: (moves: string[] | null, sentence?: SentenceEvidence, marks?: Visualization[]) => void;
}

const noMoves: string[] = [];
const sameMoves = (a: string[], b: string[]) => a.length === b.length && a.every((move, index) => move === b[index]);

function EvidenceDisclosure({ sentence, textId, open, label, returnLabel, board, onPreview }: Pick<Props, 'label' | 'returnLabel' | 'board' | 'onPreview'> & {
  sentence: SentenceEvidence;
  textId: string;
  open: boolean;
}) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const close = () => onPreview(null);
  const returnToText = () => { close(); button.current?.focus(); };
  // A sentence chosen from offered wording lists every piece of evidence it rests on.
  // The one that replays the sentence's own moves is shown first, as the sentence.
  const premises = sentence.premises;
  const own = Math.max(0, premises.findIndex(premise => sameMoves(premise.moves, sentence.moves)));
  const [active, setActive] = useState(own);
  const shownAt = (index: number) => index === own ? sentence : premises[index];
  const shown = shownAt(active);
  // A fact shows the position it describes, with the squares it names marked.
  const marksAt = (index: number): Visualization[] => {
    const evidence = shownAt(index);
    return evidence.squares.map(square =>
      ({ command: 'highlight_square', square, description: evidence.detail ?? evidence.text }));
  };
  const show = (index: number) => {
    setActive(index);
    if (shownAt(index).kind === 'fact') onPreview(noMoves, sentence, marksAt(index));
    else onPreview(noMoves, sentence);
  };
  return <>
    {' '}<Button ref={button} className="sentence-evidence__button" aria-expanded={open} aria-controls={id} aria-describedby={textId}
      onClick={() => open ? close() : show(own)}>
      {open ? 'Hide evidence' : 'Show evidence'}
    </Button>
    <div id={id} className="sentence-evidence__detail" hidden={!open}>
      {open && premises.length > 0 &&
        <ul className="sentence-evidence__premises" aria-label="Evidence behind this sentence">
          {premises.map((premise, index) => <li key={index}>
            <Button aria-pressed={index === active} onClick={() => show(index)}>{premise.text}</Button>
          </li>)}
        </ul>}
      {open && shown.kind === 'line' && <>
        {shown.detail && <p>{shown.detail}</p>}
        <LinePlayback key={active} fen={shown.origin_fen!} moves={shown.moves} label={label} board={board}
          active initialStep={0} keepPlaceOnOpen stepOnlyWhenReducedMotion
          onFrame={frame => onPreview(frame.moves, sentence, frame.marks)} onStop={close}
          returnControl={{ label: returnLabel, onReturn: returnToText }} />
      </>}
      {open && shown.kind === 'fact' && <>
        {shown !== sentence && shown.detail !== shown.text && <p>{shown.detail}</p>}
        <p role="status">{shown.squares.length
          ? `The position is shown with ${shown.squares.join(', ')} marked.` : 'The position is shown.'}</p>
        <Button onClick={returnToText}>{returnLabel}</Button>
      </>}
    </div>
  </>;
}

/** The server, not the notation in a sentence, chooses whether and what to replay. */
export function ExplanationSentences({ sentences, selected, label, returnLabel, board, onPreview }: Props) {
  const id = useId();
  return <div className="sentence-evidence">
    {sentences.map((sentence, index) => <Fragment key={index}>
      {index > 0 ? ' ' : null}<span id={`${id}-${index}`} className="sentence-evidence__text">{sentence.text}</span>
      {sentence.kind === 'fact' && sentence.detail !== sentence.text &&
        <div className="sentence-evidence__detail"><p>{sentence.detail}</p></div>}
      {(sentence.kind === 'line' || sentence.kind === 'fact') && sentence.origin_fen &&
        <EvidenceDisclosure sentence={sentence} textId={`${id}-${index}`} open={selected === sentence}
          label={label} returnLabel={returnLabel} board={board} onPreview={onPreview} />}
      {sentence.kind === 'advice' && <>{' '}<span className="sentence-evidence__note">Advice</span></>}
      {sentence.kind === 'unavailable' && <>{' '}<span className="sentence-evidence__note">Evidence unavailable</span></>}
    </Fragment>)}
  </div>;
}
