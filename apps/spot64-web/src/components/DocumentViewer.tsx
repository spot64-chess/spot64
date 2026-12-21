import { Fragment, useEffect, useRef, useState } from 'react';
import type { AnchorHTMLAttributes, MouseEvent, ReactNode } from 'react';
import { documentLinkAction } from '../documentLinks';
import { isDesktop } from '../platform';
import { errorNotice } from './ErrorNotice';
import { Button, Dialog, LoadingLine, StatusLine } from './Primitives';
import './DocumentViewer.css';

/** A file bundled with the app, such as a licence, and the words its link uses. */
export interface BundledDocument {
  path: string;
  title: string;
}

type LinkProps = Omit<AnchorHTMLAttributes<HTMLAnchorElement>, 'href' | 'onClick' | 'onAuxClick'> & {
  path: string;
  onOpen: (document: BundledDocument) => void;
  children: ReactNode;
};

/**
 * A link to a file bundled with the app. In a browser it opens the file as any link does, and
 * Back returns to the app. The desktop app has no tabs and no Back: there the file would replace
 * the app in its only window, so every left or middle click opens it in the viewer instead.
 */
export function DocumentLink({ path, onOpen, children, ...anchor }: LinkProps) {
  const open = (event: MouseEvent<HTMLAnchorElement>) => {
    if (!isDesktop() || (event.button !== 0 && event.button !== 1)) return;
    event.preventDefault();
    // WebKit does not focus a clicked link; the viewer returns focus here when it closes.
    event.currentTarget.focus();
    onOpen({ path, title: event.currentTarget.textContent ?? path });
  };
  return <a {...anchor} href={path} onClick={open} onAuxClick={open}>{children}</a>;
}

const isPage = (path: string) => path.endsWith('.html');

// The elements a bundled page may use; anything else is shown as its text alone, apart from
// elements whose text is not prose. Headings move two levels down, under the reader's own title.
const HIDDEN_ELEMENTS: Record<string, true> = { script: true, style: true, template: true, noscript: true };
const PAGE_ELEMENTS: Record<string, 'h3' | 'h4' | 'h5' | 'p' | 'ul' | 'ol' | 'li' | 'code' | 'strong' | 'em' | 'sup' | 'address'> = {
  h1: 'h3', h2: 'h4', h3: 'h5', p: 'p', ul: 'ul', ol: 'ol', li: 'li', code: 'code', strong: 'strong', em: 'em',
  sup: 'sup', address: 'address',
};

/** A bundled page's content as React elements in the app's styles; its links go to `onLink`. */
function pageContent(nodes: NodeListOf<ChildNode>, onLink: (href: string, text: string) => void, prefix = ''): ReactNode[] {
  return Array.from(nodes, (node, index) => {
    const key = `${prefix}${index}`;
    if (node.nodeType === Node.TEXT_NODE) return node.textContent;
    if (node.nodeType !== Node.ELEMENT_NODE) return null;
    const element = node as Element;
    if (HIDDEN_ELEMENTS[element.localName]) return null;
    if (element.localName === 'br') return <br key={key} />;
    const children = pageContent(element.childNodes, onLink, `${key}.`);
    const name = element.localName;
    if (name === 'a') {
      const href = element.getAttribute('href') ?? '';
      const text = element.textContent?.trim() ?? '';
      const follow = (event: MouseEvent<HTMLAnchorElement>) => {
        if (event.button !== 0 && event.button !== 1) return;
        event.preventDefault();
        onLink(href, text);
      };
      return <a key={key} href={href} onClick={follow} onAuxClick={follow}>{children}</a>;
    }
    const Tag = PAGE_ELEMENTS[name];
    return Tag ? <Tag key={key}>{children}</Tag> : <Fragment key={key}>{children}</Fragment>;
  });
}

type FileRead = { text: string } | { page: Element } | { error: unknown };

