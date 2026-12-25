import { test, expect, type Page } from '@playwright/test';
import { Chess } from 'chess.js';
import { prepareToday } from './today';
import { boardTool } from './game-analysis';
import type { HealthMeterRead, PositionHealthRead } from '../../src/api/types';
import { makeGameReview } from '../../src/components/review.test-fixtures';

const GROUPS = ['king safety', 'material', 'threats', 'piece placement', 'mobility', 'pawn structure', 'passed pawns', 'space'];
const meter = (health: number, level: HealthMeterRead['level'], trend: HealthMeterRead['trend']): HealthMeterRead =>
  ({ health, level, trend, terms: [{ name: 'King danger', pawns: -1.1 }] });

function healthFor(fen: string): PositionHealthRead {
  return {
    fen, learner: 'white',
    overall: { key: 'Overall', name: 'overall', learner: meter(0.55, 'fair', 'falling'), opponent: meter(0.93, 'good', 'rising') },
    groups: GROUPS.map((name, index) => ({
      key: name, name,
      learner: index === 0 ? meter(0.2, 'low', 'falling') : meter(0.88, 'good', 'steady'),
      opponent: index === 2 ? meter(0.5, 'fair', 'steady') : meter(0.88, 'good', 'steady'),
    })),
    outcome: null,
  };
}

async function openAnalysis(page: Page): Promise<void> {
  await page.goto('/');
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Review', exact: true }).click();
  await page.getByRole('link', { name: 'Analyse a position' }).click();
  await expect(page.getByRole('heading', { name: 'Analysis board' })).toBeVisible();
}

test.beforeEach(async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/analysis/position', async route => {
    const { fen } = route.request().postDataJSON() as { fen: string };
    await route.fulfill({ json: { fen: new Chess(fen).fen(), lines: [] } });
  });
  await page.route('**/v1/analysis/position/health', async route => {
    const { fen } = route.request().postDataJSON() as { fen: string };
    await route.fulfill({ json: healthFor(fen) });
  });
});

test('health panel reads as one line, opens its labelled meters, and the Settings switch hides it', async ({ page }) => {
  await openAnalysis(page);
  await boardTool(page, 'Analysis', 'Position health');
  const panel = page.getByTestId('position-health');
  await expect(panel.getByTestId('position-health-summary')).toHaveText('White fair · Black good');
  await expect(panel.getByRole('img')).toHaveCount(0);
  await panel.getByRole('button', { name: 'Show factors' }).click();
  await expect(panel.getByRole('img', { name: 'White king safety: low, falling' })).toBeVisible();
  await expect(panel.getByRole('img', { name: 'White overall: fair, falling' })).toBeVisible();
  await expect(panel.getByRole('img', { name: 'Black threats: fair' })).toBeVisible();
  await panel.getByRole('button', { name: 'Show details' }).click();
  await expect(panel.getByText('White: King danger -1.10').first()).toBeVisible();

  await page.getByRole('button', { name: 'Close dialog' }).click();
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Settings', exact: true }).click();
  const setting = page.getByTestId('health-panel-setting');
  await expect(setting).toBeChecked();
  await setting.uncheck();
  await openAnalysis(page);
  await page.getByRole('button', { name: 'Analysis tools' }).click();
  await expect(page.getByRole('menuitem', { name: 'Position health' })).toHaveCount(0);
  await page.reload();
  await openAnalysis(page);
  await page.getByRole('button', { name: 'Analysis tools' }).click();
  await expect(page.getByRole('menuitem', { name: 'Position health' })).toHaveCount(0);
});

for (const [appearance, width] of [['light', 1280], ['dark', 1280], ['light', 390], ['dark', 390]] as const) {
  test(`health panel screenshot, ${appearance}, ${width}px`, async ({ page }) => {
    await page.addInitScript(value => localStorage.setItem('spot64-appearance', value), appearance);
    await page.setViewportSize({ width, height: 1000 });
    await openAnalysis(page);
    await boardTool(page, 'Analysis', 'Position health');
    const panel = page.getByTestId('position-health');
    await panel.getByRole('button', { name: 'Show factors' }).click();
    await expect(panel.getByRole('img', { name: 'White overall: fair, falling' })).toBeVisible();
    const box = await panel.boundingBox();
    expect(box && box.x + box.width <= width).toBe(true);
    await panel.screenshot({ path: `test-results/position-health-${appearance}-${width}.png` });
  });
}

