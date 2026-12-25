import type { Chess, Move } from 'chess.js';
import type { Key } from 'chessground/types';

export type MoveResolution = { kind: 'move'; move: Move }
  | { kind: 'promotion'; from: Key; to: Key }
  | { kind: 'error'; message: string };

/** Resolve notation only against this position's legal moves, without mutating it. */
export function resolveMove(chess: Chess, text: string): MoveResolution {
  const input = text.trim();
  const legal = chess.moves({ verbose: true });
  // Check signs and the letter O are optional. Piece letters and disambiguation are not.
  const plain = (san: string) => san.replace(/[+#]$/, '').replace(/^0-0(?=$|-0$)(-0)?/, (_, long) => long ? 'O-O-O' : 'O-O');
  const uci = /^([a-h][1-8])([a-h][1-8])([qrbn])?$/.exec(input.toLowerCase());
  if (uci) {
    const matches = legal.filter(move => move.from === uci[1] && move.to === uci[2]);
    if (!uci[3] && matches.some(move => move.promotion)) {
      return { kind: 'promotion', from: uci[1] as Key, to: uci[2] as Key };
    }
    const move = matches.find(move => move.promotion === uci[3]);
    if (move) return { kind: 'move', move };
  } else {
    const matches = legal.filter(move => move.san === input || (plain(move.san) === plain(input) && !/[+#]$/.test(input)));
    if (matches.length === 1) return { kind: 'move', move: matches[0] };
  }
  return { kind: 'error', message: 'That is not a legal move here. Type it like e4, Nf3, O-O or e2e4. If two pieces can go there, say which one, as in Nbd2.' };
}
