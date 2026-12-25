import { useLayoutEffect, type RefObject } from 'react';

/** Give the desk the height of its board (`--desk-height`), so the panes beside it end on the same line. */
export function useDeskHeight(desk: RefObject<HTMLElement | null>): void {
  useLayoutEffect(() => {
    const element = desk.current;
    const frame = element?.querySelector<HTMLElement>('.coach-board__frame');
    if (!element || !frame || typeof ResizeObserver === 'undefined') return;
    const measure = () => element.style.setProperty('--desk-height', `${frame.offsetHeight}px`);
    // Before the first paint, so that the panes open at their height.
    measure();
    let update = 0;
    let opened = false;
    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(update);
      // The sidebar can close as the desk opens, and the board grows before its first paint.
      if (!opened) measure();
      // Afterwards the next frame, so that the panes' own resize is not part of this one.
      update = requestAnimationFrame(() => {
        opened = true;
        measure();
      });
    });
    observer.observe(frame);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(update);
    };
  }, [desk]);
}
