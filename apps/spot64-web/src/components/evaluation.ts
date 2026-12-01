import { Chess } from 'chess.js';
import type { PositionAnalysisLine } from '../api/types';

export type EngineLine = PositionAnalysisLine;

export function evaluationLabel(line: PositionAnalysisLine): string {
  if (line.mate !== null) return `${line.mate < 0 ? '−' : '+'}M${Math.abs(line.mate)}`;
  if (line.score_cp === null) return 'Unscored';
  const score = line.score_cp / 100;
  return `${score >= 0 ? '+' : ''}${score.toFixed(2)}`;
}

/**
 * The engine's verdict on its first line in plain words, for players who do not read scores.
 * Score bands in pawns from White's side: under 0.5 about equal, under 1.5 slightly better,
 * under 3 better, then winning.
 */
export function evaluationVerdict(line: PositionAnalysisLine): string | null {
  if (line.mate !== null) {
    if (line.mate === 0) return null;
    return `${line.mate > 0 ? 'White' : 'Black'} can force mate in ${Math.abs(line.mate)}.`;
  }
  if (line.score_cp === null) return null;
  const size = Math.abs(line.score_cp);
  if (size < 50) return `The position is about equal (${evaluationLabel(line)}).`;
  const side = line.score_cp > 0 ? 'White' : 'Black';
  return `${side} ${size < 150 ? 'is slightly better' : size < 300 ? 'is better' : 'is winning'} (${evaluationLabel(line)}).`;
}

/** White's share of the evaluation bar, on the curve the server's reviews use (learning/tolerance.py). */
export function lineProbability(line: PositionAnalysisLine): number | null {
  if (line.mate !== null) return line.mate > 0 ? 1 : 0;
  return line.score_cp === null ? null : 1 / (1 + Math.exp(-0.00368208 * line.score_cp));
}

/** The result of an ended position for White, or null while the game goes on. */
export function finishedProbability(fen: string): number | null {
  const game = new Chess(fen);
  if (game.isCheckmate()) return game.turn() === 'w' ? 0 : 1;
  return game.isStalemate() || game.isInsufficientMaterial() ? 0.5 : null;
}
