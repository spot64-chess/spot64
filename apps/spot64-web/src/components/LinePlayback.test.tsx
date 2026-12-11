import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { StrictMode, useRef, useState } from 'react';
import { LinePlayback, PLAYBACK_START_MS, PLAYBACK_STEP_MS, ROOM } from './LinePlayback';
import type { PlaybackFrame } from './playbackFrames';

const FEN = '1b2k3/8/8/4N3/8/8/8/3QK3 w - - 0 1';
const MOVES = ['d1d4', 'e8e7', 'e1f2'];

beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { cleanup(); vi.useRealTimers(); });

function Harness({ onFrame }: { onFrame: (frame: PlaybackFrame | null) => void }) {
  const [shown, setShown] = useState<PlaybackFrame | null>(null);
  return <>
    <LinePlayback fen={FEN} moves={MOVES} explanation="Qd4 defends the knight on e5." label="Line 1" active={shown !== null}
      onFrame={frame => { setShown(frame); onFrame(frame); }} />
    <button type="button" onClick={() => { setShown(null); onFrame(null); }}>Back to the game</button>
  </>;
}

const group = () => screen.getByRole('group', { name: 'Example: Line 1' });
const button = (name: string) => screen.getByRole('button', { name });
const advance = (ms: number) => act(() => { vi.advanceTimersByTime(ms); });

