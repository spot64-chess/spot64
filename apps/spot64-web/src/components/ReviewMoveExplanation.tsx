import { useState, type ReactNode, type RefObject } from 'react';
import { ApiClient } from '../api/client';
import type { GameMoveReviewRead, ReviewBranchRead, ReviewComparisonRead, SentenceEvidence, Visualization } from '../api/types';
import { ExplanationSentences } from './ExplanationSentences';
import { errorNotice } from './ErrorNotice';
import { LinePlayback } from './LinePlayback';
import { Button, LoadingLine } from './Primitives';

interface Props {
  gameId: string;
  move: GameMoveReviewRead;
  preview: string[] | null;
  pinnedSentence?: SentenceEvidence;
  /** `marks` point at what an example's move does, such as the piece it now defends. */
  onPreview: (moves: string[] | null, marks?: Visualization[], sentence?: SentenceEvidence) => void;
  /** The review board the examples drive. */
  board?: RefObject<HTMLElement | null>;
}

// One moves array per branch, so a render does not rebuild the example and restart its timer.
const branchMoves = new WeakMap<ReviewBranchRead, string[]>();
function movesOf(line: ReviewBranchRead): string[] {
  let moves = branchMoves.get(line);
  if (!moves) { moves = line.moves.map(step => step.uci); branchMoves.set(line, moves); }
  return moves;
}

export function ReviewMoveExplanation({ gameId, move, preview, pinnedSentence, onPreview, board }: Props) {
  const [result, setResult] = useState<ReviewComparisonRead | null>();
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<ReactNode>(null);
  // The branch whose example the board shows; a move button or "Return to game" takes the board back.
  const [playing, setPlaying] = useState<string | null>(null);
  const show = (moves: string[] | null) => { setPlaying(null); onPreview(moves); };
  const explain = async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await ApiClient.explainReviewMove(gameId, move.ply);
      setResult(data?.source_fen === move.source_fen && data.played.moves[0]?.uci === move.move_uci ? data : null);
    } catch (caught) {
      setError(errorNotice(caught, 'explain this move'));
    } finally { setLoading(false); }
  };

  const number = Number(move.source_fen.split(' ')[5]);
  const black = move.mover === 'black';
  const branch = (title: string, line: ReviewBranchRead) => <div role="group" aria-label={title}>
    <h4>{title} · {number}{black ? '…' : '.'} {line.moves[0].san}</h4>
    <ExplanationSentences sentences={line.sentences!} selected={pinnedSentence}
      label={`Evidence: ${title}`} returnLabel="Return to game" board={board}
      onPreview={(moves, evidence, marks) => { setPlaying(null); onPreview(moves, marks, evidence); }} />
    <LinePlayback fen={move.source_fen} moves={movesOf(line)} explanation={line.explanation} label={title} board={board}
      active={!pinnedSentence && playing === title && preview !== null}
      onFrame={frame => { setPlaying(title); onPreview(frame.moves, frame.marks); }}
      onStop={() => { if (playing === title) show(null); }} />
    <details><summary>Show moves on the board</summary>
      <div className="review-explanation__moves">
        {line.moves.map((item, index) => {
          const half = index + Number(black);
          const label = `${number + Math.floor(half / 2)}${half % 2 ? '…' : '.'} ${item.san}`;
          const prefix = line.moves.slice(0, index + 1).map(step => step.uci);
          return <Button key={index} aria-label={`Show ${label}`} aria-pressed={!pinnedSentence && preview?.length === prefix.length && prefix.every((uci, i) => uci === preview[i])}
            onClick={() => show(prefix)}>{label}</Button>;
        })}
      </div>
    </details>
  </div>;

  return <section className="review-explanation" aria-label="Move explanation">
    {result === undefined && !loading && <Button onClick={() => { void explain(); }}>Explain my move</Button>}
    {loading && <LoadingLine>Explaining your move…</LoadingLine>}
    {error}
    {result === null && <p>No saved line is available to explain this move.</p>}
    {result && <>
      {result.played.moves.length > 1 && <p>After your move, the line shows how the engine would continue.</p>}
      {branch(result.preferred ? 'You played' : 'You played the engine’s choice', result.played)}
      {result.preferred && branch('The engine preferred', result.preferred)}
      <div className="review-explanation__moves">
        <Button aria-pressed={!pinnedSentence && preview?.length === 0} onClick={() => show([])}>Before your move</Button>
        {preview && !pinnedSentence && <Button onClick={() => show(null)}>Return to game</Button>}
      </div>
    </>}
  </section>;
}
