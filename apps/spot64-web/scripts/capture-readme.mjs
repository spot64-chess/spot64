// Capture the README scenes from the real app: a running `spot64-cli serve` with
// Stockfish and an empty database, driven by headless Chromium. Each scene writes
// numbered PNG frames and a frames.json (file and seconds on screen) that
// scripts/readme-media/make_gifs.py turns into a GIF.
// Still screenshots for the README and docs are also written at the root of <frames>; copy them to assets/.
//
// From the repository root, build the web app and serve it with a fresh database:
//   pnpm --dir apps/spot64-web run build
//   SPOT64_DATABASE_URL="sqlite:////absolute/path/to/new-capture.db" \
//     uv run --no-sync spot64-cli serve --no-browser --port 8411
//
// From apps/spot64-web (with Playwright Chromium installed):
//   pnpm exec node scripts/capture-readme.mjs --base http://127.0.0.1:8411 \
//     --pgn ../../scripts/readme-media/john-janowski.pgn --side black \
//     --move "16... Rxc6" --out <frames>
//
// john-janowski.pgn is game 31 of Edward Lasker's "Chess
// Strategy" (second edition, translated by J. du Mont, 1915) as the annotated corpus
// parsed it: key lasker_chess_strategy-31, source settings in
// scripts/annotated-corpus.toml. The name "John" is as the parser read it; the event and
// date are unknown.
//
// The game is a real game given as PGN; --move is the owner's move that the review marks
// as a key moment, as the review's move list labels it. Nothing is mocked: every screen
// comes from the server.
import { chromium, expect } from '@playwright/test';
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
const history = game.history({ verbose: true });
const mistakeMove = history[ply - 1];
if (mistakeMove?.san !== san) throw new Error(`ply ${ply} of the game is ${mistakeMove?.san}, not ${san}`);
const { White: white, Black: black } = game.getHeaders();
const approach = history.slice(Math.max(0, ply - 3), ply - 1);
const startingFen = (approach[0] ?? mistakeMove).before;
const desktop = { width: 1280, height: 900 };
const browser = await chromium.launch();
const context = await browser.newContext({ viewport: desktop, colorScheme: 'dark', reducedMotion: 'reduce' });
const page = await context.newPage();
page.setDefaultTimeout(120_000);

async function picture(path, options) {
  await page.mouse.move(0, 0);
  await page.locator('html:not([data-pending-board-texture])').waitFor({ state: 'attached' });
  await page.screenshot({ path: `${args.out}/${path}`, animations: 'disabled', ...options });
}

async function scene(name, options) {
  const frames = [];
  await mkdir(`${args.out}/${name}`, { recursive: true });
  return {
    async frame(seconds) {
      const file = `${String(frames.length + 1).padStart(2, '0')}.png`;
      await picture(`${name}/${file}`, options);
      frames.push({ file, seconds });
    },
    async done() {
      await writeFile(`${args.out}/${name}/frames.json`, JSON.stringify(frames, null, 2) + '\n');
    },
  };
}

const main = page.getByRole('main');
const button = (name, area = page) => area.getByRole('button', { name, exact: true });
const navigate = name => button(name, page.getByRole('navigation', { name: 'Main navigation' })).click();
const top = () => page.evaluate(() => window.scrollTo(0, 0));
const reveal = locator => locator.evaluate(element => element.scrollIntoView({ block: 'start', inline: 'nearest' }));

