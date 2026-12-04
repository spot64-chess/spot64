import { useLayoutEffect, type RefObject } from 'react';
import type { Api } from 'chessground/api';

/**
 * Fit a Chessground board to the height left in its `.board-workspace`
 * (`--board-available-height`, read by Board.css), keep room in the window for
 * the rest of its column (`--board-column-rest`: the status line and moves under
 * the board, read by App.css), and redraw it on resize.
 */
export function useBoardFit(element: RefObject<HTMLElement | null>, board: RefObject<Api | null>): void {
  useLayoutEffect(() => {
    const frame = element.current?.parentElement;
    if (!frame) return;
    const workspace = frame.closest<HTMLElement>('.board-workspace');
    const column = frame.closest<HTMLElement>('.board-workspace__board');
    const main = frame.closest('main');
    const updateAvailableHeight = () => {
      if (!workspace) return;
      // Use the unscrolled page position so playing does not resize the board as
      // the document scrolls. Header/status changes and shell reflows are measured.
      const top = workspace.getBoundingClientRect().top + window.scrollY;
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
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(() => {
      updateAvailableHeight();
      // The shell's sidebar opening or closing changes the page's width as a window resize does.
      const current = pageWidth();
      if (current !== width) {
        width = current;
        fitColumn();
      }
      cancelAnimationFrame(redraw);
      redraw = requestAnimationFrame(() => {
        board.current?.redrawAll();
        // Chessground rounds its squares to whole pixels; the arrows and highlights follow them.
        const squares = element.current?.querySelector<HTMLElement>('cg-container')?.style.width;
        if (squares) frame.style.setProperty('--board-squares', squares);
      });
    });
    observer?.observe(frame);
    if (workspace) observer?.observe(workspace);
    if (main) observer?.observe(main);
    fit();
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
