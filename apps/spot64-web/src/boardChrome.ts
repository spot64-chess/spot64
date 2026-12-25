import { createContext, useContext, useLayoutEffect } from 'react';

/** What a screen with a board asks of the frame around it. */
export interface BoardChrome {
  /** Shown above the board at phone width. */
  title: string;
  /** Three columns need the width of the sidebar. */
  desk?: boolean;
}

export const BoardChromeContext = createContext<(chrome: BoardChrome | null) => void>(() => undefined);

export function useBoardChrome(chrome: BoardChrome | null): void {
  const setChrome = useContext(BoardChromeContext);
  const title = chrome?.title;
  const desk = chrome?.desk;
  useLayoutEffect(() => {
    if (title === undefined) return;
    setChrome({ title, desk });
    return () => setChrome(null);
  }, [setChrome, title, desk]);
}
