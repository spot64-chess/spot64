/** How moves are printed: piece figurines or letters, the size of the print, and the layout of the notation pane. */
export const NOTATION_OPTIONS = {
  pieces: ['figurines', 'letters'],
  layout: ['notation', 'sheet'],
} as const;
export interface NotationStyle {
  pieces: typeof NOTATION_OPTIONS.pieces[number];
  layout: typeof NOTATION_OPTIONS.layout[number];
  /** Pixels. Body size until the player changes it. */
  size: number;
}
export const NOTATION_SIZES = { min: 14, max: 24, step: 2 };

const STORAGE_KEY = 'spot64-notation';
const DEFAULTS: NotationStyle = { pieces: 'figurines', layout: 'notation', size: 16 };
let session: NotationStyle | undefined;

export function readNotationStyle(): NotationStyle {
  if (session) return session;
  let stored: Partial<NotationStyle> = {};
  try { stored = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? '{}') as Partial<NotationStyle>; } catch { /* The defaults apply. */ }
  return {
    pieces: NOTATION_OPTIONS.pieces.find(value => value === stored?.pieces) ?? DEFAULTS.pieces,
    layout: NOTATION_OPTIONS.layout.find(value => value === stored?.layout) ?? DEFAULTS.layout,
    size: Number.isInteger(stored?.size) ? Math.max(NOTATION_SIZES.min, Math.min(NOTATION_SIZES.max, stored.size!)) : DEFAULTS.size,
  };
}

/** The document carries the choice, so every printed move follows it (see Figurine.css). */
export function applyNotationStyle({ pieces, size }: NotationStyle): void {
  document.documentElement.dataset.notation = pieces;
  document.documentElement.style.setProperty('--notation-size', `${size}px`);
}

/** A failed save keeps the choice for this session. */
export function saveNotationStyle(change: Partial<NotationStyle>): { style: NotationStyle; saved: boolean } {
  const style = { ...readNotationStyle(), ...change };
  session = style;
  applyNotationStyle(style);
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(style));
    return { style, saved: true };
  } catch { return { style, saved: false }; }
}
