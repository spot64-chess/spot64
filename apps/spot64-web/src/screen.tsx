import { createElement, lazy, useState, type ComponentType } from 'react';

interface LoadsAhead {
  /** Fetches the screen's code, so that opening it later takes no wait. */
  load: () => Promise<unknown>;
}

/** A screen with code of its own. Once that code is here, the screen draws in the frame that asks for it:
 *  React's `lazy` alone would still show the waiting line first and hold it for 300 ms. */
// eslint-disable-next-line @typescript-eslint/no-explicit-any -- as in React's own type of `lazy`
export function screen<Code extends ComponentType<any>>(fetchCode: () => Promise<Code>): Code & LoadsAhead {
  let code: Code | undefined;
  const load = async () => (code ??= await fetchCode());
  const fetching = lazy(async () => ({ default: await load() }));
  function LoadedScreen(props: object) {
    // The choice stays while the screen is open: another component in its place would lose the player's state.
    const [chosen] = useState(() => (code ?? fetching) as ComponentType<object>);
    return createElement(chosen, props);
  }
  return Object.assign(LoadedScreen, { load }) as unknown as Code & LoadsAhead;
}

/** Fetches the screens one after another while nothing else is going on. Returns a way to stop. */
export function loadAhead(screens: LoadsAhead[]): () => void {
  let stopped = false;
  const timer = setTimeout(() => {
    void (async () => {
      for (const next of screens) {
        if (stopped) return;
        // A screen that can't be fetched now is asked for again, and explained, when the player opens it.
        await next.load().catch(() => undefined);
      }
    })();
  }, 200);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
