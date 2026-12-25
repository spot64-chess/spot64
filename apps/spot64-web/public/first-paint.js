// Run before the first stylesheet and app bundle. Keep the keys in step with src/appearance.ts and src/boardAppearance.ts.
let appearance = null, pieces = null, board = null;
try {
  appearance = localStorage.getItem('spot64-appearance');
  pieces = localStorage.getItem('spot64-piece-set');
  board = localStorage.getItem('spot64-board-theme');
} catch {
  // If storage is unavailable, CSS follows the system appearance and the board is the default one.
}
if (appearance === 'light' || appearance === 'dark') document.documentElement.dataset.appearance = appearance;

// Fetch the default board and pieces ahead of the bundle, only for a player who sees them.
const standard = pieces === null && board === null;
const preload = (href, options) => document.head.append(Object.assign(document.createElement('link'), { rel: 'preload', as: 'image', href, ...options }));
if (standard || board === 'walnut-maple') preload('/boards/walnut-maple.avif', { type: 'image/avif', fetchPriority: 'high' });
if (standard || pieces === 'cburnett') for (const side of 'wb') for (const piece of 'KQRBNP') preload(`/pieces/cburnett/${side}${piece}.svg`);
