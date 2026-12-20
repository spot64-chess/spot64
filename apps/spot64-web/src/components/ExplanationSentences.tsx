import { Fragment, useId, useRef, type RefObject } from 'react';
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

function EvidenceDisclosure({ sentence, textId, open, label, returnLabel, board, onPreview }: Pick<Props, 'label' | 'returnLabel' | 'board' | 'onPreview'> & {
  sentence: SentenceEvidence;
  textId: string;
  open: boolean;
}) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const close = () => onPreview(null);
  const returnToText = () => { close(); button.current?.focus(); };
  // A fact shows the position it describes, with the squares it names marked.
  const marks: Visualization[] = sentence.squares.map(square =>
    ({ command: 'highlight_square', square, description: sentence.detail ?? sentence.text }));
  return <>
    {' '}<Button ref={button} className="sentence-evidence__button" aria-expanded={open} aria-controls={id} aria-describedby={textId}
      onClick={() => open ? close() : sentence.kind === 'fact' ? onPreview(noMoves, sentence, marks) : onPreview(noMoves, sentence)}>
      {open ? 'Hide evidence' : 'Show evidence'}
    </Button>
    <div id={id} className="sentence-evidence__detail" hidden={!open}>
      {open && sentence.kind === 'line' && <>
        <p>{sentence.detail}</p>
        <LinePlayback fen={sentence.origin_fen!} moves={sentence.moves} label={label} board={board}
          active initialStep={0} keepPlaceOnOpen stepOnlyWhenReducedMotion
          onFrame={frame => onPreview(frame.moves, sentence, frame.marks)} onStop={close}
          returnControl={{ label: returnLabel, onReturn: returnToText }} />
      </>}
      {open && sentence.kind === 'fact' && <>
        <p role="status">{sentence.squares.length
          ? `The position is shown with ${sentence.squares.join(', ')} marked.` : 'The position is shown.'}</p>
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
