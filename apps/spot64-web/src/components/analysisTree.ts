import { Chess } from 'chess.js';

export interface AnalysisNode {
  id: number;
  parent: number | null;
  fen: string;
  uci: string | null;
  san: string | null;
  children: number[];
  /** Annotation symbol of the move. */
  symbol?: AnnotationSymbol;
  comment?: string;
}

/** The PGN annotation glyph number of each symbol. */
const SYMBOL_CODES = { '!!': 3, '!': 1, '!?': 5, '?!': 6, '?': 2, '??': 4 } as const;
export type AnnotationSymbol = keyof typeof SYMBOL_CODES;
export const ANNOTATION_SYMBOLS: [AnnotationSymbol, string][] = [
  ['!!', 'Brilliant move'], ['!', 'Good move'], ['!?', 'Interesting move'],
  ['?!', 'Doubtful move'], ['?', 'Mistake'], ['??', 'Blunder'],
];

export interface AnalysisTree {
  nodes: AnalysisNode[];
}

function playUci(chess: Chess, uci: string) {
  return chess.move({ from: uci.slice(0, 2), to: uci.slice(2, 4), promotion: uci.slice(4) || undefined });
}

export function createAnalysisTree(fen?: string): AnalysisTree {
  return { nodes: [{ id: 0, parent: null, fen: new Chess(fen).fen(), uci: null, san: null, children: [] }] };
}

/** Validate the complete prefix before changing the tree; existing child moves are reused. */
export function commitAnalysisMoves(tree: AnalysisTree, from: number, moves: string[]): { tree: AnalysisTree; selected: number } {
  const chess = new Chess(tree.nodes[from].fen);
  const played = moves.map(uci => playUci(chess, uci));
  const nodes = tree.nodes.slice();
  let selected = from;
  for (const move of played) {
    const uci = `${move.from}${move.to}${move.promotion ?? ''}`;
    const parent = nodes[selected];
    const existing = parent.children.find(id => nodes[id].uci === uci);
    if (existing !== undefined) selected = existing;
    else {
      const id = nodes.length;
      nodes[selected] = { ...parent, children: [...parent.children, id] };
      nodes.push({ id, parent: selected, fen: move.after, uci, san: move.san, children: [] });
      selected = id;
    }
  }
  return { tree: { nodes }, selected };
}

export function analysisPath(tree: AnalysisTree, selected: number): number[] {
  const path: number[] = [];
  let node = tree.nodes[selected];
  while (node.parent !== null) {
    path.push(node.id);
    node = tree.nodes[node.parent];
  }
  return [0, ...path.reverse()];
}

/** Replay follows the selected branch, then its retained first continuation. */
export function analysisReplay(tree: AnalysisTree, selected: number): { path: number[]; pgn: string; selectedPly: number; fen: string } {
  const path = analysisPath(tree, selected);
  const selectedPly = path.length - 1;
  let node = tree.nodes[selected];
  while (node.children.length) {
    node = tree.nodes[node.children[0]];
    path.push(node.id);
  }
  const chess = new Chess(tree.nodes[0].fen);
  path.slice(1).forEach(id => playUci(chess, tree.nodes[id].uci!));
  return { path, pgn: chess.pgn(), selectedPly, fen: tree.nodes[selected].fen };
}

export function analysisMoveLabel(tree: AnalysisTree, id: number): string {
  const node = tree.nodes[id];
  if (node.parent === null) return 'Initial position';
  const before = tree.nodes[node.parent].fen.split(' ');
  return `${before[5]}${before[1] === 'w' ? '.' : '...'} ${node.san}`;
}

export function analysisEntries(tree: AnalysisTree): { id: number; depth: number }[] {
  const entries: { id: number; depth: number }[] = [];
  const visit = (id: number, depth: number) => {
    entries.push({ id, depth });
    tree.nodes[id].children.forEach((child, index) => visit(child, depth + (index === 0 ? 0 : 1)));
  };
  visit(0, 0);
  return entries;
}

export type NavigableLine = { nodes: readonly Pick<AnalysisNode, 'parent' | 'children'>[] };