test('game review with a Black owner sends each selected position and its parent, and the trend follows', async ({ page }) => {
  const id = '00000000-0000-0000-0000-000000000416';
  const review = makeGameReview({ game_id: id, owner_color: 'black' });
  await page.route(`**/v1/games/${id}/review`, route => route.fulfill({ json: review }));
  await page.route(`**/v1/games/${id}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
  const requests: { fen: string; previous_fen: string | null; learner: string }[] = [];
  await page.route('**/v1/analysis/position/health', async route => {
    const body = route.request().postDataJSON() as { fen: string; previous_fen: string | null; learner: 'white' | 'black' };
    requests.push(body);
    const read = healthFor(body.fen);
    // The learner's king meter falls only when a parent position was sent.
    read.learner = body.learner;
    read.groups[0].learner = meter(0.2, 'low', body.previous_fen ? 'falling' : 'steady');
    await route.fulfill({ json: read });
  });
  await page.goto('/games/' + id + '/analysis?ply=0');
  const panel = page.getByTestId('position-health');
  await boardTool(page, 'Review', 'Position health');
  await expect(panel.getByRole('img', { name: 'You king safety: low' })).toBeVisible();
  await page.getByRole('button', { name: 'Close dialog' }).click();
  for (const move of review.moves.slice(0, 3)) {
    await page.getByRole('button', { name: 'Next', exact: true }).click();
    await boardTool(page, 'Review', 'Position health');
    await expect(panel.getByRole('img', { name: 'You king safety: low, falling' })).toBeVisible();
    await expect(panel.getByRole('columnheader', { name: 'Opponent' })).toBeVisible();
    expect(requests.at(-1)).toMatchObject({ fen: move.fen, previous_fen: move.source_fen, learner: 'black' });
    await page.getByRole('button', { name: 'Close dialog' }).click();
  }
});

test('waiting for Position health does not move the review board or show an old reading', async ({ page }) => {
  const id = '00000000-0000-0000-0000-000000000417';
  const review = makeGameReview({ game_id: id, owner_color: 'black' });
  await page.route(`**/v1/games/${id}/review`, route => route.fulfill({ json: review }));
  await page.route(`**/v1/games/${id}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
  // The second reply is held until the test has measured the busy panel.
  let hold: Promise<void> | null = null;
  let release = () => {};
  await page.route('**/v1/analysis/position/health', async route => {
    const { fen } = route.request().postDataJSON() as { fen: string };
    if (hold) await hold;
    await route.fulfill({ json: healthFor(fen) });
  });
  await page.goto('/games/' + id + '/analysis?ply=0');
  const panel = page.getByTestId('position-health');
  const board = page.getByTestId('review-board');
  await expect(board).toBeVisible();
  const before = await board.boundingBox();
  hold = new Promise(resolve => { release = resolve; });
  await boardTool(page, 'Review', 'Position health');
  await expect(panel).toHaveAttribute('aria-busy', 'true');
  await expect(panel.getByRole('img')).toHaveCount(0);
  expect(await board.boundingBox()).toEqual(before);
  release();
  await expect(panel.getByRole('img', { name: 'You king safety: low, falling' })).toBeVisible();
  await expect(panel).toHaveAttribute('aria-busy', 'false');
  expect(await board.boundingBox()).toEqual(before);
});

test('a fast reply never shows the Updating label', async ({ page }) => {
  const id = '00000000-0000-0000-0000-000000000418';
  const review = makeGameReview({ game_id: id, owner_color: 'black' });
  await page.route(`**/v1/games/${id}/review`, route => route.fulfill({ json: review }));
  await page.route(`**/v1/games/${id}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
  // Sample the label on every frame from the first paint: the mount and three steps.
  await page.addInitScript(() => {
    const w = window as unknown as { shown: boolean };
    w.shown = false;
    const sample = () => {
      if (document.querySelector('.position-health__updating')?.textContent) w.shown = true;
      requestAnimationFrame(sample);
    };
    requestAnimationFrame(sample);
  });
  await page.goto('/games/' + id + '/analysis?ply=0');
  const panel = page.getByTestId('position-health');
  for (let step = 0; step < 3; step++) {
    await page.getByRole('button', { name: 'Next', exact: true }).click();
    await boardTool(page, 'Review', 'Position health');
    await expect(panel).toHaveAttribute('aria-busy', 'false');
    await page.getByRole('button', { name: 'Close dialog' }).click();
  }
  expect(await page.evaluate(() => (window as unknown as { shown: boolean }).shown)).toBe(false);
});

// #251: WebKitGTK sets the bold "good" about 34 px wide, and a 2.6em (33.8 px) column broke it into
// "goo" / "d". Wider letters stand in for that rounding here; every level word stays whole.
for (const width of [1598, 1280, 390]) {
  test(`health level words stay whole when the font sets them wider, ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 975 });
    await openAnalysis(page);
    await boardTool(page, 'Analysis', 'Position health');
    const panel = page.getByTestId('position-health');
    await panel.getByRole('button', { name: 'Show factors' }).click();
    await expect(panel.getByRole('img', { name: 'White overall: fair, falling' })).toBeVisible();
    await page.addStyleTag({ content: '.health-meter__word { letter-spacing: 0.6px; }' });
    const words = await panel.locator('.health-meter__word').evaluateAll(items => items.map(item => {
      const range = document.createRange();
      range.selectNodeContents(item);
      const box = item.getBoundingClientRect();
      return { word: item.textContent, lines: new Set([...range.getClientRects()].map(rect => Math.round(rect.top))).size,
        fits: item.scrollWidth <= Math.ceil(box.width) };
    }));
    expect(words.length).toBeGreaterThan(0);
    expect(words.filter(word => word.lines !== 1 || !word.fits)).toEqual([]);
  });
}
