/** What a click on a link in a bundled page does: the reader never leaves the app. */
export type DocumentLinkAction =
  | { kind: 'close' }
  | { kind: 'open'; path: string }
  | { kind: 'outside'; address: string };

/** `href` as written in the page at the address `page`, which the app serves. */
export function documentLinkAction(href: string, page: string): DocumentLinkAction {
  const base = new URL(page);
  const target = new URL(href, base);
  // Not `origin`: it is "null" for the address of a custom-scheme WebView.
  if (target.protocol !== base.protocol || target.host !== base.host) return { kind: 'outside', address: target.href };
  // The app itself: the page's way back to Spot64.
  if (target.pathname === '/' || target.pathname === '/index.html') return { kind: 'close' };
  return { kind: 'open', path: target.pathname };
}
