/// <reference types="node" />
import { readdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterAll, beforeAll, describe, expect, it } from 'vitest';
import { createElement } from 'react';
import { cleanup, render } from '@testing-library/react';
import { BOARD_THEME_OPTIONS } from './boardAppearance';
import { BoardVisualizations } from './components/BoardVisualizations';

// #254: a hint mark and a last-move mark draw two solid rings. On every board, in both
// themes, one of the rings reaches the UI standard's 3:1 non-text contrast against the
// square under it: the light ring on dark squares, the dark ring on light ones.
// The colours come from the real sheets, so a token change that drops below 3:1 fails.

const MINIMUM = 3;
type Rgba = [number, number, number, number];

function parse(value: string): Rgba {
  const text = value.trim();
  const hex = /^#([\da-f]{6})$/i.exec(text);
  if (hex) return [0, 2, 4].map(start => parseInt(hex[1].slice(start, start + 2), 16)).concat(1) as Rgba;
  const rgb = /^rgba?\(\s*([\d.]+)[\s,]+([\d.]+)[\s,]+([\d.]+)(?:[\s,/]+([\d.]+))?\s*\)$/i.exec(text);
  expect(rgb, `colour ${text}`).not.toBeNull();
  return [Number(rgb![1]), Number(rgb![2]), Number(rgb![3]), rgb![4] === undefined ? 1 : Number(rgb![4])];
}

/** The colour seen where a (possibly translucent) colour lies over an opaque square. */
function over([r, g, b, a]: Rgba, [sr, sg, sb]: Rgba): Rgba {
  return [r * a + sr * (1 - a), g * a + sg * (1 - a), b * a + sb * (1 - a), 1];
}

function luminance([r, g, b]: Rgba): number {
  const linear = (channel: number) => {
    const value = channel / 255;
    return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
  };
  return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
}

function contrast(a: Rgba, b: Rgba): number {
  const [x, y] = [luminance(a), luminance(b)];
  return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05);
}

const sheets = ['tokens.css', 'components/boardMaterials.generated.css'];
let style: HTMLStyleElement;

beforeAll(() => {
  // Vitest stubs CSS imports; apply the real sheets and read the resulting custom properties.
  style = document.createElement('style');
  style.textContent = sheets.map(path => readFileSync(join(__dirname, path), 'utf8')).join('\n');
  document.head.append(style);
});

afterAll(() => {
  style.remove();
  delete document.documentElement.dataset.boardTheme;
  delete document.documentElement.dataset.appearance;
});

describe.each(['light', 'dark'])('%s theme', appearance => {
  it.each(BOARD_THEME_OPTIONS.map(option => [option.value, option.material]))('a mark on %s (%s) stands out on both squares', board => {
    document.documentElement.dataset.appearance = appearance;
    document.documentElement.dataset.boardTheme = board;
    const read = (token: string) => getComputedStyle(document.documentElement).getPropertyValue(token);
    const rings = { halo: parse(read('--board-mark-halo')), ring: parse(read('--board-mark-ring')) };
    // The rings must differ from each other as much as from the squares, or they read as one band.
    expect(contrast(over(rings.halo, rings.ring), over(rings.ring, rings.halo)), 'halo against ring').toBeGreaterThanOrEqual(MINIMUM);
    for (const square of ['light', 'dark']) {
      const colour = parse(read(`--board-${square}`));
      expect(colour[3], `--board-${square} is opaque`).toBe(1);
      const best = Math.max(...Object.values(rings).map(ring => contrast(over(ring, colour), colour)));
      expect(best, `${board} ${square} square, ${appearance} theme`).toBeGreaterThanOrEqual(MINIMUM);
    }
  });
});

it('only tokens.css sets the ring colours, so no page or board can override them', () => {
  const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap(entry =>
    entry.isDirectory() ? files(join(dir, entry.name)) : entry.name.endsWith('.css') ? [join(dir, entry.name)] : []);
  const setters = files(__dirname).filter(path => /--board-mark-(halo|ring)\s*:/.test(readFileSync(path, 'utf8')));
  expect(setters.map(path => path.slice(__dirname.length + 1))).toEqual(['tokens.css']);
});

it('the last move, selected square and check draw the light ring at its edge and the dark ring inside it', () => {
  const css = readFileSync(join(__dirname, 'components/Board.css'), 'utf8');
  const rule = /\.coach-board cg-board square\.last-move,\s*\.coach-board cg-board square\.selected,\s*\.coach-board cg-board square\.check \{([^}]*)\}/.exec(css)?.[1] ?? '';
  expect(rule).toMatch(/box-shadow:\s*inset 0 0 0 2px var\(--board-mark-halo\),\s*inset 0 0 0 4px var\(--board-mark-ring\)/);
});

it('a hint mark on a square or a piece draws the same two rings', () => {
  const { container } = render(createElement(BoardVisualizations, {
    fen: '4k3/8/8/8/8/5N2/8/4K3 w - - 0 1', orientation: 'white', visualizations: [
      { command: 'highlight_square', description: 'Consider your knight on f3.', square: 'f3' },
      { command: 'highlight_piece', description: 'King', square: 'e1' },
    ],
  }));
  const rings = (square: string) => [...container.querySelectorAll(`[data-square="${square}"] [data-ring]`)]
    .map(ring => [ring.getAttribute('data-ring'), ring.getAttribute('stroke'), ring.getAttribute('stroke-width')]);
  // On a square, each stroke is clipped to its inner half: 2 px of light ring at the edge over 4 px of dark ring.
  expect(rings('f3')).toEqual([['ring', 'var(--board-mark-ring)', '8'], ['halo', 'var(--board-mark-halo)', '4']]);
  // Round a piece, the dark ring lies along the middle of the wider light ring.
  expect(rings('e1')).toEqual([['halo', 'var(--board-mark-halo)', '1.6'], ['ring', 'var(--board-mark-ring)', '0.8']]);
  cleanup();
});
