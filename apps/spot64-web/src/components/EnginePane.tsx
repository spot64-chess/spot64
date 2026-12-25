import { useId, useRef, useState, type KeyboardEvent, type RefObject } from 'react';
import { Chess } from 'chess.js';
import type { PositionExplanationClaim, SentenceEvidence, Visualization } from '../api/types';
import type { Engine } from './useEngine';
import { evaluationLabel } from './evaluation';
import { LinePlayback } from './LinePlayback';
import { ExplanationSentences } from './ExplanationSentences';
import { Button, LoadingLine } from './Primitives';
import { San } from './San';
import './EnginePane.css';

interface Props {
  engine: Engine;
  /** The position the lines start from: it numbers their moves. */
  fen: string;
  onPlay: (moves: string[]) => void;
  /** The claim retained by the board while a move is temporarily previewed. */
  selectedClaim?: PositionExplanationClaim;
  /** `marks` point at what an example's move does, such as the piece it now defends. */
  onPreview: (moves: string[] | null, claim?: PositionExplanationClaim, marks?: Visualization[], sentence?: SentenceEvidence) => void;
  pinnedSentence?: SentenceEvidence;
  /** The board the examples drive. */
  board?: RefObject<HTMLElement | null>;
}

const engineLineId = (index: number) => `line-${index + 1}`;

const explanationSources = {
  template: 'Template explanation from the engine lines.',
  narrator: 'Your model chose the wording. Spot64 supplied the facts from the engine lines and board.',
  mixed: 'Your model chose some wording. Other lines use the built-in wording. Spot64 supplied the facts from the engine lines and board.',
};

/** "12." before a White move, and "12…" when a line opens with Black. */
function moveNumber(fen: string, index: number): string | null {
  const fields = fen.split(' ');
  const black = fields[1] === 'b';
  const half = index + (black ? 1 : 0);
  if (half % 2 === 1 && index > 0) return null;
  return `${Number(fields[5]) + Math.floor(half / 2)}${half % 2 === 1 ? '…' : '.'}`;
}

/** What an ended position is, for the pane that has no line to show. */
function endedText(fen: string): string {
  const game = new Chess(fen);
  if (game.isCheckmate()) return `Checkmate. ${game.turn() === 'w' ? 'Black' : 'White'} wins.`;
  if (game.isStalemate()) return 'Stalemate. The game is a draw.';
  if (game.isInsufficientMaterial()) return 'Draw. Neither side has enough pieces to mate.';
  return 'The game has ended.';
}

/** A line is one Tab stop: the arrow keys, Home and End move along its moves. */
function moveAlong(event: KeyboardEvent<HTMLElement>) {
  const buttons = [...event.currentTarget.querySelectorAll<HTMLButtonElement>('button')];
  const at = buttons.indexOf(document.activeElement as HTMLButtonElement);
  if (at < 0) return;
  const next = event.key === 'ArrowRight' ? Math.min(at + 1, buttons.length - 1) : event.key === 'ArrowLeft' ? Math.max(at - 1, 0)
    : event.key === 'Home' ? 0 : event.key === 'End' ? buttons.length - 1 : null;
  if (next === null) return;
  // The keys move along the line here, not through the game.
  event.preventDefault();
  buttons[next].focus();
}

