import { readFileSync } from 'node:fs';
import { expect, test, type Request } from '@playwright/test';
import { prepareToday } from './today';

interface MaterialBoard { id: string; label: string; files: Record<'webp' | 'avif', { url: string; bytes: number }> }
interface Manifest { budget_bytes_per_board: number; min_luminance_ratio: number; boards: MaterialBoard[] }

const manifest = JSON.parse(readFileSync(new URL('../../src/boardMaterials.generated.json', import.meta.url), 'utf8')) as Manifest;
/**
 * Navigation start to the second frame after the texture has decoded, on the Analysis
 * board. A wall-clock time that holds only on an idle machine with a production bundle
 * (SPOT64_BOARD_BASE_URL), so only that run checks it. Under load the dev server's
 * module work and the decode stretch it; the
 * gate checks instead what load cannot change: the bytes, one fetch, and that the first
 * frame that draws the board already asks for the texture.
 */
const FIRST_TEXTURED_PAINT_BUDGET_MS = 1500;

/**
 * Records, in the page, the background the board has in the first frame that draws it.
 * A new ResizeObserver reports after the frame's animation callbacks, style and layout,
 * and before its paint, so the record is what that frame shows. It compares no times.
 */
function recordFirstBoardFrame(): void {
  const state = window as unknown as { firstBoardBackground: string | null };
  state.firstBoardBackground = null;
  const watch = () => requestAnimationFrame(() => {
    const observer = new ResizeObserver(() => {
      observer.disconnect();
      const board = document.querySelector('[data-testid="free-analysis-board"] cg-board');
      const box = board?.getBoundingClientRect();
      const drawn = box && box.width > 0 && box.height > 0
        && board?.checkVisibility({ opacityProperty: true, visibilityProperty: true });
      if (board && drawn) state.firstBoardBackground = getComputedStyle(board).backgroundImage;
      else watch();
    });
    observer.observe(document.documentElement);
  });
  watch();
}

// SPOT64_BOARD_BASE_URL measures a production bundle (`pnpm build && pnpm preview`) instead of the dev server.
if (process.env.SPOT64_BOARD_BASE_URL) test.use({ baseURL: process.env.SPOT64_BOARD_BASE_URL });

test('chessboard swatches show their palettes and work with the keyboard', async ({ page }) => {
  await prepareToday(page);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto('/settings');
  const piecesTrigger = page.getByRole('button', { name: /change piece set/ });
  const boardTrigger = page.getByRole('button', { name: /change board palette/ });
  const pieces = page.getByRole('dialog', { name: 'Piece set' });
  const boards = page.getByRole('dialog', { name: 'Board palette' });
  const classic = pieces.getByRole('radio', { name: 'Classic Staunton' });
  const walnut = boards.getByRole('radio', { name: 'Walnut and maple' });
  const brown = boards.getByRole('radio', { name: 'Brown and cream' });
  const preview = boards.locator('.board-picture__squares');

  await piecesTrigger.click();
  await expect(classic).toBeChecked();
  await page.keyboard.press('Escape');
  await expect(piecesTrigger).toBeFocused();
  await boardTrigger.click();
  await expect(walnut).toBeChecked();
  for (const [radio, background] of [[walnut, /board-walnut-maple.webp/], [brown, /conic-gradient/]] as const) {
    const swatch = radio.locator('~ .settings-board-swatch');
    await expect(swatch).toHaveCSS('background-image', background);
    const target = await radio.boundingBox();
    const picture = await swatch.boundingBox();
    expect(target?.height).toBeGreaterThanOrEqual(44);
    expect(target?.width).toBeGreaterThanOrEqual(44);
    expect(picture?.height).toBeGreaterThanOrEqual(40);
  }
  await walnut.focus();
  await page.keyboard.press('ArrowRight');
  await expect(brown).toBeChecked();
  await expect(brown).toBeFocused();
  await expect(brown.locator('..')).toHaveCSS('outline-style', 'solid');
  await expect(preview).toHaveAttribute('data-board-theme', 'brown');
  await page.reload();
  await expect(boardTrigger).toHaveAccessibleName('Brown and cream — change board palette');
  await boardTrigger.click();
  await expect(brown).toBeChecked();
  await page.keyboard.press('Escape');
  await piecesTrigger.click();
  await expect(classic).toBeChecked();
});

