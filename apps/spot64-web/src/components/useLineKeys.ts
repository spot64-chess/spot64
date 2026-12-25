import { useEffect, useLayoutEffect, useRef, type RefObject } from 'react';
import { analysisLineEnd, enterVariation, leaveVariation, type NavigableLine } from './analysisTree';

/** Fields and popups keep their own keyboard and wheel behaviour. */
const OWN_KEYS = 'input:not([type="checkbox"]), textarea, select, [contenteditable]:not([contenteditable="false"]), dialog, [role="alertdialog"], [role="dialog"], [role="menu"], [role="menuitem"], [aria-label="Choose promotion piece"], .app-shell[data-drawer-open="true"]';
/** Nothing to edit in an empty move field, so its arrow keys step through the game. */
const emptyMoveField = (from: EventTarget | null) =>
  from instanceof HTMLInputElement && !from.value && !!from.closest('form[aria-label="Enter chess move"]');
const WHEEL_STEP = 48;
const WHEEL_PAUSE = 120;

function target(line: NavigableLine | number | null, selected: number, key: string): number | null {
  if (line === null) return null;
  if (typeof line === 'number') {
    switch (key) {
      case 'ArrowLeft': return selected > 0 ? selected - 1 : null;
      case 'ArrowRight': return selected < line ? selected + 1 : null;
      case 'Home': return 0;
      case 'End': return line;
      default: return null;
    }
  }
  const node = line.nodes[selected];
  switch (key) {
    case 'ArrowLeft': return node.parent;
    case 'ArrowRight': return node.children[0] ?? null;
    case 'Home': return 0;
    case 'End': return analysisLineEnd(line, selected);
    case 'ArrowDown': return enterVariation(line, selected);
    case 'ArrowUp': return leaveVariation(line, selected);
    default: return null;
  }
}

/** A number is the last ply of a linear replay. A tree also supports Up and Down for variations. */
export function useLineKeys(line: NavigableLine | number | null, selected: number, onSelect: ((id: number) => void) | undefined,
  enabled = true, frame?: RefObject<HTMLElement | null>): void {
  const latest = useRef({ line, selected, onSelect });
  const hasLine = line !== null;
  useLayoutEffect(() => { latest.current = { line, selected, onSelect }; });
  useEffect(() => {
    if (!enabled || !hasLine) return;
    const surface = frame?.current;
    const blocked = (from: EventTarget | null) => {
      if (!(from instanceof Element)) return false;
      if (from.closest(OWN_KEYS)) return true;
      const retry = from.closest('.critical-moment-review');
      return !!retry && !retry.contains(frame?.current ?? null);
    };
    const step = (event: KeyboardEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey
        || (!emptyMoveField(event.target) && blocked(event.target))) return;
      const { line, selected, onSelect } = latest.current;
      const next = target(line, selected, event.key);
      if (next === null || next === selected || !onSelect) return;
      event.preventDefault();
      onSelect(next);
    };
    let distance = 0;
    let last = -Infinity;
    let moved = -Infinity;
    const wheel = (event: WheelEvent) => {
      if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey || !event.cancelable
        || !(event.target instanceof Element) || !event.target.closest('.coach-board__frame')
        || blocked(event.target) || (!emptyMoveField(document.activeElement) && blocked(document.activeElement))
        || !event.deltaY || Math.abs(event.deltaY) <= Math.abs(event.deltaX)) return;
      const { line, selected, onSelect } = latest.current;
      const next = target(line, selected, event.deltaY > 0 ? 'ArrowRight' : 'ArrowLeft');
      if (next === null || !onSelect) { distance = 0; return; }
      event.preventDefault();
      if (event.timeStamp - last > WHEEL_PAUSE || distance * event.deltaY < 0) distance = 0;
      last = event.timeStamp;
      const scale = event.deltaMode === WheelEvent.DOM_DELTA_LINE ? WHEEL_STEP : event.deltaMode === WheelEvent.DOM_DELTA_PAGE ? WHEEL_STEP * 2 : 1;
      distance += event.deltaY * scale;
      if (Math.abs(distance) < WHEEL_STEP || (event.deltaMode === WheelEvent.DOM_DELTA_PIXEL && event.timeStamp - moved < WHEEL_PAUSE)) return;
      distance = 0;
      moved = event.timeStamp;
      onSelect(next);
    };
    window.addEventListener('keydown', step);
    surface?.addEventListener('wheel', wheel, { passive: false });
    return () => {
      window.removeEventListener('keydown', step);
      surface?.removeEventListener('wheel', wheel);
    };
  }, [enabled, frame, hasLine]);
}
