/** The one example line that plays on the page. Starting an example stops the one before it. */
let owner: { id: string; stop: () => void } | null = null;
const listeners = new Set<() => void>();
const notify = () => listeners.forEach(listener => listener());

export function activeLinePlayback(): string | null {
  return owner?.id ?? null;
}

export function subscribeLinePlayback(listener: () => void): () => void {
  listeners.add(listener);
  return () => { listeners.delete(listener); };
}

/** Make `id` the active example. The example before it stops at once, in the same event, before `id` shows its first step. */
export function claimLinePlayback(id: string, stop: () => void): void {
  if (owner?.id === id) { owner.stop = stop; return; }
  const before = owner;
  owner = { id, stop };
  before?.stop();
  notify();
}

/** `id` stops on its own; no example is active after it. */
export function releaseLinePlayback(id: string): void {
  if (owner?.id !== id) return;
  owner = null;
  notify();
}