test('First launch reserves Play’s board while the default wood loads', async ({ page }) => {
  const { promise: textureHeld, resolve: releaseTexture } = Promise.withResolvers<void>();
  await page.route('**/boards/walnut-maple.avif', async route => {
    await textureHeld;
    await route.continue();
  });

  const drawing = page.locator('.play-setup cg-board');
  try {
    await page.goto('/', { waitUntil: 'domcontentloaded' });
    await expect(page.getByRole('heading', { name: 'Play a bot' })).toBeVisible();
    await expect(drawing).toBeAttached();
    expect(await drawing.evaluate(board => board.getBoundingClientRect().width)).toBeGreaterThan(0);
    await expect(drawing).toBeHidden();
  } finally {
    releaseTexture();
  }
  await expect(drawing).toBeVisible();
  await expect(drawing).toHaveCSS('background-image', /walnut-maple.avif/);
});

test('a player with another board and pieces does not fetch the default ones', async ({ page }) => {
  await prepareToday(page);
  await page.addInitScript(() => {
    localStorage.setItem('spot64-piece-set', 'merida');
    localStorage.setItem('spot64-board-theme', 'granite');
  });
  const fetched: string[] = [];
  page.on('request', request => { fetched.push(new URL(request.url()).pathname); });
  await page.goto('/analysis');
  await expect(page.locator('cg-board').first()).toHaveCSS('background-image', /granite/);
  await expect.poll(() => fetched.filter(path => path.startsWith('/pieces/merida/')).length).toBe(12);
  expect(fetched.filter(path => path.startsWith('/pieces/cburnett/') || path.includes('walnut-maple'))).toEqual([]);
});