/** One row per line: the score, then the moves. A row opens to show a long line. */
export function EnginePane({ engine, fen, onPlay, onPreview, selectedClaim, pinnedSentence, board }: Props) {
  const { evaluation, explanation } = engine;
  const [hovered, setHovered] = useState<PositionExplanationClaim | null>(null);
  const [opened, setOpened] = useState<{ of: unknown; lines: number[] } | null>(null);
  // The move of each line that takes the Tab stop: the one last focused, or the first.
  const [stops, setStops] = useState<{ of: unknown; moves: Record<number, number> } | null>(null);
  const lines = evaluation.state === 'ready' ? evaluation.lines : [];
  const open = opened?.of === fen ? opened.lines : [];
  const lineStops = stops?.of === lines ? stops.moves : {};
  const keysHint = useId();
  const claims = explanation.state === 'ready' ? explanation.result.claims : [];
  // A highlight belongs to the explanation it was made in.
  const selected = claims.find(claim => claim === selectedClaim);
  // Opening a long row can put another claim under a stationary pointer.
  const highlight = selected ?? claims.find(claim => claim === hovered);
  // The step an example of the selected claim shows: leaving the lines returns to it, not to the claim's end.
  const example = useRef<{ claim: PositionExplanationClaim; moves: string[]; marks: Visualization[] } | null>(null);
  const restorePreview = () => {
    if (pinnedSentence) return;
    const shown = example.current?.claim === selected ? example.current : null;
    if (shown) onPreview(shown.moves, selected, shown.marks);
    else onPreview(selected?.moves ?? null, selected);
  };
  const citedMoves = selected && pinnedSentence ? pinnedSentence.moves : highlight?.moves;
  const cites = (index: number, move: number) =>
    highlight?.line_id === engineLineId(index) && move < (citedMoves?.length ?? 0);
  const result = explanation.state === 'ready' ? explanation.result : null;
  const depth = lines[0]?.depth;
  const on = evaluation.state !== 'off';

  return <section className="analysis-engine on-wood felt" data-testid="multipv-lines" aria-label="Engine evaluation" aria-busy={evaluation.state === 'loading'}>
    <header className="analysis-engine__header">
      <h3>Engine<span className="visually-hidden"> evaluation</span></h3>
      <p className="meta">{depth ? `Depth ${depth}` : evaluation.state === 'loading' ? 'Thinking…' : ''}</p>
      {lines.length > 0 && <Button onClick={() => { onPreview(null); void engine.explain(); }} disabled={explanation.state === 'loading'}>
        {explanation.state === 'ready' ? 'Explain lines again' : 'Explain lines'}
      </Button>}
      <button type="button" className="engine-switch" role="switch" aria-checked={on} aria-label="Engine" onClick={() => { onPreview(null); engine.toggle(); }} />
    </header>
    <p className="visually-hidden">White perspective: positive favours White; negative favours Black. M means mate.</p>
    <p id={keysHint} className="visually-hidden">The left and right arrow keys move along a line.</p>
    <div className="analysis-engine__body">
      {evaluation.state === 'off' && <p className="visually-hidden">The engine is off.</p>}
      {evaluation.state === 'loading' && <p role="status" className="analysis-engine__note">{evaluation.waiting
        ? 'Waiting for the engine to finish the previous position…'
        : 'Analysing current position… You can keep moving.'}</p>}
      {evaluation.state === 'error' && <div className="analysis-engine__error">
        <p role="alert">{evaluation.busy ? 'The engine is still busy or unavailable. ' : ''}{evaluation.message}</p>
        {evaluation.retryable && <Button onClick={engine.retry}>Retry</Button>}
      </div>}
      {evaluation.state === 'ready' && (lines.length ? <ol className="analysis-engine-lines" onMouseLeave={restorePreview}>
        {lines.map((line, index) => <li key={index}
          data-highlighted={highlight?.line_id === engineLineId(index) ? 'true' : undefined}
          data-open={open.includes(index) ? 'true' : undefined}>
          <strong data-leads={(line.mate ?? line.score_cp ?? 0) < 0 ? 'black' : 'white'}
            aria-label={`Line ${index + 1} evaluation ${evaluationLabel(line)}`}>{evaluationLabel(line)}</strong>
          <div className="engine-line" role="group" aria-label={`Engine line ${index + 1}`} aria-describedby={keysHint} onKeyDown={moveAlong}>
            {line.moves.map((move, moveIndex) => {
              const prefix = () => line.moves.slice(0, moveIndex + 1).map(item => item.uci);
              const number = moveNumber(fen, moveIndex);
              return <span key={moveIndex} className="engine-line__move">
                {number && <span className="engine-line__number" aria-hidden="true">{number}</span>}
                <Button className={cites(index, moveIndex) ? 'analysis-line-move--cited' : ''}
                  data-cited={cites(index, moveIndex) ? 'true' : undefined}
                  aria-label={`Play line ${index + 1} through ${moveIndex + 1}: ${move.san}`}
                  tabIndex={moveIndex === (lineStops[index] ?? 0) ? 0 : -1}
                  onMouseEnter={() => { if (!pinnedSentence) onPreview(prefix(), selected); }}
                  onFocus={() => {
                    if (!pinnedSentence) onPreview(prefix(), selected);
                    setStops({ of: lines, moves: { ...lineStops, [index]: moveIndex } });
                  }}
                  onBlur={restorePreview}
                  onClick={() => onPlay(prefix())}><San>{move.san}</San></Button>
              </span>;
            })}
          </div>
          <button type="button" className="engine-line__open" aria-expanded={open.includes(index)} aria-label={`Show all of line ${index + 1}`}
            onMouseEnter={restorePreview}
            onClick={() => setOpened({ of: fen, lines: open.includes(index) ? open.filter(item => item !== index) : [...open, index] })} />
        </li>)}
      </ol> : <p className="analysis-engine__note">{endedText(fen)}</p>)}
      {lines.length > 0 && explanation.state !== 'idle' && <section className="analysis-line-explanation"
        data-testid="line-explanation" aria-label="Line explanation" aria-busy={explanation.state === 'loading'}>
        {explanation.state === 'loading' && <LoadingLine>Explaining the engine lines…</LoadingLine>}
        {explanation.state === 'error' && <p role="alert">{explanation.message}</p>}
        {result && <>
          <ol className="analysis-line-claims" aria-label="Explanation claims">
            {claims.map(claim => {
              const row = result.lines.findIndex(line => line.line_id === claim.line_id);
              if (row < 0) return null;
              const candidate = result.lines[row];
              const label = `Line ${candidate.rank} · ${candidate.moves[0].san}`;
              const sentence = selected === claim ? pinnedSentence : undefined;
              const claimPreview = selected === claim && !sentence;
              return <li key={claim.line_id} onMouseEnter={() => setHovered(claim)} onMouseLeave={() => setHovered(null)}>
                <div className="analysis-line-claim" data-selected={selected === claim ? 'true' : undefined}>
                  <button type="button" className="analysis-line-claim__line" aria-pressed={claimPreview}
                    aria-label={`${label}: Preview line`}
                    onFocus={() => setHovered(claim)} onBlur={() => setHovered(null)}
                    onClick={() => {
                      const next = claimPreview ? undefined : claim;
                      example.current = null;
                      onPreview(next?.moves ?? null, next);
                      if (next && claim.moves.length > 1 && !open.includes(row)) {
                        setOpened({ of: fen, lines: [...open, row] });
                      }
                    }}>{label}</button>
                  <ExplanationSentences sentences={claim.sentences} selected={sentence}
                    label={`Evidence for line ${candidate.rank}`} returnLabel="Return to position" board={board}
                    onPreview={(moves, evidence, marks) => {
                      example.current = null;
                      onPreview(moves, evidence ? claim : undefined, marks, evidence);
                      if (evidence && evidence.moves.length > 1 && !open.includes(row)) {
                        setOpened({ of: fen, lines: [...open, row] });
                      }
                    }} />
                </div>
                {claimPreview && <LinePlayback fen={fen} moves={claim.moves} explanation={claim.text} label={label} board={board}
                  active onFrame={frame => {
                    example.current = { claim, moves: frame.moves, marks: frame.marks };
                    onPreview(frame.moves, claim, frame.marks);
                  }}
                  onStop={() => { example.current = null; onPreview(claim.moves, claim); }} />}
              </li>;
            })}
          </ol>
          <p className="analysis-line-explanation__source">
            {explanationSources[result.source]}
            {' '}Select a line label to preview it.
          </p>
        </>}
      </section>}
    </div>
  </section>;
}
