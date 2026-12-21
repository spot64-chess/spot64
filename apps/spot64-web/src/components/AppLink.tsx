import type { AnchorHTMLAttributes, MouseEvent, ReactNode } from 'react';

type Props = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href' | 'onClick'> & {
  path: string;
  onNavigate?: (path: string) => void;
  children: ReactNode;
};

/**
 * A link to a screen of the app that stays in the app shell on a plain click, without reloading.
 * A modified or middle click, or a copied address, opens it as the browser would.
 */
export function AppLink({ path, onNavigate, children, ...anchor }: Props) {
  return <a {...anchor} href={path} onClick={(event: MouseEvent<HTMLAnchorElement>) => {
    if (!onNavigate || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    onNavigate(path);
  }}>{children}</a>;
}
