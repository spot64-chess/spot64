import { getStoredPlayerId } from '../api/client';
import { ANNOTATION_SYMBOLS, annotateMove, commitAnalysisMoves, createAnalysisTree, type AnalysisTree, type AnnotationSymbol } from './analysisTree';

/**
 * The Analysis Board's moves for this browser tab. Session storage keeps them across page
 * changes and reloads, and drops them when the tab closes; Reset progress clears them too.
 * Nothing leaves the browser.
 */
export const ANALYSIS_STORAGE_KEY = 'spot64-analysis-board';

interface StoredMove { parent: number; uci: string; symbol?: string; comment?: string }
interface StoredAnalysis { version: 1; player: string | null; fen: string; moves: StoredMove[]; selected: number }

export function saveAnalysis(tree: AnalysisTree, selected: number): void {
  const stored: StoredAnalysis = {
    version: 1,
    player: getStoredPlayerId(),
    fen: tree.nodes[0].fen,
    moves: tree.nodes.slice(1).map(node => ({ parent: node.parent!, uci: node.uci!, symbol: node.symbol, comment: node.comment })),
    selected,
  };
  try {
    sessionStorage.setItem(ANALYSIS_STORAGE_KEY, JSON.stringify(stored));
  } catch { /* Refused or full storage: the board still works, it just starts afresh next time. */ }
}

export function clearStoredAnalysis(): void {
  try {
    sessionStorage.removeItem(ANALYSIS_STORAGE_KEY);
  } catch { /* Refused storage holds nothing to clear. */ }
}

const symbols = new Set<string>(ANNOTATION_SYMBOLS.map(([symbol]) => symbol));

/** Rebuild the stored tree by replaying every move; anything that does not replay is dropped whole. */
export function loadAnalysis(): { tree: AnalysisTree; selected: number } | null {
  let text: string | null;
  try {
    text = sessionStorage.getItem(ANALYSIS_STORAGE_KEY);
  } catch { return null; }
  if (text === null) return null;
  try {
    const stored = JSON.parse(text) as Partial<StoredAnalysis>;
    if (stored.version !== 1 || stored.player !== getStoredPlayerId() || typeof stored.fen !== 'string' || !Array.isArray(stored.moves)
      || !Number.isInteger(stored.selected)) throw new Error('Unreadable analysis');
    let tree = createAnalysisTree(stored.fen);
    stored.moves.forEach((move: StoredMove, index) => {
      if (!Number.isInteger(move.parent) || move.parent < 0 || move.parent > index || typeof move.uci !== 'string'
        || (move.symbol !== undefined && !symbols.has(move.symbol))
        || (move.comment !== undefined && typeof move.comment !== 'string')) throw new Error('Unreadable move');
      const next = commitAnalysisMoves(tree, move.parent, [move.uci]);
      if (next.selected !== index + 1) throw new Error('Repeated move');
      tree = move.symbol === undefined && move.comment === undefined ? next.tree
        : annotateMove(next.tree, next.selected, { symbol: move.symbol as AnnotationSymbol | undefined, comment: move.comment });
    });
    if (stored.selected! < 0 || stored.selected! >= tree.nodes.length) throw new Error('Unreadable selection');
    return { tree, selected: stored.selected! };
  } catch {
    clearStoredAnalysis();
    return null;
  }
}