/** The last move of the line that starts here: first continuations to the end. */
export function analysisLineEnd(tree: NavigableLine, id: number): number {
  let end = id;
  while (tree.nodes[end].children.length) end = tree.nodes[end].children[0];
  return end;
}

/** The first move of the innermost variation that holds this move, or null on the main line. */
function variationStart(tree: NavigableLine, id: number): number | null {
  for (let at = id; tree.nodes[at].parent !== null; at = tree.nodes[at].parent!) {
    if (tree.nodes[tree.nodes[at].parent!].children[0] !== at) return at;
  }
  return null;
}

/** The move after `id` (or that replaces it): the next alternative, then the first variation that follows. */
export function enterVariation(tree: NavigableLine, id: number): number | null {
  const node = tree.nodes[id];
  if (node.parent !== null) {
    const alternatives = tree.nodes[node.parent].children;
    const next = alternatives[alternatives.indexOf(id) + 1];
    if (next !== undefined) return next;
  }
  return node.children[1] ?? null;
}

/** Back out: the alternative before this one, or the move that this variation replaces. */
export function leaveVariation(tree: NavigableLine, id: number): number | null {
  const start = variationStart(tree, id);
  if (start === null) return null;
  const alternatives = tree.nodes[tree.nodes[start].parent!].children;
  return start === id ? alternatives[alternatives.indexOf(id) - 1] : alternatives[0];
}

function replaceNode(tree: AnalysisTree, id: number, change: Partial<AnalysisNode>): AnalysisTree {
  return { nodes: tree.nodes.map(node => node.id === id ? { ...node, ...change } : node) };
}

export function annotateMove(tree: AnalysisTree, id: number, change: Pick<AnalysisNode, 'symbol' | 'comment'>): AnalysisTree {
  return replaceNode(tree, id, change);
}

/** Make the variation that holds this move the main continuation. */
export function promoteVariation(tree: AnalysisTree, id: number): AnalysisTree {
  const start = variationStart(tree, id);
  if (start === null) return tree;
  const parent = tree.nodes[start].parent!;
  return replaceNode(tree, parent, { children: [start, ...tree.nodes[parent].children.filter(child => child !== start)] });
}

/** Cut this move and everything after it. Ids stay stable, so the cut nodes are only detached. */
export function deleteMove(tree: AnalysisTree, id: number): { tree: AnalysisTree; selected: number } {
  const { parent } = tree.nodes[id];
  if (parent === null) return { tree, selected: id };
  return { tree: replaceNode(tree, parent, { children: tree.nodes[parent].children.filter(child => child !== id) }), selected: parent };
}

function pgnMove(tree: AnalysisTree, id: number): string {
  const { symbol, comment } = tree.nodes[id];
  // A PGN comment ends at the first closing brace and cannot hold one.
  const text = comment?.replace(/[{}]/g, '').replace(/\s+/g, ' ').trim();
  return [analysisMoveLabel(tree, id), symbol && `$${SYMBOL_CODES[symbol]}`, text && `{${text}}`].filter(Boolean).join(' ');
}

export function exportAnalysisPgn(tree: AnalysisTree): string {
  const continuation = (id: number): string => {
    const [main, ...sides] = tree.nodes[id].children;
    if (main === undefined) return '';
    return [pgnMove(tree, main), ...sides.map(side => `(${[pgnMove(tree, side), continuation(side)].filter(Boolean).join(' ')})`), continuation(main)]
      .filter(Boolean).join(' ');
  };
  let last = tree.nodes[0];
  const final = new Chess(last.fen);
  while (last.children.length) {
    last = tree.nodes[last.children[0]];
    playUci(final, last.uci!);
  }
  const result = final.isCheckmate() ? final.turn() === 'w' ? '0-1' : '1-0' : final.isDraw() ? '1/2-1/2' : '*';
  const fen = tree.nodes[0].fen;
  const headers = [`[Result "${result}"]`];
  if (fen !== new Chess().fen()) headers.push('[SetUp "1"]', `[FEN "${fen}"]`);
  return `${headers.join('\n')}\n\n${[continuation(0), result].filter(Boolean).join(' ')}\n`;
}
