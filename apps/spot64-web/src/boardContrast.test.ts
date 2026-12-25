/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { Resvg } from '@resvg/resvg-js';
import { afterEach, beforeEach, expect, it } from 'vitest';
import { createElement } from 'react';
import { cleanup, render, screen } from '@testing-library/react';
import App from './App';
import { PIECE_SET_OPTIONS, initializeBoardAppearance } from './boardAppearance';

const roles = ['king', 'queen', 'bishop', 'knight', 'rook', 'pawn'];

function linear(channel: number): number {
  const value = channel / 255;
  return value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4;
}

function luminance(r: number, g: number, b: number): number {
  return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
}

function squareLuminance(hex: string): number {
  expect(hex).toMatch(/^#[\da-f]{6}$/i);
  return luminance(...[1, 3, 5].map(start => parseInt(hex.slice(start, start + 2), 16)) as [number, number, number]);
}

function meanPieceLuminance(paths: string[]): number {
  expect(paths.length).toBeGreaterThan(0);
  const means = paths.map(path => {
    const svg = readFileSync(join(__dirname, '../public', path));
    const { pixels } = new Resvg(svg, {
      fitTo: { mode: 'width', value: 256 },
      font: { loadSystemFonts: false },
    }).render();
    let count = 0;
    let total = 0;
    for (let i = 0; i < pixels.length; i += 4) {
      // Ignore transparent padding and partially transparent antialiased edges and shadows.
      if (pixels[i + 3] !== 255) continue;
      total += luminance(pixels[i], pixels[i + 1], pixels[i + 2]);
      count += 1;
    }
    expect(count, `${path} opaque pixels`).toBeGreaterThan(0);
    return total / count;
  });
  // Give each role equal weight rather than letting the larger figures dominate the mean.
  return means.reduce((sum, value) => sum + value, 0) / means.length;
}

function expectContrast(board: CSSStyleDeclaration, paths: (colour: string) => string[], twoTone = false): void {
  const squares = ['light', 'dark'].map(square => squareLuminance(board.getPropertyValue(`--board-${square}`).trim()));
  for (const colour of ['white', 'black']) {
    const mean = meanPieceLuminance(paths(colour));
    for (const [index, square] of squares.entries()) {
      // For two-tone Staunton, the outline (tested separately at 3:1) separates a piece
      // from its own square colour. The broad body must stand out on the opposite square.
      if (twoTone && index === (colour === 'white' ? 0 : 1)) continue;
      const ratio = (Math.max(mean, square) + 0.05) / (Math.min(mean, square) + 0.05);
      expect(ratio, `${colour} on ${index === 0 ? 'light' : 'dark'}`).toBeGreaterThanOrEqual(twoTone ? 3 : 1.60);
    }
  }
}

beforeEach(() => {
  localStorage.clear();
  // Vitest stubs CSS imports; apply the real sheets and read the resulting styles instead.
  const style = document.createElement('style');
  style.textContent = ['tokens.css', 'pieces.css', 'components/boardMaterials.generated.css', 'components/BoardPicture.css', 'App.css']
    .map(path => readFileSync(join(__dirname, path), 'utf8')).join('\n');
  document.head.append(style);
});

afterEach(() => {
  cleanup();
  document.head.querySelector('style')?.remove();
  document.body.replaceChildren();
  delete document.documentElement.dataset.pieceSet;
  delete document.documentElement.dataset.boardTheme;
  localStorage.clear();
});

it('uses the matching SVG for every selectable piece set on a playing board', () => {
  const wrap = document.createElement('div');
  wrap.className = 'cg-wrap';
  const piece = document.createElement('piece');
  wrap.append(piece);
  document.body.append(wrap);

  for (const { value } of PIECE_SET_OPTIONS) {
    document.documentElement.dataset.pieceSet = value;
    for (const colour of ['white', 'black']) {
      for (const [index, role] of roles.entries()) {
        piece.className = `${role} ${colour}`;
        const path = `/pieces/${value}/${colour[0]}${'KQBNRP'[index]}.svg`;
        expect(getComputedStyle(piece).backgroundImage).toBe(`url("${path}")`);
      }
    }
  }
});

it.each(['stored', 'initialised', 'CSS fallback'])('keeps piece/square contrast above the measured floor (%s)', source => {
  if (source === 'stored') {
    localStorage.setItem('spot64-piece-set', 'satin-wood');
    localStorage.setItem('spot64-board-theme', 'green');
  }
  if (source !== 'CSS fallback') initializeBoardAppearance();
  const board = getComputedStyle(document.documentElement);
  const wrap = document.createElement('div');
  wrap.className = 'cg-wrap';
  const piece = document.createElement('piece');
  wrap.append(piece);
  document.body.append(wrap);

  expectContrast(board, colour => roles.map(role => {
    piece.className = `${role} ${colour}`;
    const image = getComputedStyle(piece).backgroundImage;
    const path = /^url\(["']?(\/pieces\/[^"')]+)["']?\)$/.exec(image)?.[1];
    expect(path, `${colour} ${role} image`).toBeDefined();
    return path!;
  }), source !== 'stored');
});

it.each([null, 'brown', 'walnut-maple'] as const)('shows the high-contrast default pair on Start learning (saved palette: %s)', saved => {
  const defaults = initializeBoardAppearance();
  const defaultStyle = getComputedStyle(document.documentElement);
  const defaultSquares = ['light', 'dark'].map(square => defaultStyle.getPropertyValue(`--board-${square}`).trim());
  if (saved) {
    localStorage.setItem('spot64-piece-set', 'wood');
    localStorage.setItem('spot64-board-theme', saved);
    initializeBoardAppearance();
    // The saved palette still applies to all playing boards, not the welcome picture.
    const savedStyle = getComputedStyle(document.documentElement);
    expect(savedStyle.getPropertyValue('--board-dark').trim()).toBe(saved === 'brown' ? '#9e7150' : '#6a4a32');
  }
  const { container } = render(createElement(App));
  expect(screen.getByRole('button', { name: 'Start learning' })).toBeInTheDocument();
  const board = container.querySelector<HTMLElement>('.identity-screen .board-picture__squares')!;
  expect(board).toBeInTheDocument();
  const style = getComputedStyle(board);
  expect(style.getPropertyValue('--board-texture').trim()).toContain('/boards/walnut-maple.');
  expect(style.getPropertyValue('--board-checkerboard')).toContain('conic-gradient');
  expect(style.backgroundImage).toContain('var(--board-checkerboard)');
  expect(style.backgroundImage).toContain('var(--board-texture');
  expect(['light', 'dark'].map(square => style.getPropertyValue(`--board-${square}`).trim())).toEqual(defaultSquares);
  const paths = [...new Set([...board.querySelectorAll('img')].map(image => image.getAttribute('src')!))];
  expect(paths.every(path => path.startsWith(`/pieces/${defaults.pieceSet}/`))).toBe(true);
  expectContrast(style, colour => paths.filter(path => path.split('/').at(-1)?.startsWith(colour[0])), true);
});
