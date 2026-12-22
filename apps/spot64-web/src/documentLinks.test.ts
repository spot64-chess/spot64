import { describe, expect, it } from 'vitest';
import { documentLinkAction } from './documentLinks';

// The desktop app's address on Windows, and on macOS and Linux, where a URL's `origin` is "null".
describe.each(['http://tauri.localhost', 'tauri://localhost'])('documentLinkAction at %s', app => {
  const page = `${app}/licenses.html`;

  it.each(['./', '/', 'index.html'])('closes the viewer for the way back to the app (%s)', href => {
    expect(documentLinkAction(href, page)).toEqual({ kind: 'close' });
  });

  it.each([
    ['fonts/inter-OFL.txt', '/fonts/inter-OFL.txt'],
    ['THIRD_PARTY_LICENSES.md', '/THIRD_PARTY_LICENSES.md'],
    ['/pieces/NOTICE.txt', '/pieces/NOTICE.txt'],
  ])('opens a bundled file in the viewer (%s)', (href, path) => {
    expect(documentLinkAction(href, page)).toEqual({ kind: 'open', path });
  });

  it.each([
    'https://creativecommons.org/publicdomain/zero/1.0/', 'mailto:someone@example.com', 'tauri://elsewhere/licenses.html',
  ])('never follows a link outside the app, and names its address (%s)', href => {
    expect(documentLinkAction(href, page)).toEqual({ kind: 'outside', address: href });
  });
});
