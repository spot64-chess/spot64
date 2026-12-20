import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { Chess } from 'chess.js';
import { CoachBoard } from './CoachBoard';
import { BoardVisualizations } from './BoardVisualizations';
import { PLAYBACK_START_MS, PLAYBACK_STEP_MS } from './LinePlayback';
import type { Visualization } from '../api/types';

/** A command from a newer server, which this client does not know. */
const future = (description: string) => ({ command: 'future_command', description }) as unknown as Visualization;

const ground = vi.hoisted(() => ({ set: vi.fn(), destroy: vi.fn(), redrawAll: vi.fn() }));
vi.mock('chessground', () => ({ Chessground: vi.fn(() => ground) }));
afterEach(() => { cleanup(); vi.clearAllMocks(); });
describe('board visualizations', () => {
  it('draws numbered arrows and square, piece and defence overlays', () => {
    const { container } = render(<BoardVisualizations fen={new Chess().fen()} orientation="white" visualizations={[
      { command: 'draw_arrow', description: 'First', origin: 'e2', target: 'e4' },
      { command: 'draw_arrow', description: 'Second', origin: 'd2', target: 'd4' },
      { command: 'highlight_square', description: 'Square', square: 'e4' },
      { command: 'highlight_piece', description: 'Piece', square: 'g1' },
      { command: 'draw_defence_map', description: 'Defended', square: 'e4' },
      { command: 'draw_defence_map', description: 'Defended', square: 'd4' },
    ]} />);
    expect(screen.getByLabelText('1: First')).toBeTruthy();
    expect(screen.getByLabelText('2: Second')).toBeTruthy();
    expect(container.querySelectorAll('line')).toHaveLength(2);
    expect(container.querySelectorAll('[data-square] > rect[fill="var(--board-mark)"]')).toHaveLength(1);
    expect(screen.getByLabelText('Piece').querySelector('circle')).toBeTruthy();
  });
  it('marks every square of a highlight_region from the side shown', () => {
    const region: Visualization[] = [{ command: 'highlight_region', description: 'Centre', squares: ['d4', 'e4', 'd5', 'e5'] }];
    const view = render(<BoardVisualizations fen={new Chess().fen()} orientation="white" visualizations={region} />);
    const corners = () => [...screen.getByLabelText('Centre').querySelectorAll('[data-square] > rect[fill="var(--board-mark)"]')]
      .map(rect => `${rect.getAttribute('x')},${rect.getAttribute('y')}`);
    expect(corners()).toEqual(['37.5,50', '50,50', '37.5,37.5', '50,37.5']);
    view.rerender(<BoardVisualizations fen={new Chess().fen()} orientation="black" visualizations={region} />);
    expect(corners()).toEqual(['50,37.5', '37.5,37.5', '50,50', '37.5,50']);
  });
  it('draws a region square with the same tint, ring and halo as a highlighted square', () => {
    const mark = (visualization: Visualization) => {
      const { container, unmount } = render(<BoardVisualizations fen={new Chess().fen()} orientation="white"
        visualizations={[visualization]} />);
      // The clip id holds React's per-render id; everything else must match.
      const markup = container.querySelector('[data-square="e4"]')!.outerHTML.replace(/id="[^"]*"|url\(#[^)]*\)/g, '');
      unmount();
      return markup;
    };
    const region = mark({ command: 'highlight_region', description: 'Mark', squares: ['e4'] });
    expect(region).toContain('data-ring="ring"');
    expect(region).toContain('data-ring="halo"');
    expect(region).toBe(mark({ command: 'highlight_square', description: 'Mark', squares: ['e4'] }));
  });
  it('draws friendly defenders with orientation-correct coordinates', () => {
    const fen = '4k3/8/8/8/4P3/3P4/8/4K3 w - - 0 1';
    const visualizations: Visualization[] = [{ command: 'draw_defence_map', description: 'Defence', square: 'e4' }];
    const view = render(<BoardVisualizations fen={fen} orientation="white" visualizations={visualizations} />);
    const arrow = screen.getByLabelText('Defender d3 to e4');
    expect(arrow.getAttribute('x1')).toBe('43.75');
    expect(arrow.getAttribute('y1')).toBe('68.75');
    expect(arrow.getAttribute('x2')).toBe('56.25');
    view.rerender(<BoardVisualizations fen={fen} orientation="black" visualizations={visualizations} />);
    expect(screen.getByLabelText('Defender d3 to e4').getAttribute('x1')).toBe('56.25');
    expect(screen.getByLabelText('Defender d3 to e4').getAttribute('y1')).toBe('31.25');
  });
  it('renders no defence arrows for empty or undefended squares', () => {
    const { container } = render(<BoardVisualizations fen="4k3/8/8/8/4P3/8/8/4K3 w - - 0 1"
      orientation="white" visualizations={[
        { command: 'draw_defence_map', description: 'Empty', square: 'd4' },
        { command: 'draw_defence_map', description: 'Empty', square: 'e4' },
      ]} />);
    expect(container.querySelectorAll('line')).toHaveLength(0);
  });
  it('excludes a pinned defender that cannot legally recapture', () => {
    const { container } = render(<BoardVisualizations fen="k3r3/8/8/8/2P5/4N3/8/4K3 w - - 0 1"
      orientation="white" visualizations={[{ command: 'draw_defence_map', description: 'Pinned', square: 'c4' }]} />);
    expect(container.querySelectorAll('line')).toHaveLength(0);
  });
  it('labels all three candidate arrows separately even when their origin is shared', () => {
    const { container } = render(<BoardVisualizations fen={new Chess().fen()} orientation="white" visualizations={[
      { command: 'draw_arrow', description: 'First', origin: 'g1', target: 'f3' },
      { command: 'draw_arrow', description: 'Second', origin: 'g1', target: 'h3' },
      { command: 'draw_arrow', description: 'Third', origin: 'b1', target: 'c3' },
    ]} />);
    expect([...container.querySelectorAll('text')].map(text => text.textContent)).toEqual(['1', '2', '3']);
    expect(['1: First', '2: Second', '3: Third'].map(label => screen.getByLabelText(label))).toHaveLength(3);
    const positions = [...container.querySelectorAll('text')].map(text => `${text.getAttribute('x')},${text.getAttribute('y')}`);
    expect(new Set(positions).size).toBe(3);
  });
  it('shows description paragraphs only for commands not rendered on the board', () => {
    const { container } = render(<CoachBoard fen={new Chess().fen()} onMove={vi.fn()} visualizations={[
      { command: 'draw_arrow', description: 'Arrow description', origin: 'g1', target: 'f3' },
      { command: 'highlight_square', description: 'Square description', square: 'e4' },
      { command: 'highlight_piece', description: 'Piece description', square: 'g1' },
      { command: 'highlight_region', description: 'Region description', squares: ['d4', 'e4'] },
      { command: 'draw_defence_map', description: 'Defence description', square: 'e2' },
      { command: 'animate_line', description: 'Animation description', moves: ['e2e4'] },
      future('Unsupported description'),
    ]} />);
    expect([...container.querySelectorAll('.board-visualization-description')].map(paragraph => paragraph.textContent)).toEqual(['Animation description', 'Unsupported description']);
    expect(screen.getByRole('group', { name: 'Example: Animation description' })).toHaveTextContent('Play example');
  });
  it('previews animate_line without moving and retains unknown descriptions', async () => {
    const fen = new Chess().fen();
    const onMove = vi.fn();
    const { container } = render(<CoachBoard fen={fen} onMove={onMove} visualizations={[
      { command: 'animate_line', description: 'Explore', moves: ['e2e4', 'e7e5'] },
      { command: 'draw_arrow', description: '1. Nf3', origin: 'g1', target: 'f3' },
      future('Readable fallback'),
    ]} />);
    expect(screen.getByText('Readable fallback')).toBeTruthy();
    fireEvent.click(screen.getByRole('button', { name: 'Next move' }));
    const expected = new Chess(); expected.move('e4');
    await waitFor(() => expect(ground.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: expected.fen() })));
    expect(container.querySelector('.board-visualizations line')).toHaveAttribute('stroke', 'var(--annotation-best)');
    expect(screen.getByRole('list', { name: 'Board annotations' })).toHaveTextContent('Main move: 1. Nf3');
    fireEvent.click(screen.getByRole('button', { name: 'Next move' })); expected.move('e5');
    await waitFor(() => expect(ground.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: expected.fen() })));
    fireEvent.click(screen.getByText('Return to original position'));
    await waitFor(() => expect(ground.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen })));
    expect(onMove).not.toHaveBeenCalled();
  });
});