/** A text file's text or a page's content, or why it cannot be read; `null` while it loads. */
function useBundledFile(path: string): FileRead | null {
  const [file, setFile] = useState<{ path: string; read: FileRead } | null>(null);
  useEffect(() => {
    let current = true;
    fetch(path)
      .then(async response => {
        if (!response.ok) throw new Error(`${path} answered ${response.status}`);
        // A server may answer a missing file with the app's own page; that is not the file.
        if (!isPage(path) && response.headers.get('content-type')?.startsWith('text/html')) {
          throw new Error(`${path} answered with a web page instead of the file`);
        }
        const body = await response.text();
        let read: FileRead = { text: body };
        if (isPage(path)) {
          const page = new DOMParser().parseFromString(body, 'text/html');
          // The app's own page, which a server may send for a missing file, is only its mount point.
          if (page.getElementById('root')) throw new Error(`${path} answered with the app instead of the page`);
          read = { page: page.querySelector('main') ?? page.body };
        }
        if (current) setFile({ path, read });
      })
      .catch((error: unknown) => { if (current) setFile({ path, read: { error } }); });
    return () => { current = false; };
  }, [path]);
  return file?.path === path ? file.read : null;
}

function BundledFile({ path, onLink }: { path: string; onLink: (href: string, text: string) => void }) {
  const read = useBundledFile(path);
  if (read === null) return <LoadingLine>Opening the file…</LoadingLine>;
  if ('error' in read) return <StatusLine kind="error">{errorNotice(read.error, 'open this file')}</StatusLine>;
  if ('text' in read) return <pre className="document-viewer__text" tabIndex={0}>{read.text}</pre>;
  return <div className="document-viewer__page" tabIndex={0}>{pageContent(read.page.childNodes, onLink)}</div>;
}

/** A bundled file shown over the current screen; closing it returns there. */
export function DocumentViewer({ document: first, onClose }: { document: BundledDocument; onClose: () => void }) {
  const [shown, setShown] = useState(first);
  const [outside, setOutside] = useState<string | null>(null);
  // Closing puts the player back on the link that opened the viewer. Read during the first
  // render: the dialog's own effect moves focus into it before this component's effects run.
  const [opener] = useState(() => document.activeElement);
  useEffect(() => () => { if (opener instanceof HTMLElement && opener.isConnected) opener.focus(); }, [opener]);
  const followLink = (href: string, text: string) => {
    const action = documentLinkAction(href, new URL(shown.path, window.location.origin).href, window.location.origin);
    if (action.kind === 'close') onClose();
    else if (action.kind === 'outside') setOutside(action.address);
    else {
      setOutside(null);
      setShown({ path: action.path, title: text || action.path });
    }
  };
  // A press on the backdrop lands on the dialog element outside its box. The reader closes only
  // when the press also started there, so a text selection dragged out of the reader keeps it.
  const pressedBackdrop = useRef(false);
  const onBackdrop = (event: MouseEvent<HTMLDialogElement>) => {
    if (event.target !== event.currentTarget) return false;
    const box = event.currentTarget.getBoundingClientRect();
    return event.clientX < box.left || event.clientX > box.right || event.clientY < box.top || event.clientY > box.bottom;
  };
  const pressBackdrop = (event: MouseEvent<HTMLDialogElement>) => { pressedBackdrop.current = onBackdrop(event); };
  const closeOnBackdrop = (event: MouseEvent<HTMLDialogElement>) => {
    if (pressedBackdrop.current && onBackdrop(event)) onClose();
    pressedBackdrop.current = false;
  };
  return <Dialog open title={shown.title} onClose={onClose} className="document-viewer" onMouseDown={pressBackdrop} onClick={closeOnBackdrop}>
    <BundledFile path={shown.path} onLink={followLink} />
    {outside ? <StatusLine className="document-viewer__outside">This link opens outside Spot64: <span className="document-viewer__address">{outside}</span></StatusLine> : null}
    <div className="document-viewer__actions">
      <Button variant="primary" onClick={onClose}>Back to Settings</Button>
      {shown !== first ? <Button onClick={() => { setOutside(null); setShown(first); }}>Back to the licences page</Button> : null}
    </div>
  </Dialog>;
}
