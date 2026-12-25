import { Button } from './Primitives';
import { useEffect, useRef, useState, type CSSProperties, type KeyboardEvent } from 'react';
import { pieceImage, readBoardAppearance, readPromotionPicker } from '../boardAppearance';
import './PromotionPicker.css';

/** A promotion piece as a lower-case FEN letter. A king is a promotion in Antichess. */
export type PromotionPiece = 'q' | 'n' | 'r' | 'b' | 'k';
const ORDER: readonly PromotionPiece[] = ['q', 'n', 'r', 'b', 'k'];
const NAMES: Record<PromotionPiece, string> = { q: 'queen', n: 'knight', r: 'rook', b: 'bishop', k: 'king' };

/** The pieces a promotion offers, queen first, whatever order the legal moves came in. */
export function promotionPieces(letters: Iterable<string>): PromotionPiece[] {
  const offered = new Set(letters);
  return ORDER.filter(piece => offered.has(piece));
}

interface PromotionPickerProps<Piece extends PromotionPiece> {
  /** The promotion square, such as e8. */
  square: string;
  /** The side at the bottom of the board. */
  orientation: 'white' | 'black';
  colour: 'white' | 'black';
  pieces: readonly Piece[];
  onChoose: (piece: Piece) => void;
  /** `keyboard` is true for Escape, which returns focus to where the move came from; a click elsewhere keeps its own focus. */
  onCancel: (keyboard: boolean) => void;
}

/**
 * Chooses the promotion piece on the board, in the Settings layout: a column on the promotion square's
 * file with the queen on the square (Vertical), or a row next to the square (Horizontal). Lies over the
 * board's squares; Escape or a press anywhere outside the pieces takes the move back.
 */
export function PromotionPicker<Piece extends PromotionPiece>({ square, orientation, colour, pieces, onChoose, onCancel }: PromotionPickerProps<Piece>) {
  const [layout] = useState(readPromotionPicker);
  const [pieceSet] = useState(() => readBoardAppearance().pieceSet);
  const layer = useRef<HTMLDivElement>(null);
  const group = useRef<HTMLDivElement>(null);
  const cancel = useRef(onCancel);
  cancel.current = onCancel;

  const file = 'abcdefgh'.indexOf(square[0]);
  const rank = Number(square[1]);
  const column = orientation === 'white' ? file : 7 - file;
  const top = (orientation === 'white' ? 8 - rank : rank - 1) === 0;
  const vertical = layout === 'vertical';

  useEffect(() => { group.current?.querySelector('button')?.focus(); }, []);
  useEffect(() => {
    const outside = (event: PointerEvent) => {
      const target = event.target as Node;
      if (group.current?.contains(target)) return;
      // A press on the board only takes the move back: no compatibility mouse events (sent after a tap)
      // reach the board once the picker has gone, so the tap selects no piece.
      if (layer.current?.contains(target)) event.preventDefault();
      cancel.current(false);
    };
    document.addEventListener('pointerdown', outside, true);
    return () => document.removeEventListener('pointerdown', outside, true);
  }, []);

  const onKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      cancel.current(true);
      return;
    }
    // Arrows follow the pieces on the screen; the vertical column runs upwards from a bottom-edge square.
    const keys = vertical ? (top ? ['ArrowUp', 'ArrowDown'] : ['ArrowDown', 'ArrowUp']) : ['ArrowLeft', 'ArrowRight'];
    const step = keys.indexOf(event.key);
    if (step < 0) return;
    event.preventDefault();
    event.stopPropagation();
    const buttons = [...(group.current?.querySelectorAll('button') ?? [])];
    const index = buttons.indexOf(event.target as HTMLButtonElement);
    buttons[Math.max(0, Math.min(buttons.length - 1, index + (step === 0 ? -1 : 1)))]?.focus();
  };

  const centre = `${(column + 0.5) * 12.5}%`;
  return <div ref={layer} className={`promotion-layer promotion-layer--${layout}`} data-testid="promotion-picker" data-layout={layout}>
    <div className="promotion-layer__shade" />
    {!vertical && <span aria-hidden="true" className={`promotion-picker__arrow promotion-picker__arrow--${top ? 'below' : 'above'}`}
      style={{ left: `calc(${centre} - 7px)` }} />}
    <div ref={group} role="group" aria-label="Choose promotion piece" onKeyDown={onKeyDown}
      className={`promotion-picker promotion-picker--${layout} promotion-picker--${top ? 'from-top' : 'from-bottom'}`}
      style={vertical
        ? { left: `${column * 12.5}%`, height: `${pieces.length * 12.5}%` }
        : { '--count': pieces.length, '--centre': centre } as CSSProperties}>
      {pieces.map(piece => <Button iconOnly key={piece} type="button" aria-label={`Promote to ${NAMES[piece]}`} title={`Promote to ${NAMES[piece]}`}
        onClick={() => onChoose(piece)}>
        <img alt="" draggable={false} src={pieceImage(pieceSet, colour === 'white' ? piece.toUpperCase() : piece)} />
      </Button>)}
    </div>
  </div>;
}
