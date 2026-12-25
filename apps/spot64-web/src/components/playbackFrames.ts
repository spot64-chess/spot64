import { Chess, type Square } from 'chess.js';
import type { LessonSpec, Visualization } from '../api/types';

const UCI_MOVE = /^[a-h][1-8][a-h][1-8][qrbn]?$/;
const SQUARE = /(?<![a-h0-9])[a-h][1-8](?![0-9])/g;
const NAMES = { p: 'pawn', n: 'knight', b: 'bishop', r: 'rook', q: 'queen', k: 'king' } as const;

/** A relation the last move made: the moved piece now defends or attacks the piece on `square`. */
export interface PlaybackFocus { from: string; square: string; relation: 'defends' | 'attacks'; sentence: string }

/** One position of an example line. Step 0 is the position the line starts from. */
export interface PlaybackFrame {
  step: number;
  fen: string;
  /** The line's moves up to this step, in UCI. */
  moves: string[];
  san?: string;
  /** The move that led here, in UCI. */
  uci?: string;
  focus: PlaybackFocus[];
  /** Board marks for this step: the focused pieces, and the move's squares when `markMove` is set. */
  marks: Visualization[];
}

/** Squares a text names, such as "e5" in "Qd4 defends the knight on e5". */
export function namedSquares(text: string): string[] {
  return [...new Set(text.match(SQUARE) ?? [])];
}

/** Point only at squares or a legal move explicitly named by a hint. */
export function hintMarks(fen: string, text: string): Visualization[] {
  const squares = namedSquares(text);
  if (!squares.length) return [];
  const instruction = /^(?:(?:Play|Try) )?(\S+?)[.!]?$/.exec(text.trim())?.[1];
  const exact = instruction && new Chess(fen).moves({ verbose: true }).find(move => move.san === instruction);
  return exact ? [{ command: 'draw_arrow', origin: exact.from, target: exact.to, description: text }]
    : [{ command: 'highlight_square', squares, description: text }];
}

/** The marks of the last hint shown that has any: a later hint in words alone leaves the board as it was. */
export function revealedHintMarks(fen: string, hints: readonly { text: string; visualizations?: Visualization[] | null }[]): Visualization[] | undefined {
  return hints.map(hint => hint.visualizations?.length ? hint.visualizations : hintMarks(fen, hint.text)).findLast(marks => marks.length > 0);
}

/** Draw the first solution move when the explanation does not supply its own marks. */
export function lessonMarks(lesson: LessonSpec): Visualization[] | undefined {
  const marks = lesson.explanation?.visualizations;
  if (marks?.length) return marks;
  const move = lesson.interaction.solution?.[0];
  return move ? [{ command: 'draw_arrow', origin: move.slice(0, 2), target: move.slice(2, 4), description: 'Start of the solution.' }] : undefined;
}

/** True when the piece on `origin` can legally take on `target`: a pinned piece cannot. */
function canLegallyTake(position: Chess, origin: Square, target: Square): boolean {
  const probe = new Chess(position.fen());
  const piece = probe.remove(origin);
  if (!piece) return false;
  probe.remove(target);
  probe.put(piece, target);
  const king = probe.board().flat().find(item => item?.type === 'k' && item.color === piece.color);
  return !!king && !probe.isAttacked(king.square, piece.color === 'w' ? 'b' : 'w');
}

function relations(before: Chess, after: Chess, from: Square, to: Square, named: Set<string>): PlaybackFocus[] {
  const mover = after.get(to);
  if (!mover) return [];
  const found: PlaybackFocus[] = [];
  for (const piece of after.board().flat()) {
    if (!piece || piece.square === to || piece.type === 'k' || !named.has(piece.square)) continue;
    if (!after.attackers(piece.square, mover.color).includes(to)) continue;
    // Only a piece that can legally take there defends or attacks it; a pinned piece does neither.
    if (!canLegallyTake(after, to, piece.square)) continue;
    // A relation the piece already had from its origin is not news.
    if (before.attackers(piece.square, mover.color).includes(from)) continue;
    const relation = piece.color === mover.color ? 'defends' : 'attacks';
    found.push({ from: to, square: piece.square, relation,
      sentence: `The ${NAMES[mover.type]} on ${to} now ${relation} the ${NAMES[piece.type]} on ${piece.square}.` });
  }
  return found.slice(0, 2);
}

/**
 * Every position of an example line, without changing the live game.
 * The explanation's named squares choose what each step points at, so the emphasis follows the idea being taught.
 * Moves are UCI or SAN. An illegal move ends the line where it stands; a position that does not load gives no moves.
 */
export function playbackFrames(fen: string, moves: string[], explanation = '', markMove = false): PlaybackFrame[] {
  const named = new Set(namedSquares(explanation));
  const frames: PlaybackFrame[] = [{ step: 0, fen, moves: [], focus: [], marks: [] }];
  let game: Chess;
  // A position that does not load has no example to play.
  try { game = new Chess(fen); } catch { return frames; }
  for (const text of moves) {
    const before = new Chess(game.fen());
    let move;
    try {
      move = UCI_MOVE.test(text)
        ? game.move({ from: text.slice(0, 2), to: text.slice(2, 4), promotion: text.slice(4) || undefined })
        : game.move(text);
    } catch { break; }
    const uci = `${move.from}${move.to}${move.promotion ?? ''}`;
    const focus = relations(before, game, move.from, move.to, named);
    const marks: Visualization[] = [];
    if (markMove) marks.push({ command: 'highlight_square', squares: [move.from, move.to], description: `Example move ${move.san}.` });
    for (const item of focus) {
      marks.push({ command: 'highlight_piece', squares: [item.from, item.square], description: item.sentence, pulse: true });
    }
    if (frames.length === 1) {
      frames[0].marks.push({ command: 'draw_arrow', origin: move.from, target: move.to, description: `Example starts with ${move.san}.` });
    }
    if (!marks.length) marks.push({ command: 'highlight_square', squares: [move.from, move.to], description: `Example move ${move.san}.` });
    frames.push({ step: frames.length, fen: game.fen(), moves: [...frames.at(-1)!.moves, uci], san: move.san, uci, focus, marks });
  }
  return frames;
}
