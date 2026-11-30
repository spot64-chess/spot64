/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import { Resvg } from '@resvg/resvg-js';
import { afterEach, beforeEach, expect, it } from 'vitest';
import { initializeBoardAppearance } from './boardAppearance';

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

function meanPieceLuminance(piece: HTMLElement, colour: string): number {
  const means = roles.map(role => {
    piece.className = `${role} ${colour}`;
    const image = getComputedStyle(piece).backgroundImage;
    const path = /^url\(["']?(\/pieces\/[^"')]+)["']?\)$/.exec(image)?.[1];
    expect(path, `${colour} ${role} image`).toBeDefined();
    const svg = readFileSync(join(__dirname, '../public', path!));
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
    expect(count, `${colour} ${role} opaque pixels`).toBeGreaterThan(0);
    return total / count;
  });
  // Give each role equal weight rather than letting the larger figures dominate the mean.
  return means.reduce((sum, value) => sum + value, 0) / means.length;
}

beforeEach(() => {
  localStorage.clear();
  // Vitest stubs CSS imports; apply the real sheets and read the resulting styles instead.
  const style = document.createElement('style');
  style.textContent = ['tokens.css', 'pieces.css', 'components/boardMaterials.generated.css']
    .map(path => readFileSync(join(__dirname, path), 'utf8')).join('\n');
  document.head.append(style);
});

afterEach(() => {
  document.head.querySelector('style')?.remove();
  document.body.replaceChildren();
  delete document.documentElement.dataset.pieceSet;
  delete document.documentElement.dataset.boardTheme;
  localStorage.clear();
});

it.each([true, false])('keeps the default piece/square contrast above the measured floor (initialized: %s)', initialized => {
  if (initialized) initializeBoardAppearance();
  const board = getComputedStyle(document.documentElement);
  const squares = ['light', 'dark'].map(square => squareLuminance(board.getPropertyValue(`--board-${square}`).trim()));
  const wrap = document.createElement('div');
  wrap.className = 'cg-wrap';
  const piece = document.createElement('piece');
  wrap.append(piece);
  document.body.append(wrap);

  // Sophia with Green and buff measured 1.68:1 in its weakest colour/square pairing.
  // 1.60 preserves that improvement with rasterization headroom; it is a chess-art
  // regression guard, not a claim of WCAG compliance for a multicolour piece silhouette.
  for (const colour of ['white', 'black']) {
    const mean = meanPieceLuminance(piece, colour);
    for (const [index, square] of squares.entries()) {
      const ratio = (Math.max(mean, square) + 0.05) / (Math.min(mean, square) + 0.05);
      expect(ratio, `${colour} on ${index === 0 ? 'light' : 'dark'}`).toBeGreaterThanOrEqual(1.60);
    }
  }
});
