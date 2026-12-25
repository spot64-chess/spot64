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
    const observer = new ResizeObserver(() => {
      // The next frame, so that the panes' own resize is not part of this one.
      cancelAnimationFrame(update);
      update = requestAnimationFrame(measure);
    });
    let update = 0;
    observer.observe(frame);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(update);
    };
  }, [desk]);
}
