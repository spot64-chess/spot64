import { createElement, lazy, useState, type ComponentType } from 'react';

interface LoadsAhead {
  /** Fetches the screen's code, so that opening it later takes no wait. A failure waits until the screen is opened. */
  loadAhead: () => Promise<void>;
}

/** A screen with code of its own. Once that code is here, the screen draws in the frame that asks for it:
 *  React's `lazy` alone would still show the waiting line first and hold it for 300 ms. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any -- as in React's own type of `lazy`
export function screen<Code extends ComponentType<any>>(fetchCode: () => Promise<Code>): Code & LoadsAhead {
  let code: Code | undefined;
  const load = async () => (code ??= await fetchCode());
  let missed = false;
  const loadAhead = async () => { try { await load(); } catch { missed = true; } };
  const fetching = lazy(async () => {
    try {
      return { default: await load() };
    } catch (error) {
      // A browser doesn't fetch the same code again after a failure, so a connection lost while loading ahead
      // would close this screen until a reload. The address is already the screen's own.
      if (!missed || !navigator.onLine) throw error;
      window.location.reload();
      return new Promise<never>(() => undefined);
    }
  });
  function LoadedScreen(props: object) {
    // The choice stays while the screen is open: another component in its place would lose the player's state.
    const [chosen] = useState(() => (code ?? fetching) as ComponentType<object>);
    return createElement(chosen, props);
  }
  return Object.assign(LoadedScreen, { loadAhead }) as unknown as Code & LoadsAhead;
}

/** Fetches the screens a moment after the first one has drawn, none waiting for another. Returns a way to stop. */
export function loadAhead(screens: LoadsAhead[]): () => void {
  const timer = setTimeout(() => {
    for (const next of screens) void next.loadAhead();
  }, 200);
  return () => clearTimeout(timer);
}
