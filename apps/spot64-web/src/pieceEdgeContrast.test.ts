/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, expect, it } from 'vitest';
import { DEFAULT_BOARD_APPEARANCE } from './boardAppearance';

// #51: the edge of a Satin Wood White piece is its dark outline. It must stand out
// from both squares of the default Green and buff board at the 3:1 non-text level.
const WHITE = ['wK', 'wQ', 'wR', 'wB', 'wN', 'wP'];
const PIECE_DIR = join(__dirname, '../public/pieces/satin-wood');

function linear(channel: number): number {
  const value = channel / 255;
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

function luminance(hex: string): number {
  expect(hex).toMatch(/^#[\da-f]{6}$/i);
  const [r, g, b] = [1, 3, 5].map(start => linear(parseInt(hex.slice(start, start + 2), 16)));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

function contrast(a: string, b: string): number {
  const [dark, light] = [luminance(a), luminance(b)].sort((x, y) => x - y);
  return (light + 0.05) / (dark + 0.05);
}

/**
 * The line on the piece's silhouette: the last stroked path that traces the wood-filled body, so it is drawn on top.
 * A wider light stroke under the body only shows as a thin rim outside it.
 */
function outline(name: string): string {
  const svg = new DOMParser().parseFromString(readFileSync(join(PIECE_DIR, `${name}.svg`), 'utf8'), 'image/svg+xml');
  const paths = [...svg.querySelectorAll('path')];
  const body = paths.find(path => path.getAttribute('fill') === 'url(#wood)');
  expect(body, `${name} wood body`).toBeDefined();
  const edge = paths.findLast(path => path.getAttribute('d') === body!.getAttribute('d') && path.getAttribute('fill') === 'none'
    && Number(path.getAttribute('stroke-width')) >= 3);
  expect(paths.indexOf(edge!), `${name} outline drawn after the body`).toBeGreaterThan(paths.indexOf(body!));
  expect(edge, `${name} outline`).toBeDefined();
  return edge!.getAttribute('stroke')!;
}

beforeEach(() => {
  const style = document.createElement('style');
  style.textContent = readFileSync(join(__dirname, 'tokens.css'), 'utf8');
  document.head.append(style);
  document.documentElement.dataset.boardTheme = DEFAULT_BOARD_APPEARANCE.boardTheme;
});

afterEach(() => {
  document.head.querySelector('style')?.remove();
  delete document.documentElement.dataset.boardTheme;
  delete document.documentElement.dataset.appearance;
});

it('uses Satin Wood on Green and buff by default', () => {
  expect(DEFAULT_BOARD_APPEARANCE).toEqual({ pieceSet: 'satin-wood', boardTheme: 'green' });
});

it.each(['light', 'dark'])('gives every White piece an outline of at least 3:1 on both squares (%s mode)', appearance => {
  document.documentElement.dataset.appearance = appearance;
  const board = getComputedStyle(document.documentElement);
  const squares = { light: board.getPropertyValue('--board-light').trim(), dark: board.getPropertyValue('--board-dark').trim() };
  expect(squares).toEqual({ light: '#e3d4ad', dark: '#70876c' });
  for (const name of WHITE) {
    const stroke = outline(name);
    for (const [square, colour] of Object.entries(squares)) {
      expect(contrast(stroke, colour), `${name} outline ${stroke} on the ${square} square ${colour}`).toBeGreaterThanOrEqual(3);
    }
  }
});
