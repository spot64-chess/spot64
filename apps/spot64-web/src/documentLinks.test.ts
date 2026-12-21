import { describe, expect, it } from 'vitest';
import { documentLinkAction } from './documentLinks';

const ORIGIN = 'http://tauri.localhost';
const PAGE = `${ORIGIN}/licenses.html`;

describe('documentLinkAction', () => {
  it.each(['./', '/', 'index.html'])('closes the viewer for the way back to the app (%s)', href => {
    expect(documentLinkAction(href, PAGE, ORIGIN)).toEqual({ kind: 'close' });
  });

  it.each([
    ['fonts/inter-OFL.txt', '/fonts/inter-OFL.txt'],
    ['THIRD_PARTY_LICENSES.md', '/THIRD_PARTY_LICENSES.md'],
    ['/pieces/NOTICE.txt', '/pieces/NOTICE.txt'],
  ])('opens a bundled file in the viewer (%s)', (href, path) => {
    expect(documentLinkAction(href, PAGE, ORIGIN)).toEqual({ kind: 'open', path });
  });

  it('never follows a link outside the app, and names its address', () => {
    const href = 'https://creativecommons.org/publicdomain/zero/1.0/';
    expect(documentLinkAction(href, PAGE, ORIGIN)).toEqual({ kind: 'outside', address: href });
  });
});
