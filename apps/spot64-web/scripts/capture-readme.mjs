// Capture the README scenes from the real app: a running `spot64-cli serve` with
// Stockfish and an empty database, driven by headless Chromium. Each scene writes
// numbered PNG frames and a frames.json (file and seconds on screen) that
// scripts/readme-media/make_gifs.py turns into a GIF.
// Still screenshots for the README and docs are also written at the root of <frames>.
//
//   node scripts/capture-readme.mjs --base http://127.0.0.1:8011 \
//     --pgn ../../scripts/readme-media/john-janowski.pgn --side black \
//     --move "16... Rxc6" --out <frames>
//
// Run it from apps/spot64-web. john-janowski.pgn is game 31 of Edward Lasker's "Chess
// Strategy" (second edition, translated by J. du Mont, 1915) as the annotated corpus
// parsed it: key lasker_chess_strategy-31, source settings in
// scripts/annotated-corpus.toml. The name "John" is as the parser read it; the event and
// date are unknown.
//
// The game is a real game given as PGN; --move is the owner's move that the review marks
// as a key moment, as the review's move list labels it. Nothing is mocked: every screen
// comes from the server.
import { chromium } from '@playwright/test';
import { Chess } from 'chess.js';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { parseArgs } from 'node:util';

const { values: args } = parseArgs({
  options: {
    base: { type: 'string' },
    pgn: { type: 'string' },
    side: { type: 'string' },
    move: { type: 'string' },
    out: { type: 'string' },
  },
});
for (const name of ['base', 'pgn', 'side', 'move', 'out']) {
  if (!args[name]) throw new Error(`--${name} is required`);
}
if (args.side !== 'white' && args.side !== 'black') throw new Error('--side must be white or black');

const pgn = await readFile(args.pgn, 'utf-8');
const [, number, dots, san] = args.move.match(/^(\d+)(\.\.\.|\.)\s*(\S+)$/) ?? [];
if (!san) throw new Error(`--move ${args.move} is not like "16... Rxc6"`);
const game = new Chess();
game.loadPgn(pgn);
const ply = (Number(number) - 1) * 2 + (dots === '...' ? 2 : 1);
const history = game.history();
if (history[ply - 1] !== san) throw new Error(`ply ${ply} of the game is ${history[ply - 1]}, not ${san}`);
const { White: white, Black: black } = game.getHeaders();
const before = new Chess();
for (const move of history.slice(0, ply - 1)) before.move(move);
const escape = text => text.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

const browser = await chromium.launch();
const context = await browser.newContext({
  viewport: { width: 1440, height: 1000 }, colorScheme: 'dark', reducedMotion: 'reduce',
});
const page = await context.newPage();
page.setDefaultTimeout(120_000);

function scene(name) {
  const frames = [];
  return {
    async frame(seconds) {
      const file = `${String(frames.length + 1).padStart(2, '0')}.png`;
      await mkdir(`${args.out}/${name}`, { recursive: true });
      await page.waitForTimeout(300);
      await page.screenshot({ path: `${args.out}/${name}/${file}` });
      frames.push({ file, seconds });
    },
    async done() {
      await writeFile(`${args.out}/${name}/frames.json`, JSON.stringify(frames, null, 2) + '\n');
    },
  };
}

const main = () => page.locator('main');
const top = () => page.evaluate(() => window.scrollTo(0, 0));
// Scroll so that the element starts a little below the top of the window.
const toTop = locator => locator.evaluate(element => {
  element.scrollIntoView({ block: 'start' });
  window.scrollBy(0, -24);
});

