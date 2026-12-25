// Run before the first stylesheet and app bundle. Keep the key in step with src/appearance.ts.
try {
  const appearance = localStorage.getItem('spot64-appearance');
  if (appearance === 'light' || appearance === 'dark') document.documentElement.dataset.appearance = appearance;
} catch {
  // If storage is unavailable, CSS follows the system appearance.
}
