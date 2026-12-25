import './boardMaterials.generated.css';
import './BoardPicture.css';
import { pieceImage, readBoardAppearance, type BoardAppearance } from '../boardAppearance';

/** A still board in its wooden frame, for decoration and for the preview in Settings. It has no name and no controls. */
export function BoardPicture({ ranks, appearance = readBoardAppearance() }: { ranks: string; appearance?: BoardAppearance }) {
  const { boardTheme, pieceSet } = appearance;
  const rows = ranks.split('/').map(row => [...row].flatMap(code => (/\d/.test(code) ? Array<string>(Number(code)).fill('') : [code])));
  return <div className="board-picture" aria-hidden="true">
    <div className="board-picture__squares" data-board-theme={boardTheme} data-piece-set={pieceSet}
      style={{ aspectRatio: `8 / ${rows.length}`, gridTemplateRows: `repeat(${rows.length}, 1fr)`, backgroundSize: `100% ${800 / rows.length}%, 25% ${200 / rows.length}%` }}>
        {rows.flatMap((row, rank) => row.map((code, file) => code ? <img key={`${rank}${file}`} alt="" draggable={false}
          style={{ gridArea: `${rank + 1} / ${file + 1}` }} src={pieceImage(pieceSet, code)} /> : null))}
    </div>
  </div>;
}