for (const board of manifest.boards) {
  test(`${board.label} board renders its matte texture within budget`, async ({ page }, testInfo) => {
    // No route mocks here: Playwright disables the HTTP cache once routing is enabled.
    await page.addInitScript(id => {
      localStorage.setItem('spot64_player_id', 'material-test');
      localStorage.setItem('spot64_player_token:material-test', 'material-test-token');
      localStorage.setItem('spot64-board-theme', id);
    }, board.id);
    await page.addInitScript(recordFirstBoardFrame);
    const textureRequests: Request[] = [];
    page.on('request', (request) => { if (request.url().endsWith(board.files.avif.url)) textureRequests.push(request); });
    await page.goto('/analysis');
    const wrapper = page.getByTestId('free-analysis-board');
    const cgBoard = wrapper.locator('cg-board');
    await expect(cgBoard).toBeVisible();
    await expect.poll(() => cgBoard.evaluate((element) => getComputedStyle(element).backgroundImage)).toContain(board.files.avif.url);

    // Counted before the decode below, which can request the texture again. Read from the
    // network: Chromium can leave a stylesheet's image out of resource timing.
    await expect.poll(() => textureRequests.length, 'the page requests the AVIF texture').toBeGreaterThan(0);
    const bytes = (await (await textureRequests[0].response())!.body()).length;
    expect(textureRequests.length, 'the AVIF texture was fetched once, by the board').toBe(1);
    expect(bytes).toBe(board.files.avif.bytes);
    expect(bytes).toBeLessThanOrEqual(manifest.budget_bytes_per_board);

    const timing = await page.evaluate(async (url) => {
      const image = new Image();
      image.src = url;
      await image.decode();
      await new Promise<void>((resolve) => requestAnimationFrame(() => requestAnimationFrame(() => resolve())));
      return {
        paintedAt: performance.now(),
        firstBoardBackground: (window as unknown as { firstBoardBackground: string | null }).firstBoardBackground,
      };
    }, board.files.avif.url);
    // No waterfall: the board is never drawn before its style asks for the texture.
    expect(timing.firstBoardBackground, 'the first drawn frame of the board uses the texture').toContain(board.files.avif.url);
    if (process.env.SPOT64_BOARD_BASE_URL) expect(timing.paintedAt).toBeLessThanOrEqual(FIRST_TEXTURED_PAINT_BUDGET_MS);
    await testInfo.attach(`${board.id}-timing`, { body: JSON.stringify({ bytes, ...timing }), contentType: 'application/json' });

    // Chessground may replace cg-board while a locator screenshot runs; the box stays put.
    await wrapper.scrollIntoViewIfNeeded();
    const box = await cgBoard.boundingBox();
    if (!box) throw new Error('The board has no box');
    const screenshot = await page.screenshot({ clip: box });
    await testInfo.attach(`material-board-${board.id}`, { body: screenshot, contentType: 'image/png' });

    // Measure the rendered pixels of the empty squares b3-g6, away from coordinates and pieces.
    const rendered = await page.evaluate(async (base64) => {
      const bitmap = await createImageBitmap(await (await fetch(`data:image/png;base64,${base64}`)).blob());
      const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
      const context = canvas.getContext('2d')!;
      context.drawImage(bitmap, 0, 0);
      const square = bitmap.width / 8;
      const linear = (value: number) => {
        const channel = value / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      };
      const squares: { light: boolean; mean: number; deviation: number; pixels: number[] }[] = [];
      for (let row = 2; row <= 5; row += 1) {
        for (let col = 1; col <= 6; col += 1) {
          const inset = square * 0.2;
          const size = Math.floor(square * 0.6);
          const data = context.getImageData(Math.round(col * square + inset), Math.round(row * square + inset), size, size).data;
          const pixels: number[] = [];
          for (let index = 0; index < data.length; index += 4) {
            pixels.push(0.2126 * linear(data[index]) + 0.7152 * linear(data[index + 1]) + 0.0722 * linear(data[index + 2]));
          }
          const mean = pixels.reduce((sum, value) => sum + value, 0) / pixels.length;
          const deviation = Math.sqrt(pixels.reduce((sum, value) => sum + (value - mean) ** 2, 0) / pixels.length);
          squares.push({ light: (row + col) % 2 === 0, mean, deviation, pixels });
        }
      }
      const average = (values: number[]) => values.reduce((sum, value) => sum + value, 0) / values.length;
      const light = squares.filter((item) => item.light);
      const dark = squares.filter((item) => !item.light);
      const difference = (a: number[], b: number[]) => average(a.map((value, index) => Math.abs(value - b[index])));
      return {
        ratio: (average(light.map((item) => item.mean)) + 0.05) / (average(dark.map((item) => item.mean)) + 0.05),
        minDeviation: Math.min(...squares.map((item) => item.deviation / (item.mean + 0.05))),
        minLightDifference: Math.min(...light.slice(1).map((item) => difference(item.pixels, light[0].pixels))),
        minDarkDifference: Math.min(...dark.slice(1).map((item) => difference(item.pixels, dark[0].pixels))),
      };
    }, screenshot.toString('base64'));
    await testInfo.attach(`${board.id}-rendered`, { body: JSON.stringify(rendered), contentType: 'application/json' });
    expect(rendered.ratio).toBeGreaterThanOrEqual(manifest.min_luminance_ratio);
    // Every square shows grain or veining, and no two same-coloured squares are the same tile.
    expect(rendered.minDeviation).toBeGreaterThan(0.01);
    expect(rendered.minLightDifference).toBeGreaterThan(0.001);
    expect(rendered.minDarkDifference).toBeGreaterThan(0.0005);
  });
}

test('flat palettes keep their untextured checkerboard', async ({ page }) => {
  await prepareToday(page);
  await page.addInitScript(() => localStorage.setItem('spot64-board-theme', 'green'));
  await page.goto('/analysis');
  const cgBoard = page.getByTestId('free-analysis-board').locator('cg-board');
  await expect(cgBoard).toBeVisible();
  // One page call finds the board and reads its style: a locator evaluate resolves the
  // element first and runs the function in a second call, and a Chessground redraw
  // between them leaves a detached node, whose computed style is empty.
  const background = await page.evaluate(() => getComputedStyle(
    document.querySelector('[data-testid="free-analysis-board"] cg-board')!).backgroundImage);
  expect(background).toMatch(/^none, conic-gradient/);
  expect(background).not.toContain('/boards/');
});
