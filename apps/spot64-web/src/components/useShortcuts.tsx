import { useEffect, useRef, useState } from 'react';
import './Shortcuts.css';

export interface Shortcut { key: string; run: () => void; disabled?: boolean }

const STORED = 'spot64_training_shortcuts';

/** A letter key works on the page, but not while the player types, uses a menu or has a dialog open. */
function typing(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) return false;
  if (target.isContentEditable || target.closest('dialog[open], [role="dialog"], [role="alertdialog"]')) return true;
  if (target instanceof HTMLSelectElement) return true;
  return (target instanceof HTMLTextAreaElement || (target instanceof HTMLInputElement && !['checkbox', 'radio'].includes(target.type)))
    && !target.readOnly && !target.disabled;
}

export function useShortcuts(shortcuts: Shortcut[]) {
  const [enabled, setEnabled] = useState(() => {
    try { return localStorage.getItem(STORED) !== 'off'; } catch { return true; }
  });
  const latest = useRef(shortcuts);
  latest.current = shortcuts;
  useEffect(() => {
    if (!enabled) return;
    const press = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.repeat || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || typing(event.target)) return;
      const shortcut = latest.current.find(item => item.key === event.key.toLowerCase() && !item.disabled);
      if (!shortcut) return;
      event.preventDefault();
      shortcut.run();
    };
    document.addEventListener('keydown', press);
    return () => document.removeEventListener('keydown', press);
  }, [enabled]);
  const change = (next: boolean) => {
    setEnabled(next);
    try { localStorage.setItem(STORED, next ? 'on' : 'off'); } catch { /* The choice lasts for this visit. */ }
  };
  return { enabled, change };
}

/** The key on a button. The button's own name stays the same. */
export function Key({ children, on = true }: { children: string; on?: boolean }) {
  return on ? <kbd className="key-cap" aria-hidden="true">{children}</kbd> : null;
}
