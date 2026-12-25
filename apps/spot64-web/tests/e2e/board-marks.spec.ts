import { mkdirSync } from 'node:fs';
import { join } from 'node:path';
import { expect, test, type Locator, type Page } from '@playwright/test';
import { prepareToday } from './today';
import { attachScreenshot } from './screenshot';
import type { PuzzleRunRead, Visualization } from '../../src/api/types';

// #168 and #254: on the real Puzzles page, the board is square, every hint mark and
// last-move mark sits on its own square with either side at the bottom, and the marks
// are drawn with the two solid rings that boardMarkContrast.test.ts measures.

interface Side {
  orientation: 'white' | 'black';
  /** The wooden board of #254 for White, the default green board of #168 for Black. */
  board: string;
  fen: string;
  setup: string;
  /** The last move's squares, and hint squares on a light and a dark square. */
  lastMove: [string, string];
  hints: Visualization[];
}

const SIDES: Side[] = [
  {
    // Black has just played Nc6; the hint names White's knight on f3 (a light square, as in #254).
    orientation: 'white',
    board: 'walnut-maple',
    fen: 'r1bqkbnr/pppp1ppp/2n5/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R w KQkq - 2 3',
    setup: 'b8c6',
    lastMove: ['b8', 'c6'],
    hints: [
      { command: 'highlight_square', square: 'f3', description: 'Consider your knight on f3.' },
      { command: 'highlight_square', square: 'e5', description: 'Target square: e5.' },
      { command: 'draw_arrow', origin: 'f3', target: 'e5', description: 'Solution: Nxe5.' },
    ],
  },
  {
    // White has just played Nf3, as in #168 with Black at the bottom; g1 is a dark square.
    orientation: 'black',
    board: 'green',
    fen: 'rnbqkbnr/pppp1ppp/8/4p3/4P3/5N2/PPPP1PPP/RNBQKB1R b KQkq - 1 2',
    setup: 'g1f3',
    lastMove: ['g1', 'f3'],
    hints: [
      { command: 'highlight_square', square: 'b8', description: 'Consider your knight on b8.' },
      { command: 'highlight_square', square: 'c6', description: 'Target square: c6.' },
      { command: 'highlight_square', square: 'g1', description: 'Target square: g1.' },
      { command: 'draw_arrow', origin: 'b8', target: 'c6', description: 'Solution: Nc6.' },
    ],
  },
];

// Set only to photograph the board before the change, which has no rings to check.
const BEFORE = !!process.env.BOARD_MARK_BEFORE;

const SIZES = [
  { name: '1000', width: 1000, height: 800 },
  { name: '1440', width: 1440, height: 900 },
  { name: '1920', width: 1920, height: 1080 },
  { name: 'phone', width: 390, height: 844 },
];

async function openPuzzle(page: Page, side: Side): Promise<Locator> {
  await page.addInitScript(board => localStorage.setItem('spot64-board-theme', board), side.board);
  await prepareToday(page);
  const run: PuzzleRunRead = { run_id: 'run-1', puzzle_id: 'puzzle-1', fen: side.fen, setup: side.setup,
    played_moves: [], cursor: 0, revision: 1, wrong_attempts: 0, maximum_wrong_attempts: 3,
    state: 'active', hint_step: 1, hints: [{ step: 1, text: side.hints[0].description, visualizations: side.hints }],
    mode: 'daily', theme: null, streak: { current: 0, best: 0, reset_reason: null },
    selection_reason: 'exploration', widening: '200', rated: true,
    daily: { utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
      overdue_count: 0, total: 1, completed: 0, remaining: 1,
      actual_mix: { due: 0, weak: 0, exploration: 1 }, message: 'Daily set reserved.' } };
  await page.route('**/v1/puzzles/{runs,opening}**', route => route.fulfill({
    json: new URL(route.request().url()).pathname === '/v1/puzzles/opening*' ? { status: 'ready', run, message: '' } : run,
  }));
  await page.goto('/puzzles');
  const board = page.getByTestId('puzzle-board');
  await expect(board).toHaveClass(new RegExp(`orientation-${side.orientation}`));
  await expect(page.getByText(side.hints[0].description, { exact: true }).first()).toBeVisible();
  await expect(board.locator('square.last-move')).toHaveCount(2);
  await board.scrollIntoViewIfNeeded();
  return board;
}

/** The screen box of a square, from the board's own box and its orientation. */
function squareBox(bounds: { x: number; y: number; width: number; height: number }, orientation: Side['orientation'], square: string) {
  const file = square.charCodeAt(0) - 97;
  const rank = Number(square[1]) - 1;
  const column = orientation === 'white' ? file : 7 - file;
  const row = orientation === 'white' ? 7 - rank : rank;
  const size = { width: bounds.width / 8, height: bounds.height / 8 };
  return { x: bounds.x + column * size.width, y: bounds.y + row * size.height, ...size };
}