async function capture() {
  await page.goto(args.base);
  await page.getByRole('button', { name: 'Start game' }).waitFor();
  await page.getByRole('button', { name: 'Settings', exact: true }).click();
  await page.getByRole('button', { name: 'Edit name' }).click();
  await page.getByRole('textbox', { name: 'Display name' }).fill('Demo player');
  await page.getByRole('region', { name: 'Display name' }).getByRole('button', { name: 'Save', exact: true }).click();
  await page.getByText('Display name saved.').waitFor();

  // Scene 1: focus on the PGN form, not the unrelated online service names.
  // The narrower viewport puts the two import forms on separate rows.
  const importing = scene('import');
  await page.setViewportSize({ width: 900, height: 640 });
  await page.goto(`${args.base}/import`);
  const pgnForm = page.getByRole('region', { name: 'Import your game' });
  await page.getByLabel('Your side').selectOption({ label: args.side === 'white' ? 'White' : 'Black' });
  await page.getByLabel('PGN game text').fill(pgn);
  await toTop(pgnForm);
  await importing.frame(3);
  await page.getByRole('button', { name: 'Import PGN', exact: true }).click();
  await page.waitForFunction(
    () => /Explore analysis board/.test(document.querySelector('main').innerText)
      && !/Analyzing game|Importing\.\.\./.test(document.querySelector('main').innerText),
    null, { timeout: 600_000, polling: 500 },
  );
  await toTop(page.getByLabel('PGN game text'));
  await importing.frame(2);
  await page.goto(`${args.base}/games`);
  const gameLink = main().getByRole('button', { name: `${white} vs ${black}`, exact: true });
  await gameLink.waitFor();
  await importing.frame(3);
  await importing.done();

  // Scene 2: the turning point: the move on the board and the graph, then its key
  // moment, then a retry of the moment.
  const turning = scene('turning-point');
  await page.setViewportSize({ width: 1440, height: 1000 });
  await gameLink.click();
  await page.getByRole('heading', { name: 'Your mistakes' }).waitFor();
  await page.getByTestId(`review-key-moment-${ply}`).getByRole('radio').check();
  await page.getByTestId('mistake').waitFor();
  await top();
  await turning.frame(3);
  // The probability graph is already visible alongside the board on desktop.
  const mistakes = page.getByRole('region', { name: 'Your mistakes' });
  await turning.frame(5);
  await page.screenshot({ path: `${args.out}/screenshot-game-review.png` });
  await mistakes.getByRole('button', { name: 'Retry', exact: true }).click();
  const retry = mistakes.getByRole('region', { name: /^Retry \d/ });
  await retry.waitFor();
  await page.waitForLoadState('networkidle');
  await top();
  await turning.frame(4);
  await turning.done();

  // Scene 3: the position before that move on the Analysis board, its engine lines and
  // their explanation; selecting a claim highlights the moves it cites.
  const board = scene('analysis-board');
  await page.goto(`${args.base}/analysis`);
  // Let the initial position's search release the engine before validating the FEN.
  const lines = page.getByTestId('multipv-lines');
  await lines.getByRole('button', { name: 'Explain lines' }).waitFor();
  await page.getByRole('button', { name: 'Analysis tools', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Load position', exact: true }).click();
  await page.getByPlaceholder('Paste FEN here').fill(before.fen());
  await page.getByRole('button', { name: 'Load FEN' }).click();
  await page.getByText(`New position. ${before.turn() === 'w' ? 'White' : 'Black'} to move.`, { exact: true }).waitFor({ state: 'attached' });
  await lines.getByRole('button', { name: 'Explain lines' }).waitFor();
  await top();
  await board.frame(3);
  await page.screenshot({ path: `${args.out}/screenshot-analysis-board.png` });
  // The engine pane is already visible alongside the board on desktop.
  await lines.getByRole('button', { name: 'Explain lines' }).click();
  const claims = page.getByRole('list', { name: 'Explanation claims' });
  await claims.waitFor({ timeout: 300_000 });
  await claims.scrollIntoViewIfNeeded();
  await board.frame(4);
  // Each claim is selected by its line label, "Line N · <first move>: Preview line".
  const claim = claims.getByRole('button', { name: new RegExp(`^Line \\d+ · ${escape(san)}: Preview line$`) }).first();
  await claim.click();
  await claim.scrollIntoViewIfNeeded();
  await board.frame(4);
  // Keep the selected claim pinned rather than hover a different claim as the pane scrolls.
  await page.mouse.move(0, 0);
  await lines.locator('[data-cited="true"]').first().scrollIntoViewIfNeeded();
  await board.frame(3);
  await board.done();
  // The two-column desktop layout has room for all the individual meter segments.
  await page.setViewportSize({ width: 1200, height: 1000 });
  await page.getByRole('button', { name: 'Analysis tools', exact: true }).click();
  await page.getByRole('menuitem', { name: 'Position health', exact: true }).click();
  const health = page.getByRole('dialog', { name: 'Position health' });
  await health.getByRole('button', { name: 'Show factors' }).click();
  await health.getByRole('table').waitFor();
  await health.screenshot({ path: `${args.out}/position-health.png` });
  await page.setViewportSize({ width: 1440, height: 1000 });

  // Still images of the learner's next moves and an ordinary live game.
  await page.goto(args.base);
  await page.getByRole('link', { name: 'See more' }).waitFor();
  await page.screenshot({ path: `${args.out}/screenshot-today.png` });
  await page.goto(`${args.base}/play`);
  await page.getByTestId('player-color-select').selectOption('white');
  await page.getByTestId('bot-level-select').selectOption('1');
  await page.getByTestId('start-btn').click();
  const chessboard = page.getByTestId('chessground-board');
  await chessboard.waitFor();
  const bounds = await chessboard.locator('cg-board').boundingBox();
  const square = bounds.width / 8;
  await page.mouse.click(bounds.x + 4.5 * square, bounds.y + 6.5 * square); // e2
  await page.mouse.click(bounds.x + 4.5 * square, bounds.y + 4.5 * square); // e4
  await page.getByText(/Black played .* White to move/).first().waitFor({ state: 'attached' });
  const tools = page.getByRole('button', { name: 'Tools', exact: true });
  await tools.click();
  const playHealth = page.getByRole('region', { name: 'Position meters' });
  await playHealth.getByRole('table').waitFor();
  await toTop(playHealth);
  await page.screenshot({ path: `${args.out}/play-health-meters.png` });
  await tools.click();
  const hint = page.getByRole('button', { name: 'Hint', exact: true });
  for (let step = 1; step <= 3; step += 1) await hint.click();
  await page.getByRole('button', { name: /^Show line for / }).first().waitFor();
  await top();
  await page.screenshot({ path: `${args.out}/screenshot-play.png` });

  await page.goto(`${args.base}/settings`);
  await page.getByRole('heading', { name: 'Settings', exact: true }).waitFor();
  await page.getByRole('region', { name: 'Puzzle library' }).getByText(/installed|add puzzles/).waitFor();
  await page.screenshot({ path: `${args.out}/screenshot-settings.png`, fullPage: true });
}

try {
  await capture();
} catch (error) {
  // Keep what the page showed, then fail.
  await page.screenshot({ path: `${args.out}/failure.png`, fullPage: true });
  throw error;
} finally {
  await browser.close();
}
