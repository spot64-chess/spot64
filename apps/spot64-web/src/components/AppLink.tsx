import type { AnchorHTMLAttributes, MouseEvent, ReactNode } from 'react';
import { isDesktop } from '../platform';

type Props = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href' | 'onClick' | 'onAuxClick'> & {
  path: string;
  onNavigate?: (path: string) => void;
  children: ReactNode;
};

/**
 * A link to a screen of the app that stays in the app shell on a plain click, without reloading.
 * In a browser, a modified or middle click, or a copied address, opens it as the browser would.
 * The desktop app has no tabs: there the WebView would reload the whole app at the address in
 * the same window, so every left or middle click opens the screen in place.
 */
export function AppLink({ path, onNavigate, children, ...anchor }: Props) {
  const open = (event: MouseEvent<HTMLAnchorElement>) => {
    if (!onNavigate) return;
    const inPlace = isDesktop()
      ? event.button === 0 || event.button === 1
      : event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
    if (!inPlace) return;
    event.preventDefault();
    onNavigate(path);
  };
  return <a {...anchor} href={path} onClick={open} onAuxClick={open}>{children}</a>;
}