for (const side of SIDES) {
  for (const size of SIZES) {
    test(`hint and last-move marks line up and show two rings, ${side.orientation} at the bottom, ${size.name}`, async ({ page }, testInfo) => {
      await page.setViewportSize({ width: size.width, height: size.height });
      const board = await openPuzzle(page, side);
      const bounds = (await board.locator('cg-board').boundingBox())!;
      // A square board: Chessground rounds its squares to whole pixels.
      expect(Math.abs(bounds.width - bounds.height), `board ${bounds.width} x ${bounds.height}`).toBeLessThanOrEqual(1);

      const overlay = board.locator('..').locator('svg.board-visualizations');
      const overlayBounds = (await overlay.boundingBox())!;
      for (const edge of ['x', 'y', 'width', 'height'] as const) {
        expect(Math.abs(overlayBounds[edge] - bounds[edge]), `overlay ${edge}`).toBeLessThanOrEqual(1);
      }

      const measured: Record<string, string> = {};
      for (const hint of side.hints.filter(h => h.command === 'highlight_square')) {
        // The tint has the square's size; the rings' strokes reach past it and are clipped.
        const mark = overlay.locator(`g[aria-label="${hint.description}"] rect[fill="var(--board-mark)"]`).first();
        const actual = (await mark.boundingBox())!;
        const expected = squareBox(bounds, side.orientation, hint.square!);
        for (const edge of ['x', 'y', 'width', 'height'] as const) {
          expect(Math.abs(actual[edge] - expected[edge]), `hint ${hint.square} ${edge}`).toBeLessThanOrEqual(1);
        }
        measured[`hint ${hint.square}`] = `${actual.x.toFixed(1)},${actual.y.toFixed(1)} ${actual.width.toFixed(1)}x${actual.height.toFixed(1)} vs ${expected.x.toFixed(1)},${expected.y.toFixed(1)} ${expected.width.toFixed(1)}x${expected.height.toFixed(1)}`;
        // Two solid rings, not colour alone: a light ring outside a dark ring.
        const strokes = await overlay.locator(`[data-square="${hint.square}"] [data-ring]`).evaluateAll(rings =>
          rings.map(ring => getComputedStyle(ring).stroke));
        if (!BEFORE) expect(strokes, `hint ${hint.square} rings`).toHaveLength(2);
      }

      for (const arrow of side.hints.filter(h => h.command === 'draw_arrow')) {
        const ends = await overlay.locator('line').first().evaluate(line => {
          const svgLine = line as SVGLineElement;
          const matrix = svgLine.getScreenCTM()!;
          const point = (x: number, y: number) => new DOMPoint(x, y).matrixTransform(matrix);
          return [point(svgLine.x1.baseVal.value, svgLine.y1.baseVal.value), point(svgLine.x2.baseVal.value, svgLine.y2.baseVal.value)]
            .map(p => ({ x: p.x, y: p.y }));
        });
        for (const [index, square] of [arrow.origin!, arrow.target!].entries()) {
          const box = squareBox(bounds, side.orientation, square);
          expect(Math.abs(ends[index].x - (box.x + box.width / 2)), `arrow ${square} x`).toBeLessThanOrEqual(1);
          expect(Math.abs(ends[index].y - (box.y + box.height / 2)), `arrow ${square} y`).toBeLessThanOrEqual(1);
        }
      }

      for (const square of side.lastMove) {
        const box = squareBox(bounds, side.orientation, square);
        const marks = await board.locator('square.last-move').evaluateAll(elements => elements.map(element => {
          const rect = element.getBoundingClientRect();
          return { x: rect.x, y: rect.y, width: rect.width, height: rect.height, shadow: getComputedStyle(element).boxShadow };
        }));
        const mark = marks.find(m => Math.abs(m.x - box.x) <= 1 && Math.abs(m.y - box.y) <= 1);
        expect(mark, `last move ${square}`).toBeDefined();
        expect(Math.abs(mark!.width - box.width), `last move ${square} width`).toBeLessThanOrEqual(1);
        // Two inset rings: the light ring at the edge, the dark ring inside it.
        if (!BEFORE) expect(mark!.shadow.match(/inset/g), `last move ${square} rings`).toHaveLength(2);
      }
      testInfo.annotations.push({ type: 'measurements', description: `board ${bounds.width.toFixed(1)}x${bounds.height.toFixed(1)}; ${Object.entries(measured).map(([k, v]) => `${k}: ${v}`).join('; ')}` });

      const frame = board.locator('xpath=ancestor::*[contains(@class, "coach-board__frame")]');
      await attachScreenshot(page, testInfo, `board-marks-${side.orientation}-${size.name}`);
      if (process.env.BOARD_MARK_SHOTS) {
        mkdirSync(process.env.BOARD_MARK_SHOTS, { recursive: true });
        await frame.screenshot({ path: join(process.env.BOARD_MARK_SHOTS, `${side.orientation}-${size.name}.png`) });
      }
    });
  }
}
