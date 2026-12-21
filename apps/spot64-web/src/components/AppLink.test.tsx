import { fireEvent, render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { AppLink } from './AppLink';

describe('AppLink', () => {
  it('opens a plain click in the app, without the browser loading the address', () => {
    const navigate = vi.fn();
    render(<AppLink path="/games" onNavigate={navigate}>Your games</AppLink>);
    const link = screen.getByRole('link', { name: 'Your games' });
    expect(link).toHaveAttribute('href', '/games');
    expect(fireEvent.click(link)).toBe(false);
    expect(navigate).toHaveBeenCalledWith('/games');
  });

  it.each([
    ['Ctrl', { ctrlKey: true }], ['Cmd', { metaKey: true }], ['Shift', { shiftKey: true }], ['Alt', { altKey: true }], ['middle', { button: 1 }],
  ] as const)('leaves a %s click to the browser, so it can open a new tab or window', (_name, init) => {
    const navigate = vi.fn();
    render(<AppLink path="/games" onNavigate={navigate}>Your games</AppLink>);
    expect(fireEvent.click(screen.getByRole('link', { name: 'Your games' }), init)).toBe(true);
    expect(navigate).not.toHaveBeenCalled();
  });

  it('is a plain link where the screen has no way to navigate', () => {
    render(<AppLink path="/games">Your games</AppLink>);
    expect(fireEvent.click(screen.getByRole('link', { name: 'Your games' }))).toBe(true);
  });
});
