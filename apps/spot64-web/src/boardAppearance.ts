import type { Config } from 'chessground/config';

export const PIECE_SET_OPTIONS = [
  { value: 'cburnett', label: 'Classic Staunton' },
  { value: 'satin-wood', label: 'Satin Wood Staunton' },
  { value: 'staunton-ivory', label: 'Ivory and Charcoal Staunton' },
  { value: 'porcelain-and-navy', label: 'Porcelain and Navy Staunton' },
  { value: 'maple-and-mahogany', label: 'Maple and Mahogany Staunton' },
  { value: 'wood', label: 'Wooden Staunton' },
  { value: 'merida', label: 'Merida' },
  { value: 'chessnut', label: 'Chessnut' },
  { value: 'spatial', label: 'Spatial' },
  { value: 'firi', label: 'Firi' },
  { value: 'mpchess', label: 'mpchess' },
  { value: 'sophia', label: 'Sophia (GNOME Chess)' },
  { value: 'deep-sea', label: 'Deep Sea' },
  { value: 'arcade-robots', label: 'Arcade Robots' },
] as const;

// The wood and stone options match the generated texture manifest. Stored values never change.
export const BOARD_THEME_OPTIONS = [
  { value: 'walnut-maple', label: 'Walnut and maple', material: 'wood' },
  { value: 'brown', label: 'Brown and cream', material: 'flat' },
  { value: 'green', label: 'Green and buff', material: 'flat' },
  { value: 'brown-classic', label: 'Classic brown', material: 'flat' },
  { value: 'green-classic', label: 'Classic green', material: 'flat' },
  { value: 'walnut', label: 'Walnut', material: 'flat' },
  { value: 'sand', label: 'Sand', material: 'flat' },
  { value: 'slate', label: 'Slate', material: 'flat' },
  { value: 'sage', label: 'Sage', material: 'flat' },
  { value: 'graphite', label: 'Graphite', material: 'flat' },
  { value: 'tidewater', label: 'Tidewater and slate', material: 'flat' },
  { value: 'lavender-plum', label: 'Lavender and plum', material: 'flat' },
  { value: 'rosewood-boxwood', label: 'Rosewood and boxwood', material: 'wood' },
  { value: 'mahogany-maple', label: 'Mahogany and maple', material: 'wood' },
  { value: 'ebony-boxwood', label: 'Ebony and boxwood', material: 'wood' },
  { value: 'marble', label: 'White and black marble', material: 'stone' },
  { value: 'granite', label: 'Grey and blue granite', material: 'stone' },
] as const;

export type PieceSet = typeof PIECE_SET_OPTIONS[number]['value'];
export type BoardTheme = typeof BOARD_THEME_OPTIONS[number]['value'];
export interface BoardAppearance { pieceSet: PieceSet; boardTheme: BoardTheme }

export const DEFAULT_BOARD_APPEARANCE = { pieceSet: 'cburnett', boardTheme: 'walnut-maple' } as const satisfies BoardAppearance;

/** `code` is a FEN letter: capital for White. */
export function pieceImage(set: PieceSet, code: string): string {
  const upper = code.toUpperCase();
  return `/pieces/${set}/${code === upper ? 'w' : 'b'}${upper}.svg`;
}
const LEGACY_BOARD_APPEARANCE = { pieceSet: 'wood', boardTheme: 'walnut-maple' } as const satisfies BoardAppearance;
/** Sets that earlier versions offered. A saved one shows the default set and counts as a choice, so the board stays. */
const REMOVED_PIECE_SETS = [{ value: 'california' }, { value: 'maestro' }, { value: 'staunty' }];
const PIECE_SET_KEY = 'spot64-piece-set';
const BOARD_THEME_KEY = 'spot64-board-theme';

function readChoice<T extends string>(key: string, options: readonly { value: T }[], sessionValue?: string): T | undefined {
  const sessionChoice = options.find((option) => option.value === sessionValue);
  if (sessionChoice) return sessionChoice.value;
  try {
    const stored = window.localStorage.getItem(key);
    return options.find((option) => option.value === stored)?.value;
  } catch {
    return undefined;
  }
}

function readPieceSet(sessionValue?: string): PieceSet | undefined {
  return readChoice(PIECE_SET_KEY, PIECE_SET_OPTIONS, sessionValue)
    ?? (readChoice(PIECE_SET_KEY, REMOVED_PIECE_SETS) ? DEFAULT_BOARD_APPEARANCE.pieceSet : undefined);
}

function readBoardChoices(session?: DOMStringMap): BoardAppearance {
  const pieceSet = readPieceSet(session?.pieceSet);
  const boardTheme = readChoice(BOARD_THEME_KEY, BOARD_THEME_OPTIONS, session?.boardTheme);
  const fallback = pieceSet || boardTheme ? LEGACY_BOARD_APPEARANCE : DEFAULT_BOARD_APPEARANCE;
  return { pieceSet: pieceSet ?? fallback.pieceSet, boardTheme: boardTheme ?? fallback.boardTheme };
}