async function capture() {
  await page.goto(args.base);
  await expect(button('Start game')).toBeEnabled({ timeout: 120_000 });
  await picture('screenshot-play-setup.png');

  // Open Import games from Review. Frame only the PGN form, not the online form.
  await navigate('Review');
  await main.getByRole('link', { name: 'Import games', exact: true }).click();
  const pgnForm = main.getByRole('region', { name: 'Import your game' });
  await pgnForm.getByLabel('Your side').selectOption(args.side);
  await pgnForm.getByLabel('PGN game text').fill(pgn);
  await top();
  const form = await pgnForm.boundingBox();
  const importing = await scene('import', {
    clip: { x: Math.floor(form.x) - 8, y: Math.floor(form.y) - 8, width: Math.ceil(form.width) + 16, height: 736 },
  });
  await importing.frame(4);
  await button('Import PGN', pgnForm).click();
  await button('Explore analysis board', pgnForm).waitFor({ timeout: 600_000 });
  await importing.frame(3);
  await importing.done();

  // Replay the mistake's example line and then retry from the same board.
  await navigate('Review');
  await button(`${white} vs ${black}`, main).click();
  const mistakes = main.getByRole('region', { name: 'Your mistakes' });
  await mistakes.getByTestId(`review-key-moment-${ply}`).getByRole('radio').check();
  const mistake = mistakes.getByTestId('mistake');
  const playLine = button('Play the line', mistake);
  await playLine.waitFor();
  await top();
  const turning = await scene('turning-point');
  await turning.frame(5);
  await picture('screenshot-game-review.png');
  await playLine.click();
  await button('Return to position', mistake).waitFor();
  const nextMove = button('Next move', mistake);
  if (await nextMove.isEnabled()) await nextMove.click();
  await turning.frame(4);
  await button('Return to position', mistake).click();
  await button('Retry', mistakes).click();
  await button('Show answer', mistakes.getByRole('region', { name: /^Retry \d/ })).waitFor();
  await turning.frame(4);
  await turning.done();

  // Scene 3: the position before that move on the Analysis board, its engine lines and
  // their explanation; selecting a claim highlights the moves it cites.
  const board = await scene('analysis-board');
  await navigate('Review');
  await main.getByRole('link', { name: 'Analyse a position', exact: true }).click();
  // Let the initial position's search release the engine before validating the FEN.
  const lines = page.getByTestId('multipv-lines');
  const explain = button('Explain lines', lines);
  await explain.waitFor();
  await button('Analysis tools').click();
  await page.getByRole('menuitem', { name: 'Load position', exact: true }).click();
  await page.getByPlaceholder('Paste FEN here').fill(startingFen);
  await button('Load FEN').click();
  const sideToMove = startingFen.split(' ')[1] === 'w' ? 'White' : 'Black';
  await page.getByText(`New position. ${sideToMove} to move.`, { exact: true }).waitFor({ state: 'attached' });
  const entry = main.getByRole('textbox', { name: /Move/ }).first();
  for (const move of approach) {
    await explain.waitFor();
    await entry.fill(move.san);
    await entry.press('Enter');
    const [, side, , , , fullMove] = move.before.split(' ');
    const label = `${fullMove}${side === 'w' ? '.' : '...'} ${move.san}`;
    await main.getByText(`After ${label}.`).first().waitFor({ state: 'attached' });
  }
  await explain.waitFor();
  await top();
  await board.frame(3);
  await picture('screenshot-analysis-board.png');
  await explain.click();
  const reasons = lines.getByRole('list', { name: 'Reasons', exact: true });
  const claim = reasons.getByRole('button', { name: /: Preview line$/ }).first();
  await claim.waitFor({ timeout: 300_000 });
  await reveal(reasons);
  await top();
  await board.frame(5);
  await claim.click();
  await page.mouse.move(0, 0);
  await reveal(lines.locator('[data-cited="true"]').first());
  await top();
  await board.frame(5);
  await board.done();
  await claim.click();

  await button('Analysis tools').click();
  await page.getByRole('menuitem', { name: 'Position health', exact: true }).click();
  const health = page.getByRole('dialog', { name: 'Position health' });
  await button('Show factors', health).click();
  await health.getByRole('table').waitFor();
  await health.screenshot({ path: `${args.out}/position-health.png`, animations: 'disabled' });
  await button('Close dialog', health).click();

  // Capture Today before starting a new game so it shows the imported review.
  await navigate('Today');
  await main.getByRole('link', { name: 'See more' }).waitFor();
  await picture('screenshot-today.png', { clip: { x: 0, y: 0, width: desktop.width, height: 580 } });
  await page.setViewportSize({ width: 1600, height: 940 });
  await navigate('Play');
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
  const tools = button('Tools');
  await tools.click();
  const playHealth = main.getByRole('region', { name: 'Position meters' });
  await playHealth.getByRole('table').waitFor();
  await reveal(playHealth);
  await top();
  await picture('play-health-meters.png');
  await tools.click();

  const hint = button('Hint');
  await hint.click();
  await expect(hint).toBeEnabled({ timeout: 60_000 });
  await hint.click();
  await button('Close hints').waitFor();
  await expect(hint).toBeEnabled({ timeout: 60_000 });
  await top();
  await picture('screenshot-play.png');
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