describe('several example lines on one board', () => {
  it('starting line B stops line A, and only the active line shows its bar', async () => {
    vi.useFakeTimers();
    try {
      const fen = new Chess().fen();
      render(<CoachBoard fen={fen} onMove={vi.fn()} visualizations={[
        { command: 'animate_line', description: 'Line A', moves: ['e2e4', 'e7e5', 'g1f3'] },
        { command: 'animate_line', description: 'Line B', moves: ['d2d4', 'd7d5'] },
      ]} />);
      const lineA = screen.getByRole('group', { name: 'Example: Line A' });
      const lineB = screen.getByRole('group', { name: 'Example: Line B' });
      const within = (group: HTMLElement, name: string) => [...group.querySelectorAll('button')].find(item => item.textContent === name)!;
      fireEvent.click(within(lineA, 'Play example'));
      act(() => { vi.advanceTimersByTime(PLAYBACK_START_MS); });
      expect(lineA).toHaveTextContent('Move 1 of 3: e4.');
      fireEvent.click(within(lineB, 'Next move'));
      expect(lineB).toHaveTextContent('Move 1 of 2: d4.');
      expect(lineA).toHaveTextContent('3-move example.');
      expect(lineA).not.toHaveAttribute('data-active');
      expect(lineB).toHaveAttribute('data-active', 'true');
      expect(screen.getAllByText('Return to original position')).toHaveLength(1);
      // Line A's timer is gone: the board keeps line B's position.
      act(() => { vi.advanceTimersByTime(PLAYBACK_STEP_MS * 4); });
      const expected = new Chess(); expected.move('d4');
      expect(ground.set).toHaveBeenLastCalledWith(expect.objectContaining({ fen: expected.fen() }));
    } finally { vi.useRealTimers(); }
  });
});
