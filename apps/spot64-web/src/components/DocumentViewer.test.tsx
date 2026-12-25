import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import * as platform from '../platform';
import { useState } from 'react';
import { DocumentLink, DocumentViewer, type BundledDocument } from './DocumentViewer';
import { SettingsScreen } from './SettingsScreen';

vi.mock('../platform', async (original) => ({ ...await original<typeof platform>(), isDesktop: vi.fn(() => false) }));

const LICENCE = 'Copyright 2020 The Inter Project Authors\nSIL OPEN FONT LICENSE Version 1.1';
const PAGE = `<!doctype html><html><head><title>Licences</title><style>body { background: white }</style></head><body><main>
  <h1>Spot64 licences</h1>
  <p>Fonts: <a href="fonts/inter-OFL.txt">Inter licence text</a>.</p>
  <p>Textures under <a href="https://creativecommons.org/publicdomain/zero/1.0/">CC0 1.0</a>.</p>
  <script>document.title = 'ran'</script>
  <p><a href="./">Return to Spot64</a></p>
</main></body></html>`;
// A notice page as bundled for one piece set: no <main>, a third-level heading, line breaks.
const NOTICE = `<!doctype html><html><head><link rel="stylesheet" href="x.css"></head><body>
  <h1>Piece set notice</h1><p>Copyright<sup>1</sup> holder<br>All rights reserved.</p><h3>Permission</h3><address>Contact</address>
</body></html>`;
const PAGE_WITH_NOTICE = PAGE.replace('<p><a href="./">', '<p><a href="pieces/set/COPYING.html">Piece set notice</a></p>\n  <p><a href="./">');
const files: Record<string, string> = {
  '/licenses.html': PAGE_WITH_NOTICE, '/fonts/inter-OFL.txt': LICENCE, '/pieces/set/COPYING.html': NOTICE,
};
const MODIFIED = [['Ctrl', { ctrlKey: true }], ['Cmd', { metaKey: true }], ['Shift', { shiftKey: true }], ['Alt', { altKey: true }]] as const;
const dialogMethods = Object.fromEntries((['showModal', 'close'] as const).map(name => [name, Object.getOwnPropertyDescriptor(HTMLDialogElement.prototype, name)]));

beforeEach(() => {
  localStorage.clear();
  // As browsers do, opening a modal moves focus into it.
  Object.defineProperty(HTMLDialogElement.prototype, 'showModal', { configurable: true, value(this: HTMLDialogElement) { this.open = true; this.querySelector('button')?.focus(); } });
  Object.defineProperty(HTMLDialogElement.prototype, 'close', { configurable: true, value(this: HTMLDialogElement) { this.open = false; } });
  vi.stubGlobal('fetch', vi.fn(async (path: string) => new Response(files[path] ?? '', { status: path in files ? 200 : 404 })));
});

afterEach(() => {
  cleanup();
  vi.mocked(platform.isDesktop).mockReturnValue(false);
  vi.unstubAllGlobals();
  for (const [name, descriptor] of Object.entries(dialogMethods)) {
    if (descriptor) Object.defineProperty(HTMLDialogElement.prototype, name, descriptor);
    else Reflect.deleteProperty(HTMLDialogElement.prototype, name);
  }
});

const pageTitle = 'Read licences and board standards';
const interLink = () => screen.getByRole('link', { name: 'Inter licence' });
function FontLink() {
  const [file, setFile] = useState<BundledDocument | null>(null);
  return <>
    <DocumentLink path="/fonts/inter-OFL.txt" onOpen={setFile}>Inter licence</DocumentLink>
    {file ? <DocumentViewer document={file} onClose={() => setFile(null)} /> : null}
  </>;
}

describe('licence links in the browser', () => {
  it.each([['no', {}], ...MODIFIED] as const)('leave a click with %s key held to the browser', (_name, init) => {
    render(<SettingsScreen />);
    const link = screen.getByRole('link', { name: pageTitle });
    expect(link).toHaveAttribute('href', '/licenses.html');
    expect(fireEvent.click(link, init)).toBe(true);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });
});

