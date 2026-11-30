/// <reference types="node" />
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { Resvg } from '@resvg/resvg-js';

// Measure in a square, independent of the board layout or the SVG's native size.
const SIZE = 512;
const PIECES = ['bB', 'bK', 'bN', 'bP', 'bQ', 'bR', 'wB', 'wK', 'wN', 'wP', 'wQ', 'wR'];
const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..', 'public', 'pieces');

export interface PieceMeasurement {
  set: string;
  piece: string;
  bboxX: number;
  bboxY: number;
  centroidX: number;
  centroidY: number;
}

export function measureAllPieces(root = ROOT): PieceMeasurement[] {
  // Notation figurines are single-colour letters, not selectable board pieces.
  const sets = readdirSync(root, { withFileTypes: true })
    .filter((entry) => entry.isDirectory() && entry.name !== 'figurines')
    .map((entry) => entry.name).sort();
  return sets.flatMap((set) => PIECES.map((piece) => {
    const svg = readFileSync(join(root, set, `${piece}.svg`), 'utf8');
    const image = new Resvg(svg, {
      font: { loadSystemFonts: false },
      fitTo: { mode: 'width', value: SIZE },
    }).render();
    if (image.width !== SIZE || image.height !== SIZE) {
      throw new Error(`${set}/${piece}: expected a ${SIZE}×${SIZE} image`);
    }
    return { set, piece, ...measurePixels(image.pixels) };
  }));
}

function measurePixels(rgba: Uint8Array): Omit<PieceMeasurement, 'set' | 'piece'> {
  let left = SIZE, right = -1, top = SIZE, bottom = -1;
  let mass = 0, weightedX = 0, weightedY = 0;
  for (let y = 0; y < SIZE; y += 1) {
    for (let x = 0; x < SIZE; x += 1) {
      const alpha = rgba[(y * SIZE + x) * 4 + 3];
      // Near-opaque pixels define the silhouette; translucent shadows and
      // antialiasing fringes should not move its bounding box.
      if (alpha >= 242) {
        left = Math.min(left, x);
        right = Math.max(right, x);
        top = Math.min(top, y);
        bottom = Math.max(bottom, y);
      }
      mass += alpha;
      weightedX += (x + 0.5) * alpha;
      weightedY += (y + 0.5) * alpha;
    }
  }
  if (right < left || bottom < top) throw new Error('Piece has no opaque silhouette');
  const offset = (coordinate: number) => 100 * (coordinate / SIZE - 0.5);
  return {
    bboxX: offset((left + right + 1) / 2),
    bboxY: offset((top + bottom + 1) / 2),
    centroidX: offset(weightedX / mass),
    centroidY: offset(weightedY / mass),
  };
}
