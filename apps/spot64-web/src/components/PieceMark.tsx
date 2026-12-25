import { DEFAULT_BOARD_APPEARANCE, pieceImage } from '../boardAppearance';

const codes = { king: 'K', queen: 'Q', knight: 'N', bishop: 'B', rook: 'R', pawn: 'P' } as const;

export function PieceMark({ piece }: { piece: keyof typeof codes }) {
  return <img className="piece-mark" alt="" src={pieceImage(DEFAULT_BOARD_APPEARANCE.pieceSet, codes[piece])} />;
}
