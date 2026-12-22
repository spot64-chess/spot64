/**
 * `staunton` marks sets drawn in the Staunton pattern that FIDE Handbook C.02 requires for
 * tournament pieces. Settings groups sets by this flag; stored values never change.
 */
export const PIECE_SET_OPTIONS = [
  { value: 'satin-wood', label: 'Satin Wood Staunton', staunton: true },
  { value: 'staunton-ivory', label: 'Ivory and Charcoal Staunton', staunton: true },
  { value: 'porcelain-and-navy', label: 'Porcelain and Navy Staunton', staunton: true },
  { value: 'maple-and-mahogany', label: 'Maple and Mahogany Staunton', staunton: true },
  { value: 'wood', label: 'Wooden Staunton', staunton: true },
  { value: 'cburnett', label: 'Classic black and white', staunton: true },
  { value: 'merida', label: 'Merida', staunton: true },
  { value: 'chessnut', label: 'Chessnut', staunton: true },
  { value: 'spatial', label: 'Spatial', staunton: false },
  { value: 'firi', label: 'Firi', staunton: false },
  { value: 'mpchess', label: 'mpchess', staunton: true },
  { value: 'sophia', label: 'Sophia (GNOME Chess)', staunton: true },
  { value: 'deep-sea', label: 'Deep Sea', staunton: false },
  { value: 'arcade-robots', label: 'Arcade Robots', staunton: false },
] as const;

/**
 * `material` groups boards in Settings. Wood and stone boards draw a matte, albedo-only texture
 * built by scripts/build-board-textures.py; their ids, labels and groups match
 * boardMaterials.generated.json, and stored values never change.
 */
export const BOARD_THEME_OPTIONS = [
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
  { value: 'walnut-maple', label: 'Walnut and maple', material: 'wood' },
  { value: 'rosewood-boxwood', label: 'Rosewood and boxwood', material: 'wood' },
  { value: 'mahogany-maple', label: 'Mahogany and maple', material: 'wood' },
  { value: 'ebony-boxwood', label: 'Ebony and boxwood', material: 'wood' },
  { value: 'marble', label: 'White and black marble', material: 'stone' },
  { value: 'granite', label: 'Grey and blue granite', material: 'stone' },
] as const;

export type PieceSet = typeof PIECE_SET_OPTIONS[number]['value'];
export type BoardTheme = typeof BOARD_THEME_OPTIONS[number]['value'];
export type BoardMaterial = typeof BOARD_THEME_OPTIONS[number]['material'];
export interface BoardAppearance { pieceSet: PieceSet; boardTheme: BoardTheme }

export const DEFAULT_BOARD_APPEARANCE = { pieceSet: 'satin-wood', boardTheme: 'green' } as const satisfies BoardAppearance;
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

/** How long a piece glides. Normal is long enough to see and short enough for a fast game. */
export const GLIDE_OPTIONS = [
  { value: 'off', label: 'Off', ms: 0 },
  { value: 'quick', label: 'Quick', ms: 120 },
  { value: 'normal', label: 'Normal', ms: 220 },
  { value: 'slow', label: 'Slow', ms: 420 },
] as const;
export type Glide = typeof GLIDE_OPTIONS[number]['value'];
const GLIDE_KEY = 'spot64-board-glide';
let sessionGlide: Glide | undefined;

export function readGlide(): Glide {
  return readChoice(GLIDE_KEY, GLIDE_OPTIONS, sessionGlide) ?? 'normal';
}

export function saveGlide(glide: Glide): boolean {
  sessionGlide = glide;
  try {
    localStorage.setItem(GLIDE_KEY, glide);
    return true;
  } catch { return false; }
}

/** Where the pieces for a promotion appear: a column along the promotion file, or a row next to the square. */
export const PROMOTION_PICKER_OPTIONS = [
  { value: 'vertical', label: 'Vertical' },
  { value: 'horizontal', label: 'Horizontal' },
] as const;
export type PromotionPickerLayout = typeof PROMOTION_PICKER_OPTIONS[number]['value'];
const PROMOTION_PICKER_KEY = 'spot64-promotion-picker';
let sessionPromotionPicker: PromotionPickerLayout | undefined;

export function readPromotionPicker(): PromotionPickerLayout {
  return readChoice(PROMOTION_PICKER_KEY, PROMOTION_PICKER_OPTIONS, sessionPromotionPicker) ?? 'vertical';
}

export function savePromotionPicker(layout: PromotionPickerLayout): boolean {
  sessionPromotionPicker = layout;
  try {
    localStorage.setItem(PROMOTION_PICKER_KEY, layout);
    return true;
  } catch { return false; }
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

/** Chessground's animation settings. A reduced-motion preference wins over the setting. */
export function boardAnimation(reduced = false): { enabled: boolean; duration: number } {
  const duration = GLIDE_OPTIONS.find(option => option.value === readGlide())!.ms;
  return { enabled: !reduced && duration > 0, duration };
}
