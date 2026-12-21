/** What a click on a link in a bundled page does: the reader never leaves the app. */
export type DocumentLinkAction =
  | { kind: 'close' }
  | { kind: 'open'; path: string }
  | { kind: 'outside'; address: string };

/** `href` as written in the page at `page`; `origin` is the app's own. */
export function documentLinkAction(href: string, page: string, origin: string): DocumentLinkAction {
  const target = new URL(href, page);
  if (target.origin !== origin) return { kind: 'outside', address: target.href };
  // The app itself: the page's way back to Spot64.
  if (target.pathname === '/' || target.pathname === '/index.html') return { kind: 'close' };
  return { kind: 'open', path: target.pathname };
}
