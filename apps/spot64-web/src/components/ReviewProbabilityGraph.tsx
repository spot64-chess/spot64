import type { AnalysisProgress, GameReviewRead } from '../api/types';
import { EvaluationGraph } from './EvaluationGraph';

interface Props {
  review: GameReviewRead;
  completed: boolean;
  liveMoves: ReadonlyMap<number, AnalysisProgress['moves'][number]> | null;
  initialLiveProbability?: number | null;
  selectedPly: number;
  onSelectedPlyChange: (ply: number) => void;
}

export function ReviewProbabilityGraph({ review, completed, liveMoves, initialLiveProbability, selectedPly, onSelectedPlyChange }: Props) {
  const moments = completed ? new Set(review.key_moments.map(moment => moment.ply)) : null;
  return <EvaluationGraph title="White win probability" testId="review-graph-ply" selected={selectedPly} onSelect={onSelectedPlyChange} points={[
    { id: 0, probability: completed ? review.initial_white_probability : initialLiveProbability ?? null, label: 'Initial position' },
    ...review.moves.map(move => {
      const verdict = completed ? move : liveMoves?.get(move.ply);
      return {
        id: move.ply, probability: verdict?.white_probability ?? null, band: move.is_owner_move ? verdict?.band : null, moment: moments?.has(move.ply),
        label: `${move.source_fen.split(' ')[5]}${move.mover === 'white' ? '.' : '...'} ${move.san}`,
      };
    }),
  ]} />;
}
