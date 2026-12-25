/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { afterEach, beforeEach, expect, it } from 'vitest';
import { DEFAULT_BOARD_APPEARANCE } from './boardAppearance';

// Preserve the 3:1 outline guard for the former default, now a saved combination.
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

/** The line on the piece's silhouette: the last stroked path that traces the wood-filled body, drawn on top of it. */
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
  style.textContent = ['tokens.css', 'components/boardMaterials.generated.css']
    .map(path => readFileSync(join(__dirname, path), 'utf8')).join('\n');
  document.head.append(style);
});

afterEach(() => {
  document.head.querySelector('style')?.remove();
  delete document.documentElement.dataset.pieceSet;
  delete document.documentElement.dataset.boardTheme;
  delete document.documentElement.dataset.appearance;
});

it.each(['light', 'dark'])('keeps every saved Satin Wood white outline at 3:1 on green and buff (%s mode)', appearance => {
  document.documentElement.dataset.appearance = appearance;
  document.documentElement.dataset.boardTheme = 'green';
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

it.each(['light', 'dark'])('separates both classic silhouettes from walnut and maple at 3:1 (%s mode)', appearance => {
  const root = document.documentElement;
  root.dataset.appearance = appearance;
  Object.assign(root.dataset, DEFAULT_BOARD_APPEARANCE);
  const board = getComputedStyle(root);
  const light = board.getPropertyValue('--board-light').trim();
  const dark = board.getPropertyValue('--board-dark').trim();
  for (const name of WHITE) {
    const svg = new DOMParser().parseFromString(
      readFileSync(join(__dirname, '../public/pieces', DEFAULT_BOARD_APPEARANCE.pieceSet, `${name}.svg`), 'utf8'), 'image/svg+xml',
    );
    const silhouette = svg.querySelector('[stroke="#000"]');
    expect(silhouette, `${name} has a dark stroke`).not.toBeNull();
    expect(contrast('#000000', light), `${name} against maple`).toBeGreaterThanOrEqual(3);

    const blackName = `b${name[1]}`;
    const black = new DOMParser().parseFromString(
      readFileSync(join(__dirname, '../public/pieces', DEFAULT_BOARD_APPEARANCE.pieceSet, `${blackName}.svg`), 'utf8'), 'image/svg+xml',
    );
    const rim = black.documentElement.firstElementChild;
    expect(rim?.getAttribute('fill'), `${blackName} has a silhouette underlay`).toBe('none');
    expect(contrast(rim?.getAttribute('stroke') ?? '', dark), `${blackName} outline against walnut`).toBeGreaterThanOrEqual(3);
  }
});
