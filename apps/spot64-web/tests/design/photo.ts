import { existsSync, mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { resolve } from 'node:path';
import type { Locator, Page, TestInfo } from '@playwright/test';

const ROOT = resolve(import.meta.dirname, '../../../..');
/** Pictures above this size are encoded again at a lower quality. */
const MAX_BYTES = 200_000;
/** A long page is cut here. The cut is noted in the measurements. */
const MAX_HEIGHT = 5000;

export function screensDirectory(): string {
  const set = process.env.SCREENS_SET;
  if (!set || !/^[\w-]+$/.test(set)) throw new Error('Set SCREENS_SET to the picture set to write: "before", "after" or another name.');
  const directory = resolve(ROOT, 'docs/design/screens', set);
  mkdirSync(directory, { recursive: true });
  return directory;
}

/** Page facts: page height, sideways scroll, board width, small targets, low contrast, and text sizes. */
function measure() {
  const visible = (element: Element) => {
    const box = element.getBoundingClientRect();
    return box.width > 1 && box.height > 1 && element.checkVisibility({ visibilityProperty: true, opacityProperty: true });
  };
  const parse = (value: string) => {
    const parts = value.match(/[\d.]+/g)?.map(Number) ?? [];
    // color-mix() computes to color(srgb r g b), with channels from 0 to 1.
    const scale = value.startsWith('color(') ? 255 : 1;
    return { rgb: parts.slice(0, 3).map(part => part * scale), alpha: parts[3] ?? 1 };
  };
  const luminance = (rgb: number[]) => {
    const [r, g, b] = rgb.map(value => value / 255).map(value => value <= 0.04045 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  };
  const low = new Set<string>();
  const sizes = new Set<number>();
  for (const element of document.body.querySelectorAll('*')) {
    const text = [...element.childNodes].filter(node => node.nodeType === Node.TEXT_NODE).map(node => node.textContent?.trim()).join(' ').trim();
    if (!text || !visible(element)) continue;
    const style = getComputedStyle(element);
    const size = parseFloat(style.fontSize);
    sizes.add(Math.round(size * 10) / 10);
    // WCAG exempts disabled controls, and the board is judged by eye.
    if (element.closest(':disabled, [aria-disabled="true"], .cg-wrap, progress')) continue;
    let background: number[] | null = null;
    for (let parent: Element | null = element; parent; parent = parent.parentElement) {
      const { backgroundColor, backgroundImage } = getComputedStyle(parent);
      if (backgroundImage !== 'none') break;
      const colour = parse(backgroundColor);
      if (colour.alpha === 1) { background = colour.rgb; break; }
      if (colour.alpha > 0) break;
    }
    if (!background) continue;
    const [bright, dim] = [luminance(parse(style.color).rgb), luminance(background)].sort((a, b) => b - a);
    const ratio = (bright + 0.05) / (dim + 0.05);
    const large = size >= 24 || (size >= 18.66 && Number(style.fontWeight) >= 700);
    if (ratio < (large ? 3 : 4.5)) low.add(`${text.slice(0, 40)} (${ratio.toFixed(2)})`);
  }
  const controls = [...document.querySelectorAll('button, select, input, summary, a[href], textarea')].filter(visible);
  const small = controls.filter(control => {
    const target = (control.closest('label') ?? control).getBoundingClientRect();
    return target.height < 24 || target.width < 24;
  });
  const board = [...document.querySelectorAll('cg-board')].find(visible)?.getBoundingClientRect();
  return {
    pageHeight: document.documentElement.scrollHeight,
    sidewaysScroll: document.documentElement.scrollWidth - document.documentElement.clientWidth,
    board: board ? { width: Math.round(board.width), top: Math.round(board.top + scrollY) } : null,
    controls: controls.length,
    smallTargets: small.map(control => (control.getAttribute('aria-label') ?? control.textContent?.trim() ?? control.tagName).slice(0, 40) || control.tagName),
    lowContrast: [...low],
    fontSizes: [...sizes].sort((a, b) => a - b),
  };
}

export type Measurement = ReturnType<typeof measure>;

export async function settle(page: Page): Promise<void> {
  // A live event stream keeps the network busy, so the wait has an end.
  await page.waitForLoadState('networkidle', { timeout: 5_000 }).catch(() => undefined);
  await page.evaluate(() => document.fonts.ready);
  // The board moves its pieces from JavaScript, which the screenshot option cannot stop.
  await page.waitForTimeout(400);
}

/** Save one picture as WebP. Chromium encodes it, so no image tool is needed. */
export async function writePhoto(page: Page, file: string, part?: Locator): Promise<void> {
  const height = await page.evaluate(() => document.documentElement.scrollHeight);
  const { width } = page.viewportSize()!;
  const box = part && await part.evaluate(element => {
    const { x, y, width, height } = element.getBoundingClientRect();
    return { x, y: y + window.scrollY, width, height };
  });
  const png = await page.screenshot({
    fullPage: true, animations: 'disabled', caret: 'hide',
    clip: box ?? (height > MAX_HEIGHT ? { x: 0, y: 0, width, height: MAX_HEIGHT } : undefined),
  });
  // A new page encodes the picture, so the app's own content policy and mocks cannot interfere.
  const encoder = await page.context().browser()!.newPage();
  try {
    for (let quality = 0.8; ; quality *= 0.8) {
      const encoded = await encoder.evaluate(async ({ data, quality }) => {
        const image = new Image();
        image.src = `data:image/png;base64,${data}`;
        await image.decode();
        const canvas = document.createElement('canvas');
        canvas.width = image.naturalWidth;
        canvas.height = image.naturalHeight;
        canvas.getContext('2d')!.drawImage(image, 0, 0);
        return canvas.toDataURL('image/webp', quality).split(',')[1];
      }, { data: png.toString('base64'), quality });
      const bytes = Buffer.from(encoded, 'base64');
      if (bytes.length > MAX_BYTES && quality > 0.02) continue;
      writeFileSync(file, bytes);
      return;
    }
  } finally {
    await encoder.close();
  }
}

/** The whole page, or only `part` of it: a long page is cut, so a section far down needs its own picture. */
export async function photograph(page: Page, info: TestInfo, name: string, part?: Locator): Promise<void> {
  await settle(page);
  const directory = screensDirectory();
  const measurement: Measurement = await page.evaluate(measure);
  // One worker runs the pictures one after another, so the file has one writer.
  const file = resolve(directory, 'measurements.json');
  const all = (existsSync(file) ? JSON.parse(readFileSync(file, 'utf8')) : {}) as Record<string, Measurement>;
  all[`${name}-${info.project.name}`] = measurement;
  const sorted = Object.keys(all).sort().map(key => `${JSON.stringify(key)}: ${JSON.stringify(all[key])}`);
  writeFileSync(file, `{\n${sorted.join(',\n')}\n}\n`);
  await page.evaluate(() => {
    window.scrollTo(0, 0);
    // On a long picture a bar fixed to the window's foot would cover the content, so it moves to the page's foot.
    const bars = [...document.querySelectorAll<HTMLElement>('body *')].filter(element => {
      const box = element.getBoundingClientRect();
      return getComputedStyle(element).position === 'fixed' && box.height < innerHeight / 2 && Math.abs(box.bottom - innerHeight) < 2;
    });
    document.documentElement.style.position = bars.length ? 'relative' : '';
    for (const bar of bars) { bar.dataset.photoMoved = ''; bar.style.position = 'absolute'; }
  });
  await writePhoto(page, resolve(directory, `${name}-${info.project.name}.webp`), part);
  await page.evaluate(() => {
    document.documentElement.style.position = '';
    for (const bar of document.querySelectorAll<HTMLElement>('[data-photo-moved]')) { delete bar.dataset.photoMoved; bar.style.position = ''; }
  });
}