describe('licence links in the desktop app', () => {
  beforeEach(() => vi.mocked(platform.isDesktop).mockReturnValue(true));

  it.each([['no', {}], ...MODIFIED] as const)('open the file in the reader for a click with %s key held, without leaving the app', async (_name, init) => {
    render(<FontLink />);
    expect(fireEvent.click(interLink(), init)).toBe(false);
    expect(screen.getByRole('dialog', { name: 'Inter licence' })).toBeInTheDocument();
    expect(await screen.findByText(/SIL OPEN FONT LICENSE/)).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith('/fonts/inter-OFL.txt');
  });

  it('opens the reader for a middle click and leaves a right click alone', () => {
    render(<FontLink />);
    expect(fireEvent(interLink(), new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 2 }))).toBe(true);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(fireEvent(interLink(), new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 }))).toBe(false);
    expect(screen.getByRole('dialog', { name: 'Inter licence' })).toBeInTheDocument();
  });

  it.each([
    ['Back to Settings', (dialog: HTMLElement) => fireEvent.click(screen.getByRole('button', { name: 'Back to Settings' })) && dialog],
    ['the close control', () => fireEvent.click(screen.getByRole('button', { name: 'Close dialog' }))],
    ['Escape', (dialog: HTMLElement) => fireEvent(dialog, new Event('cancel', { cancelable: true }))],
    ['a click outside the reader', (dialog: HTMLElement) => {
      dialog.getBoundingClientRect = () => DOMRect.fromRect({ x: 100, y: 100, width: 400, height: 300 });
      fireEvent.mouseDown(dialog, { clientX: 20, clientY: 20 });
      fireEvent.click(dialog, { clientX: 20, clientY: 20 });
    }],
  ])('closes with %s and puts focus back on the link', async (_way, close) => {
    render(<FontLink />);
    fireEvent.click(interLink());
    const dialog = screen.getByRole('dialog', { name: 'Inter licence' });
    await screen.findByText(/SIL OPEN FONT LICENSE/);
    close(dialog);
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(interLink()).toHaveFocus();
  });

  it('stays open for a click inside the reader', async () => {
    render(<FontLink />);
    fireEvent.click(interLink());
    const dialog = screen.getByRole('dialog', { name: 'Inter licence' });
    dialog.getBoundingClientRect = () => DOMRect.fromRect({ x: 100, y: 100, width: 400, height: 300 });
    fireEvent.mouseDown(dialog, { clientX: 200, clientY: 200 });
    fireEvent.click(dialog, { clientX: 200, clientY: 200 });
    expect(dialog).toBeInTheDocument();
  });

  it('stays open when a text selection is dragged out past its edge', async () => {
    render(<FontLink />);
    fireEvent.click(interLink());
    const dialog = screen.getByRole('dialog', { name: 'Inter licence' });
    dialog.getBoundingClientRect = () => DOMRect.fromRect({ x: 100, y: 100, width: 400, height: 300 });
    fireEvent.mouseDown(await screen.findByText(/SIL OPEN FONT LICENSE/), { clientX: 200, clientY: 200 });
    // The release lands outside the reader, so the browser sends the click to the dialog element.
    fireEvent.click(dialog, { clientX: 3, clientY: 3 });
    expect(dialog).toBeInTheDocument();
  });

  it('explains a file that cannot be read, with details, and still closes', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => new Response('', { status: 404 })));
    render(<FontLink />);
    fireEvent.click(interLink());
    const dialog = screen.getByRole('dialog', { name: 'Inter licence' });
    const alert = await within(dialog).findByRole('alert');
    expect(alert).toHaveTextContent("Couldn't open this file.");
    fireEvent.click(within(alert).getByRole('button', { name: 'Details' }));
    expect(alert).toHaveTextContent('/fonts/inter-OFL.txt answered 404');
    fireEvent.click(screen.getByRole('button', { name: 'Back to Settings' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
  });

  it.each([
    ['a text file', 'Inter licence', '/fonts/inter-OFL.txt', 'answered with a web page instead of the file'],
    ['the licences page', pageTitle, '/licenses.html', 'answered with the app instead of the page'],
  ])('explains %s answered by the app page a server falls back to', async (_kind, name, path, detail) => {
    const appPage = '<!doctype html><html><body><div id="root"></div></body></html>';
    vi.stubGlobal('fetch', vi.fn(async () => new Response(appPage, { headers: { 'content-type': 'text/html; charset=utf-8' } })));
    render(name === pageTitle ? <SettingsScreen /> : <FontLink />);
    fireEvent.click(screen.getByRole('link', { name }));
    const alert = await within(screen.getByRole('dialog', { name })).findByRole('alert');
    expect(alert).toHaveTextContent("Couldn't open this file.");
    fireEvent.click(within(alert).getByRole('button', { name: 'Details' }));
    expect(alert).toHaveTextContent(`${path} ${detail}`);
  });

  const openPage = async () => {
    render(<SettingsScreen />);
    fireEvent.click(screen.getByRole('link', { name: pageTitle }));
    const dialog = screen.getByRole('dialog', { name: pageTitle });
    await within(dialog).findByRole('heading', { name: 'Spot64 licences', level: 3 });
    return dialog;
  };

  it('shows the licences page in the app, without its own styles or scripts', async () => {
    const dialog = await openPage();
    expect(dialog.querySelector('iframe, style, script')).toBeNull();
    expect(dialog).not.toHaveTextContent('document.title');
    expect(within(dialog).getByText(/Textures under/)).toBeInTheDocument();
  });

  it('opens a bundled file from the page in the reader, with a way back to the page', async () => {
    const dialog = await openPage();
    expect(fireEvent.click(within(dialog).getByRole('link', { name: 'Inter licence text' }))).toBe(false);
    expect(screen.getByRole('dialog', { name: 'Inter licence text' })).toBeInTheDocument();
    expect(await screen.findByText(/SIL OPEN FONT LICENSE/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Back to the licences page' }));
    expect(await screen.findByRole('heading', { name: 'Spot64 licences', level: 3 })).toBeInTheDocument();
  });

  it('opens a bundled file from the page where the WebView reports a null origin', async () => {
    vi.stubGlobal('location', { ...window.location, origin: 'null', protocol: 'tauri:', host: 'localhost', href: 'tauri://localhost/settings' });
    const dialog = await openPage();
    fireEvent.click(within(dialog).getByRole('link', { name: 'Inter licence text' }));
    expect(screen.getByRole('dialog', { name: 'Inter licence text' })).toBeInTheDocument();
    expect(await screen.findByText(/SIL OPEN FONT LICENSE/)).toBeInTheDocument();
  });

  it('opens a bundled page without a main element, in the reader', async () => {
    const dialog = await openPage();
    fireEvent.click(within(dialog).getByRole('link', { name: 'Piece set notice' }));
    const notice = screen.getByRole('dialog', { name: 'Piece set notice' });
    expect(await within(notice).findByRole('heading', { name: 'Permission', level: 5 })).toBeInTheDocument();
    expect(within(notice).getByText(/All rights reserved/)).toBeInTheDocument();
    expect(within(notice).queryByRole('alert')).not.toBeInTheDocument();
  });

  it('names a link outside the app instead of following it', async () => {
    const dialog = await openPage();
    expect(fireEvent.click(within(dialog).getByRole('link', { name: 'CC0 1.0' }))).toBe(false);
    expect(within(dialog).getByRole('status')).toHaveTextContent('Open this link separately: https://creativecommons.org/publicdomain/zero/1.0/');
    expect(screen.getByRole('dialog', { name: pageTitle })).toBeInTheDocument();
  });

  it("closes from the page's own way back to the app", async () => {
    const dialog = await openPage();
    fireEvent.click(within(dialog).getByRole('link', { name: 'Return to Spot64' }));
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: pageTitle })).toHaveFocus();
  });
});
