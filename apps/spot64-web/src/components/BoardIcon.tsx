/** Line icons of the board and its replay bar, drawn for Spot64 on a 24 unit grid. */
const ICONS = {
  First: 'M6 5v14M19 5l-9 7 9 7z',
  Previous: 'M16 5l-9 7 9 7z',
  Next: 'M8 5l9 7-9 7z',
  Last: 'M18 5v14M5 5l9 7-9 7z',
  flip: 'M7 20V5M3.5 8.5 7 5l3.5 3.5M17 4v15M13.5 15.5 17 19l3.5-3.5',
  keyboard: 'M3 6h18v12H3zM7 10h.01M11 10h.01M15 10h.01M18 10h.01M8 14h8',
  help: 'M9 9a3 3 0 1 1 4.2 2.8c-.8.4-1.2 1-1.2 1.9v.3M12 17.5h.01',
  play: 'M7 4.5 19 12 7 19.5z',
  pause: 'M8 5v14M16 5v14',
  engine: 'M4 18a8 8 0 1 1 16 0M12 18l4-6M4 21h16',
  more: 'M5 12h.01M12 12h.01M19 12h.01',
  back: 'M14 5l-7 7 7 7',
  previousTurn: 'M9 6l-6 6 6 6M16 7l5 5-5 5-5-5z',
  nextTurn: 'M15 6l6 6-6 6M8 7l5 5-5 5-5-5z',
};
export type BoardIconName = keyof typeof ICONS;

export function BoardIcon({ name }: { name: BoardIconName }) {
  return <svg className="board-icon" data-icon={name} viewBox="0 0 24 24" aria-hidden="true" focusable="false"><path d={ICONS[name]} /></svg>;
}
