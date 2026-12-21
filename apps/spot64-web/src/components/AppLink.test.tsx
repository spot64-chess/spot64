import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as platform from '../platform';
import { AppLink } from './AppLink';

vi.mock('../platform', async (original) => ({ ...await original<typeof platform>(), isDesktop: vi.fn(() => false) }));

const MODIFIED = [
  ['Ctrl', { ctrlKey: true }], ['Cmd', { metaKey: true }], ['Shift', { shiftKey: true }], ['Alt', { altKey: true }],
] as const;

function link(navigate?: (path: string) => void) {
  render(<AppLink path="/games" onNavigate={navigate}>Your games</AppLink>);
  return screen.getByRole('link', { name: 'Your games' });
}

describe('AppLink in a browser', () => {
  beforeEach(() => vi.mocked(platform.isDesktop).mockReturnValue(false));

  it('opens a plain click in the app, without the browser loading the address', () => {
    const navigate = vi.fn();
    const games = link(navigate);
    expect(games).toHaveAttribute('href', '/games');
    expect(fireEvent.click(games)).toBe(false);
    expect(navigate).toHaveBeenCalledWith('/games');
  });

  it.each(MODIFIED)('leaves a %s click to the browser, so it can open a new tab or window', (_name, init) => {
    const navigate = vi.fn();
    expect(fireEvent.click(link(navigate), init)).toBe(true);
    expect(navigate).not.toHaveBeenCalled();
  });

  it('leaves a middle click to the browser', () => {
    const navigate = vi.fn();
    expect(fireEvent(link(navigate), new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 }))).toBe(true);
    expect(navigate).not.toHaveBeenCalled();
  });

  it('is a plain link where the screen has no way to navigate', () => {
    expect(fireEvent.click(link())).toBe(true);
  });
});

describe('AppLink in the desktop app', () => {
  beforeEach(() => vi.mocked(platform.isDesktop).mockReturnValue(true));

  it.each([['no', {}], ...MODIFIED] as const)('opens a click with %s key held in place, so the window does not reload the app', (_name, init) => {
    const navigate = vi.fn();
    expect(fireEvent.click(link(navigate), init)).toBe(false);
    expect(navigate).toHaveBeenCalledWith('/games');
  });

  it('opens a middle click in place', () => {
    const navigate = vi.fn();
    expect(fireEvent(link(navigate), new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 1 }))).toBe(false);
    expect(navigate).toHaveBeenCalledWith('/games');
  });

  it('leaves a right click to the window, for its menu', () => {
    const navigate = vi.fn();
    expect(fireEvent(link(navigate), new MouseEvent('auxclick', { bubbles: true, cancelable: true, button: 2 }))).toBe(true);
    expect(navigate).not.toHaveBeenCalled();
  });
});