/** The applied document choices remain authoritative until the page reloads. */
export function readBoardAppearance(): BoardAppearance {
  return readBoardChoices(typeof document === 'undefined' ? undefined : document.documentElement.dataset);
}

export function applyBoardAppearance({ pieceSet, boardTheme }: BoardAppearance): void {
  if (typeof document === 'undefined') return;
  document.documentElement.dataset.pieceSet = pieceSet;
  document.documentElement.dataset.boardTheme = boardTheme;
}

/** Apply before render so every shared board starts with the saved graphics. */
export function initializeBoardAppearance(): BoardAppearance {
  const appearance = readBoardChoices();
  applyBoardAppearance(appearance);
  return appearance;
}

/** A failed save does not prevent the current session's selection from applying. */
export function saveBoardChoice(key: 'pieceSet', value: PieceSet): boolean;
export function saveBoardChoice(key: 'boardTheme', value: BoardTheme): boolean;
export function saveBoardChoice(key: 'pieceSet' | 'boardTheme', value: PieceSet | BoardTheme): boolean {
  let initializedCompanion: string | undefined;
  try {
    // On the first saved change, retain the other half of the new default on reload.
    // Earlier installations that stored only one preference keep their legacy fallback.
    if (!readPieceSet() && !readChoice(BOARD_THEME_KEY, BOARD_THEME_OPTIONS)) {
      const companionKey = key === 'pieceSet' ? BOARD_THEME_KEY : PIECE_SET_KEY;
      const companion = key === 'pieceSet' ? DEFAULT_BOARD_APPEARANCE.boardTheme : DEFAULT_BOARD_APPEARANCE.pieceSet;
      window.localStorage.setItem(companionKey, companion);
      initializedCompanion = companionKey;
    }
    window.localStorage.setItem(key === 'pieceSet' ? PIECE_SET_KEY : BOARD_THEME_KEY, value);
    return true;
  } catch {
    // A failed first save should not leave behind a half-saved default.
    if (initializedCompanion) {
      try { window.localStorage.removeItem(initializedCompanion); } catch { /* Storage denied cleanup. */ }
    }
    return false;
  }
}

/** How fast a game plays by itself. Auto needs a review: it hurries through quiet moves and
 * stops at each turning point. */
export const REPLAY_SPEED_OPTIONS = [
  { value: '1x', label: '1×', ms: 1400 },
  { value: '2x', label: '2×', ms: 700 },
  { value: 'auto', label: 'Auto', ms: 700 },
] as const;
export type ReplaySpeed = typeof REPLAY_SPEED_OPTIONS[number]['value'];
const REPLAY_SPEED_KEY = 'spot64-replay-speed';
let sessionReplaySpeed: ReplaySpeed | undefined;

export function readReplaySpeed(): ReplaySpeed {
  return readChoice(REPLAY_SPEED_KEY, REPLAY_SPEED_OPTIONS, sessionReplaySpeed) ?? '1x';
}

export function saveReplaySpeed(speed: ReplaySpeed): boolean {
  sessionReplaySpeed = speed;
  try {
    localStorage.setItem(REPLAY_SPEED_KEY, speed);
    return true;
  } catch { return false; }
}

/** A right-drag arrow or right-click mark is the player's own annotation. */
export const boardDrawing: Config['drawable'] = {
  enabled: true, visible: true, eraseOnClick: true, defaultSnapToValidMove: false, brushes: {
    green: { key: 'green', color: '#a873de', opacity: 0.85, lineWidth: 8 },
    red: { key: 'red', color: '#a873de', opacity: 0.85, lineWidth: 8 },
    blue: { key: 'blue', color: '#a873de', opacity: 0.85, lineWidth: 8 },
    yellow: { key: 'yellow', color: '#a873de', opacity: 0.85, lineWidth: 8 },
  },
};

/** Pieces slide unless the player turned that off. Speeds saved by earlier versions count as on. */
const SLIDE_KEY = 'spot64-board-glide';
let sessionSlide: boolean | undefined;

export function readPieceSlide(): boolean {
  if (sessionSlide !== undefined) return sessionSlide;
  try { return localStorage.getItem(SLIDE_KEY) !== 'off'; } catch { return true; }
}

export function savePieceSlide(enabled: boolean): boolean {
  sessionSlide = enabled;
  try {
    localStorage.setItem(SLIDE_KEY, enabled ? 'on' : 'off');
    return true;
  } catch { return false; }
}

/** Chessground's animation settings. A reduced-motion preference wins over the setting. */
export function boardAnimation(reduced = false): { enabled: boolean; duration: number } {
  if (reduced || !readPieceSlide()) return { enabled: false, duration: 0 };
  const duration = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--motion-small')) || 150;
  return { enabled: true, duration };
}