describe('LinePlayback', () => {
  it('plays, stops where the example makes its point, and continues', () => {
    const onFrame = vi.fn();
    render(<Harness onFrame={onFrame} />);
    expect(group()).toHaveTextContent('3-move example.');
    fireEvent.click(button('Play example'));
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 0, fen: FEN }));
    expect(button('Pause')).toBeTruthy();
    advance(PLAYBACK_START_MS);
    // Qd4 is played, then the example waits on the knight and its new defender.
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 1, san: 'Qd4',
      marks: [expect.objectContaining({ command: 'highlight_piece', squares: ['d4', 'e5'], pulse: true })] }));
    expect(group()).toHaveTextContent('Move 1 of 3: Qd4. The queen on d4 now defends the knight on e5. Paused here. Continue to see the rest.');
    advance(PLAYBACK_STEP_MS * 3);
    expect(onFrame).toHaveBeenCalledTimes(2);
    fireEvent.click(button('Continue'));
    advance(PLAYBACK_STEP_MS);
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 2, san: 'Ke7' }));
    advance(PLAYBACK_STEP_MS);
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 3, san: 'Kf2' }));
    expect(button('Play example')).toBeTruthy();
    expect(button('Next move')).toBeDisabled();
  });

  it('pauses, steps both ways and replays from the beginning', () => {
    const onFrame = vi.fn();
    render(<Harness onFrame={onFrame} />);
    expect(button('Previous move')).toBeDisabled();
    fireEvent.click(button('Next move'));
    fireEvent.click(button('Next move'));
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 2, moves: ['d1d4', 'e8e7'] }));
    fireEvent.click(button('Previous move'));
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 1 }));
    fireEvent.click(button('Continue'));
    fireEvent.click(button('Pause'));
    advance(PLAYBACK_STEP_MS * 2);
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 1 }));
    fireEvent.click(button('Replay'));
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 0, fen: FEN }));
    advance(PLAYBACK_START_MS);
    expect(onFrame).toHaveBeenLastCalledWith(expect.objectContaining({ step: 1 }));
  });

  it('stops and forgets its step when the board goes back to the game', () => {
    const onFrame = vi.fn();
    render(<Harness onFrame={onFrame} />);
    fireEvent.click(button('Play example'));
    fireEvent.click(button('Back to the game'));
    advance(PLAYBACK_STEP_MS * 4);
    expect(onFrame).toHaveBeenLastCalledWith(null);
    expect(group()).toHaveTextContent('3-move example.');
    expect(button('Play example')).toBeTruthy();
  });

  // Game Review: the example and the key-moment lesson board share the side panel; the review board it drives is outside.
  function ReviewLayout({ retry, withBoard = true }: { retry: 'none' | 'open' | 'closed'; withBoard?: boolean }) {
    const board = useRef<HTMLDivElement>(null);
    return <main>
      <div className="analysis-desk__board"><div ref={board} className="coach-board__frame" data-testid="review-board" /></div>
      <div className="analysis-desk__panel">
        <section><LinePlayback fen={FEN} moves={MOVES} label="Line 1" active board={withBoard ? board : undefined} onFrame={vi.fn()} /></section>
        {retry !== 'none' && <div role="region" hidden={retry === 'closed'}><div className="coach-board__frame" data-testid="lesson-board" /></div>}
      </div>
    </main>;
  }
  function onPhone() {
    vi.stubGlobal('scrollBy', vi.fn());
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(max-width: 959px)', media: query,
      onchange: null, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn() }));
    const scrolled: Element[] = [];
    // jsdom has no scrollIntoView.
    Element.prototype.scrollIntoView ??= () => undefined;
    vi.spyOn(Element.prototype, 'scrollIntoView').mockImplementation(function (this: Element) { scrolled.push(this); });
    return scrolled;
  }
  const outOfView = (element: HTMLElement) => {
    // jsdom lays nothing out: put the board above the window, as after scrolling down to the explanation.
    element.getBoundingClientRect = () => ({ top: -1900, bottom: -1500, left: 0, right: 0, width: 0, height: 400, x: 0, y: -1900, toJSON: () => ({}) });
  };

  it.each(['none', 'open', 'closed'] as const)('on a phone, brings the board it drives into view with retry %s, also on Continue', retry => {
    const scrolled = onPhone();
    render(<ReviewLayout retry={retry} />);
    const review = screen.getByTestId('review-board');
    outOfView(review);
    if (retry !== 'none') outOfView(screen.getByTestId('lesson-board'));
    fireEvent.click(button('Next move'));
    expect(scrolled).toEqual([review]);
    fireEvent.click(button('Continue'));
    expect(scrolled).toEqual([review, review]);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('scrolls nothing when the caller gives no board', () => {
    const scrolled = onPhone();
    render(<ReviewLayout retry="open" withBoard={false} />);
    outOfView(screen.getByTestId('review-board'));
    outOfView(screen.getByTestId('lesson-board'));
    fireEvent.click(button('Next move'));
    fireEvent.click(button('Continue'));
    expect(scrolled).toEqual([]);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('on a phone, gives the page room for the fixed bar only while the example is active', () => {
    onPhone();
    const height = vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
      { top: 0, bottom: 120, left: 0, right: 0, width: 0, height: 120, x: 0, y: 0, toJSON: () => ({}) });
    const onFrame = vi.fn();
    render(<Harness onFrame={onFrame} />);
    const room = () => document.documentElement.style.getPropertyValue(ROOM);
    expect(room()).toBe('');
    fireEvent.click(button('Next move'));
    expect(room()).toBe('120px');
    fireEvent.click(button('Back to the game'));
    expect(room()).toBe('');
    height.mockRestore();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  // A lesson example and a review example on one page (#206): one plays at a time, and only it owns the room.
  function Example({ label, height, onStop }: { label: string; height: number; onStop: () => void }) {
    const [shown, setShown] = useState(false);
    return <div data-height={height}>
      <LinePlayback fen={FEN} moves={MOVES} label={label} active={shown} onFrame={() => setShown(true)} onStop={() => { setShown(false); onStop(); }} />
      <button type="button" onClick={() => setShown(false)}>{`Stop ${label}`}</button>
    </div>;
  }
  it('on a phone, starting one example stops the other, and only the playing example owns the room', () => {
    onPhone();
    vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockImplementation(function (this: HTMLElement) {
      const height = Number(this.closest<HTMLElement>('[data-height]')?.dataset.height ?? 0);
      return { top: 0, bottom: height, left: 0, right: 0, width: 0, height, x: 0, y: 0, toJSON: () => ({}) };
    });
    const lessonStop = vi.fn();
    const reviewStop = vi.fn();
    render(<><Example label="Lesson" height={100} onStop={lessonStop} /><Example label="You played" height={140} onStop={reviewStop} /></>);
    const lesson = screen.getByRole('group', { name: 'Example: Lesson' });
    const review = screen.getByRole('group', { name: 'Example: You played' });
    const next = (example: HTMLElement) => fireEvent.click(within(example).getByRole('button', { name: 'Next move' }));
    const room = () => document.documentElement.style.getPropertyValue(ROOM);
    const active = () => screen.getAllByRole('group').filter(group => group.dataset.active).map(group => group.getAttribute('aria-label'));

    next(lesson);
    expect(active()).toEqual(['Example: Lesson']);
    expect(room()).toBe('100px');
    next(review);
    expect(lessonStop).toHaveBeenCalledTimes(1);
    expect(active()).toEqual(['Example: You played']);
    expect(lesson).toHaveTextContent('3-move example.');
    expect(review).toHaveTextContent('Move 1 of 3: Qd4.');
    expect(room()).toBe('140px');
    // Back to the lesson: the review example stops, and the room is the lesson bar's.
    next(lesson);
    expect(reviewStop).toHaveBeenCalledTimes(1);
    expect(active()).toEqual(['Example: Lesson']);
    expect(room()).toBe('100px');
    // A stopped example cannot remove the room of the one that plays.
    fireEvent.click(button('Stop You played'));
    expect(room()).toBe('100px');
    fireEvent.click(button('Stop Lesson'));
    expect(active()).toEqual([]);
    expect(room()).toBe('');
    expect(lessonStop).toHaveBeenCalledTimes(1);
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('a preview stays active through React\'s StrictMode remount', () => {
    render(<StrictMode><LinePlayback fen={FEN} moves={MOVES} label="Line 1" initialStep={1} active onFrame={vi.fn()} /></StrictMode>);
    expect(group()).toHaveAttribute('data-active', 'true');
    expect(group()).toHaveTextContent('Move 1 of 3: Qd4.');
  });

  it('opens at a preview step and shows nothing for a line without moves', () => {
    const onFrame = vi.fn();
    const { rerender } = render(<LinePlayback fen={FEN} moves={MOVES} label="Line 1" initialStep={1} active onFrame={onFrame} />);
    expect(onFrame).toHaveBeenCalledWith(expect.objectContaining({ step: 1 }));
    expect(group()).toHaveTextContent('Move 1 of 3: Qd4.');
    rerender(<LinePlayback fen={FEN} moves={[]} label="Line 1" active onFrame={onFrame} />);
    expect(screen.queryByRole('group', { name: 'Example: Line 1' })).toBeNull();
  });

  it('with reduced motion, only a step-only example drops Play; other examples keep it', () => {
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query === '(prefers-reduced-motion: reduce)', media: query,
      onchange: null, addListener: vi.fn(), removeListener: vi.fn(), addEventListener: vi.fn(), removeEventListener: vi.fn(), dispatchEvent: vi.fn() }));
    const { rerender } = render(<LinePlayback fen={FEN} moves={MOVES} label="Line 1" active onFrame={vi.fn()} />);
    expect(button('Play example')).toBeTruthy();
    rerender(<LinePlayback fen={FEN} moves={MOVES} label="Line 1" active stepOnlyWhenReducedMotion onFrame={vi.fn()} />);
    expect(within(group()).queryByRole('button', { name: 'Play example' })).toBeNull();
    expect(button('Next move')).toBeTruthy();
    vi.unstubAllGlobals();
  });
});
