import { useLayoutEffect, type RefObject } from 'react';
import type { Api } from 'chessground/api';

/** From this window width App.css sizes a board to the window's height, and an anchor opens at the window's top. */
const fitsHeight = () => Boolean(window.matchMedia?.('(min-width: 960px)').matches);

/** Where an anchor's page scrolls to: the button that opens it when that button sits just above it. */
function anchorStart(anchor: HTMLElement): Element {
  const toggle = anchor.previousElementSibling;
  return anchor.id && toggle?.getAttribute('aria-controls') === anchor.id ? toggle : anchor;
}

/** The anchor's start's distance below the window's top once its page has scrolled to it (App.css). */
function startMargin(start: Element): number {
  return parseFloat(getComputedStyle(start).scrollMarginTop) || 0;
}

/**
 * Fit a Chessground board to the height left in its `.board-workspace`
 * (`--board-available-height`, read by Board.css), keep room in the window for
 * the rest of its column (`--board-column-rest`: the status line and moves under
 * the board, read by App.css), and redraw it on resize.
 *
 * A board that opens below other content, such as a retry under a list, sits in a `[data-board-anchor]`
 * element that its page scrolls to the top of the window when it opens. That board is sized from where
 * the page scrolls it to, not from its unscrolled page position, which can be below the window.
 */
export function useBoardFit(element: RefObject<HTMLElement | null>, board: RefObject<Api | null>): void {
  useLayoutEffect(() => {
    const frame = element.current?.parentElement;
    if (!frame) return;
    const workspace = frame.closest<HTMLElement>('.board-workspace');
    const column = frame.closest<HTMLElement>('.board-workspace__board');
    const main = frame.closest('main');
    const anchor = frame.closest<HTMLElement>('[data-board-anchor]');
    const updateAvailableHeight = () => {
      if (!workspace) return;
      // Use the unscrolled page position, or the position under an anchor scrolled to the window's top,
      // so playing does not resize the board as the document scrolls. Header/status changes and shell
      // reflows are measured.
      const start = anchor && fitsHeight() ? anchorStart(anchor) : null;
      const top = start
        ? workspace.getBoundingClientRect().top - start.getBoundingClientRect().top + startMargin(start)
        : workspace.getBoundingClientRect().top + window.scrollY;
      const styles = getComputedStyle(workspace);
      const clearance = parseFloat(styles.getPropertyValue('--shell-clearance')) || 0;
      const padding = parseFloat(styles.getPropertyValue('--page-padding')) || 0;
      workspace.style.setProperty('--board-available-height', `${window.innerHeight - top - clearance - padding}px`);
    };
    // What the column holds besides the board is measured when the page opens and when its width changes,
    // not as that content grows, so the board keeps its size while it is used. That content wraps more
    // as the board narrows, so measure until the two settle. A column laid out as `display: contents`
    // has no box of its own, and its page sizes the board another way.
    const fitColumn = () => {
      if (!workspace || !column?.getClientRects().length) return;
      for (let pass = 0; pass < 4; pass += 1) {
        const rest = `${Math.ceil(column.getBoundingClientRect().height - frame.getBoundingClientRect().height)}px`;
        if (workspace.style.getPropertyValue('--board-column-rest') === rest) break;
        workspace.style.setProperty('--board-column-rest', rest);
      }
    };
    const fit = () => {
      updateAvailableHeight();
      fitColumn();
    };
    // The page's width without the window's scrollbar: a scrollbar that takes width appears when content
    // under the board grows, and must not count as the page changing width.
    const pageWidth = () => (main ? main.clientWidth + window.innerWidth - document.documentElement.clientWidth : 0);
    let width = pageWidth();
    let redraw = 0;
    let groundWidth = -1;
    const updateDrawing = () => {
      const nextWidth = element.current?.getBoundingClientRect().width;
      if (nextWidth === undefined || nextWidth === groundWidth) return;
      groundWidth = nextWidth;
      cancelAnimationFrame(redraw);
      redraw = requestAnimationFrame(() => {
        board.current?.redrawAll();
        // Chessground rounds its squares to whole device pixels; the overlay follows them.
        const squares = element.current?.querySelector<HTMLElement>('cg-container')?.style.width;
        if (squares) frame.style.setProperty('--board-squares', squares);
      });
    };
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => {
      updateAvailableHeight();
      // The shell's sidebar opening or closing changes the page's width as a window resize does.
      const current = pageWidth();
      if (current !== width) {
        width = current;
        fitColumn();
      }
      updateDrawing();
    });
    observer?.observe(frame);
    if (workspace) observer?.observe(workspace);
    if (main) observer?.observe(main);
    fit();
    updateDrawing();
    window.addEventListener('resize', fit);
    return () => {
      observer?.disconnect();
      cancelAnimationFrame(redraw);
      window.removeEventListener('resize', fit);
      workspace?.style.removeProperty('--board-available-height');
      workspace?.style.removeProperty('--board-column-rest');
    };
  }, [element, board]);
}

/**
 * Open a board anchor (see useBoardFit): focus it and scroll its start (the anchor, or the button above
 * it that opens it) to the top of the window, where useBoardFit sized its board. A narrower window sizes
 * the board to its width, so the focus scrolls the anchor into view as for any other element.
 */
export function openBoardAnchor(anchor: HTMLElement | null): void {
  if (!anchor) return;
  const start = anchorStart(anchor);
  // jsdom has no matchMedia or scrollIntoView.
  if (!fitsHeight() || typeof start.scrollIntoView !== 'function') {
    anchor.focus();
    return;
  }
  anchor.focus({ preventScroll: true });
  start.scrollIntoView({ block: 'start' });
}
