import { test, expect, type Locator } from '@playwright/test';
import { boardTool, checkFen, reviewBoardStatus } from './game-analysis';
import { movePiece } from './board';
import { prepareToday } from './today';
import { makeGameReview, reviewComparison } from '../../src/components/review.test-fixtures';
import { Chess } from 'chess.js';
import { readFile } from 'node:fs/promises';
import type { GameRead, PlaySessionRead, PositionExplanationRead } from '../../src/api/types';

test.beforeEach(async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/analysis/position', async route => {
    const { fen } = route.request().postDataJSON() as { fen: string };
    const game = new Chess(fen);
    const lines = game.isGameOver() ? [] : game.moves({ verbose: true }).slice(0, 3).map(move => ({
      score_cp: 25, mate: null,
      moves: [{ uci: `${move.from}${move.to}${move.promotion ?? ''}`, san: move.san }],
    }));
    await route.fulfill({ json: { fen: game.fen(), lines } });
  });
});

test('the arrow keys walk the line and its variation, and the panes start with the board', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/analysis');
  await movePiece(page, page.locator('.cg-wrap'), 'e2', 'e4');
  const sheet = page.getByRole('list', { name: 'Current moves' });
  const open = sheet.locator('[aria-current="step"]');
  await expect(open).toHaveAccessibleName('1. e4');
  await page.keyboard.press('Home');
  await expect(open).toHaveText('Initial position');
  await movePiece(page, page.locator('.cg-wrap'), 'd2', 'd4');
  await expect(open).toHaveAccessibleName('Variation: 1. d4');
  await page.keyboard.press('ArrowUp');
  await expect(open).toHaveAccessibleName('1. e4');
  await page.keyboard.press('ArrowDown');
  await expect(open).toHaveAccessibleName('Variation: 1. d4');
  const board = (await page.locator('.cg-wrap').boundingBox())!;
  const bar = (await page.getByRole('group', { name: 'Replay navigation' }).boundingBox())!;
  const panes = (await page.getByRole('region', { name: 'Analysis controls' }).boundingBox())!;
  const tools = (await page.getByRole('button', { name: 'Analysis tools' }).boundingBox())!;
  expect(Math.abs(panes.y - board.y)).toBeLessThanOrEqual(40);
  expect(tools.y).toBeLessThan(panes.y);
  expect(bar.y + bar.height).toBeLessThanOrEqual(900);
});

test('the board takes the window height at 1280 x 800 and the tools need no scrolling of their own', async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.goto('/analysis');
  const board = (await page.locator('.cg-wrap').boundingBox())!;
  expect(board.width).toBeGreaterThanOrEqual(64 * 8);
  expect(Math.abs(board.width - board.height)).toBeLessThanOrEqual(1);
  await expect(page.getByRole('button', { name: 'Analysis tools' })).toBeInViewport();
  await expect(page.getByLabel('FEN', { exact: true })).toHaveCount(0);
  await boardTool(page, 'Analysis', 'Load position');
  await expect(page.getByRole('dialog', { name: 'Load position' })).toBeInViewport();
});

test('twenty moves stay readable beside the board with Annotate and Explain lines open', async ({ page }) => {
  await page.route('**/v1/analysis/position/explanation', async route => {
    const { fen } = route.request().postDataJSON() as { fen: string };
    const lines = new Chess(fen).moves({ verbose: true }).slice(0, 4).map((move, index) => ({
      line_id: `line-${index + 1}`, rank: index + 1, score_cp: 25, mate: null,
      moves: [{ uci: `${move.from}${move.to}`, san: move.san }],
    }));
    const claims = lines.map(line => {
      const move = line.moves[0];
      const sentences = [
        { kind: 'advice', text: 'Look at the position after the move.', detail: null, origin_fen: null, moves: [], squares: [], premises: [] },
        { kind: 'line', text: `${move.san} moves the piece to ${move.uci.slice(2)}.`, detail: move.san, origin_fen: fen, moves: [move.uci], squares: [], premises: [] },
        { kind: 'fact', text: 'The engine scores this candidate at +0.25 pawns.', detail: 'The engine scores this candidate at +0.25 pawns.', origin_fen: fen, moves: [], squares: [], premises: [] },
      ];
      return { line_id: line.line_id, evidence_ref: line.line_id, moves: [move.uci],
        text: sentences.map(sentence => sentence.text).join(' '), sentences };
    });
    await route.fulfill({ json: { fen, source: 'narrator', fallback_reason: null,
      text: claims.map(claim => claim.text).join(' '), lines, facts: {}, claims } });
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/analysis');
  await page.getByRole('button', { name: 'Type a move' }).click();
  const entry = page.getByLabel('Move to play');
  for (const move of ['e4', 'e5', 'Nf3', 'Nc6', 'Bb5', 'a6', 'Ba4', 'Nf6', 'O-O', 'Be7', 'Re1', 'b5', 'Bb3', 'd6', 'c3', 'O-O', 'h3', 'Nb8', 'd4', 'Nbd7']) {
    await entry.fill(move);
    await entry.press('Enter');
    await expect(entry).toHaveValue('');
  }
  await page.getByText('Annotate', { exact: true }).click();
  const middle = async (locator: Locator) => { const box = (await locator.boundingBox())!; return box.y + box.height / 2; };
  const explain = page.getByRole('button', { name: /^Explain lines/ });
  expect(Math.abs(await middle(page.getByRole('switch', { name: 'Engine' })) - await middle(explain))).toBeLessThanOrEqual(1);
  await explain.click();
  await expect(page.getByRole('list', { name: 'Reasons' }).getByRole('listitem')).toHaveCount(4);
  const sheet = page.getByRole('list', { name: 'Current moves' });
  expect((await sheet.boundingBox())!.height).toBeGreaterThanOrEqual(120);
  for (const name of ['1. e4', '10... Nbd7']) await expect(sheet.getByRole('button', { name, exact: true })).toBeInViewport();
});

test('the analysis stays after visiting another page and after a reload', async ({ page }) => {
  await page.goto('/analysis');
  await movePiece(page, page.locator('.cg-wrap'), 'e2', 'e4');
  await movePiece(page, page.locator('.cg-wrap'), 'e7', 'e5');
  const open = page.getByRole('list', { name: 'Current moves' }).locator('[aria-current="step"]');
  await expect(open).toHaveAccessibleName('1... e5');
  await page.getByRole('main').getByRole('link', { name: 'Review', exact: true }).click();
  await page.getByRole('link', { name: 'Analyse a position' }).click();
  await expect(open).toHaveAccessibleName('1... e5');
  await page.reload();
  await expect(open).toHaveAccessibleName('1... e5');
  await expect(page.locator('.coach-board__foot [role="status"]')).toContainText('After 1... e5. White to move.');
});

test('each engine line is one Tab stop', async ({ page }) => {
  await page.goto('/analysis');
  await expect(page.getByLabel('Line 1 evaluation +0.25')).toBeVisible();
  await page.getByRole('switch', { name: 'Engine' }).focus();
  for (const name of ['Play line 1 to 1.', 'Show all of line 1', 'Play line 2 to 1.', 'Show all of line 2', 'Play line 3 to 1.']) {
    await page.keyboard.press('Tab');
    await expect(page.locator(':focus')).toHaveAttribute('aria-label', new RegExp(`^${name}`));
  }
});

test('keyboard selection keeps the review board still and Escape returns focus', async ({ page }) => {
  const gameId = '00000000-0000-0000-0000-000000000001';
  const review = makeGameReview({ game_id: gameId });
  review.moves[4].band = 'mistake';
  review.key_moments.push({
    ...review.key_moments[0], ply: 5, lesson_id: 'other-mistake',
    lesson: { ...review.key_moments[0].lesson, source: { ...review.key_moments[0].lesson.source, fen: review.moves[4].source_fen } },
  });
  await page.route(`**/v1/games/${gameId}/review`, route => route.fulfill({ json: review }));
  await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto(`/games/${gameId}/analysis`);
  const first = page.getByRole('radio', { name: /^2[.] Bc4/ });
  const second = page.getByRole('radio', { name: /^3[.] Qh5/ });
  await expect(first).toBeChecked();
  const board = page.getByTestId('review-board');
  const original = await board.boundingBox();
  await first.focus();
  await page.keyboard.press('ArrowRight');
  await expect(second).toBeChecked();
  await expect(second).toBeFocused();
  await expect(page.getByTestId('review-move-5')).toHaveAttribute('aria-current', 'step');
  expect(await board.boundingBox()).toEqual(original);

  const retry = page.getByRole('button', { name: 'Retry', exact: true });
  await retry.focus();
  await page.keyboard.press('Enter');
  await expect(page.locator('main cg-board')).toHaveCount(1);
  await page.keyboard.press('Escape');
  await expect(retry).toBeFocused();
  await expect(second).toBeChecked();
  const tools = page.getByRole('button', { name: 'Review tools' });
  await tools.focus();
  await page.keyboard.press('Enter');
  const opened = page.getByRole('menu');
  await expect(opened).toBeVisible();
  await page.keyboard.press('End');
  await expect(opened.getByRole('menuitem').last()).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(opened).toHaveCount(0);
  await expect(tools).toBeFocused();
});

for (const colorScheme of ['light', 'dark'] as const) {
  test(`the selected notation move and its number are readable in ${colorScheme}`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await page.goto('/analysis');
    await movePiece(page, page.locator('.cg-wrap'), 'e2', 'e4');
    const open = page.getByRole('list', { name: 'Current moves' }).locator('[aria-current="step"]');
    const readable = async (name: string) => {
      await expect(open).toHaveAccessibleName(name);
      await expect.poll(() => open.evaluate(button => {
        const luminance = (color: string) => {
          const [r, g, b] = color.match(/[\d.]+/g)!.slice(0, 3).map(Number).map(value => value / 255)
            .map(value => value <= 0.03928 ? value / 12.92 : ((value + 0.055) / 1.055) ** 2.4);
          return 0.2126 * r + 0.7152 * g + 0.0722 * b;
        };
        const background = luminance(getComputedStyle(button).backgroundColor);
        return Math.min(...[button, button.querySelector('.notation-number')!].map(part => {
          const text = luminance(getComputedStyle(part).color);
          return (Math.max(text, background) + 0.05) / (Math.min(text, background) + 0.05);
        }));
      })).toBeGreaterThanOrEqual(4.5);
    };
    await readable('1. e4');
    await page.keyboard.press('Home');
    await movePiece(page, page.locator('.cg-wrap'), 'd2', 'd4');
    await readable('Variation: 1. d4');
  });
}

test('analysis board accepts a real pointer move before starting a player-owned game', async ({ page }) => {
  let createdGame: GameRead | null = null;
  await page.route('**/v1/players', async route => {
    const { id } = route.request().postDataJSON() as { id: string };
    await route.fulfill({ json: { id, preferences: {}, access_token: 'test-token' } });
  });
  await page.route('**/v1/games', async route => {
    const request = route.request().postDataJSON() as { owner_color: string; pgn: string };
    expect(request.owner_color).toBe('black');
    createdGame = { id: 'test-game', pgn: request.pgn, white: 'White', black: 'Black', result: '*', variant: 'chess' };
    await route.fulfill({ json: createdGame });
  });
  await page.route('**/v1/games/test-game', async route => {
    if (!createdGame) throw new Error('Play requested the game before creating it');
    await route.fulfill({ json: createdGame });
  });
  await page.route('**/v1/play-sessions', async route => {
    const request = route.request().postDataJSON() as {
      player_id: string; game_id: string; opponent_config: Record<string, string>;
    };
    const session: PlaySessionRead = {
      id: 'test-session', status: 'active', player_id: request.player_id,
      game_id: request.game_id, opponent_config: request.opponent_config,
      coach_mode: false, player_color: 'black', opponent_move: null, sparring: null, assistance_modes: [],
    };
    await route.fulfill({ json: session });
  });

  await page.goto('/');
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Review', exact: true }).click();
  await page.getByRole('link', { name: 'Analyse a position' }).click();
  await expect(page.getByRole('heading', { name: 'Analysis board' })).toBeVisible();

  await boardTool(page, 'Analysis', 'Load position');
  const fenInput = page.getByPlaceholder('Paste FEN here');
  await fenInput.fill('rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq c6 0 2');
  await page.getByRole('button', { name: 'Load FEN' }).click();
  await expect(page.getByText('New position. White to move.', { exact: true })).toBeAttached();
  await movePiece(page, page.locator('.cg-wrap'), 'e4', 'e5');
  await checkFen(page, 'rnbqkbnr/pp1ppppp/8/2p1P3/8/8/PPPP1PPP/RNBQKBNR b KQkq - 0 2');
  await boardTool(page, 'Analysis', 'Play from here');
  await expect(page.getByTestId('play-screen')).toBeVisible();
  await expect(page.getByTestId('session-info')).toContainText('Status: active');
});

test('opens an owned analysis deep link with active-player authorization', async ({ page }) => {
  const gameId = '00000000-0000-0000-0000-000000000001';
  let authorization = '';
  await page.addInitScript(() => {
    localStorage.setItem('spot64_player_id', 'player-1');
    localStorage.setItem('spot64_player_token:player-1', 'test-token');
  });
  await page.route(`**/v1/games/${gameId}/review`, async route => {
    authorization = route.request().headers().authorization ?? '';
    await route.fulfill({ json: makeGameReview({ game_id: gameId }) });
  });
  await page.route(`**/v1/games/${gameId}/analysis-status`, async route => {
    await route.fulfill({ json: { status: 'completed' } });
  });

  await page.goto(`/games/${gameId}/analysis`);

  await expect(page.getByRole('heading', { name: 'Game review' })).toBeVisible();
  await expect.poll(() => authorization).toBe('Bearer test-token');
});

test('renders a non-disclosing not-found state for a non-owned analysis deep link', async ({ page }) => {
  const gameId = '00000000-0000-0000-0000-000000000002';
  await page.addInitScript(() => {
    localStorage.setItem('spot64_player_id', 'player-1');
    localStorage.setItem('spot64_player_token:player-1', 'test-token');
  });
  await page.route(`**/v1/games/${gameId}/review`, async route => {
    await route.fulfill({ status: 404 });
  });
  await page.route(`**/v1/games/${gameId}/analysis-status`, async route => {
    await route.fulfill({ status: 404 });
  });

  await page.goto(`/games/${gameId}/analysis`);

  await expect(page.getByText('Game analysis was not found.')).toBeVisible();
  await expect(page.getByTestId('review-move-list').locator('li')).toHaveCount(0);
});

for (const source of ['lichess', 'chesscom']) {
  test(`imports ${source} only on submit and opens owned Review without a second job`, async ({ page }) => {
    const gameId = '00000000-0000-4000-8000-000000000088';
    let imports = 0;
    let jobs = 0;
    await page.route('**/v1/players/*/profile', route => route.fulfill({ json: { player_id: 'player-1', rating: 1500, display_name: 'Alice' } }));
    await page.route('**/v1/games/import-online', async route => {
      imports += 1;
      expect(route.request().headers().authorization).toBe('Bearer test-token');
      expect(route.request().postDataJSON()).toEqual({ source, username: 'Alice', max_games: 3 });
      await route.fulfill({ json: {
        imported_count: imports === 1 ? 1 : 0, duplicate_count: imports === 1 ? 0 : 1, skipped_count: 1,
        games: imports === 1 ? [{ id: gameId, white: 'Alice', black: 'Bob', result: '1-0', owner_color: 'white', analysis_job_id: 'job-88' }] : [],
        message: 'Skipped 1 non-standard game.',
      } });
    });
    await page.route('**/v1/analysis-jobs', async route => { jobs += 1; await route.fulfill({ status: 500 }); });
    await page.route(`**/v1/games/${gameId}/review`, async route => {
      expect(route.request().headers().authorization).toBe('Bearer test-token');
      await route.fulfill({ json: makeGameReview({ game_id: gameId }) });
    });
    await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
    await page.goto('/import');
    await page.getByLabel('Source', { exact: true }).selectOption(source);
    await page.getByLabel('Username', { exact: true }).fill('Alice');
    await page.getByLabel('Number of games').fill('3');
    await expect(page.getByLabel('PGN game text')).toBeVisible();
    expect(imports).toBe(0);
    await page.getByRole('button', { name: 'Import online games', exact: true }).click();
    await expect(page.getByText('1 game added. 1 skipped: not standard chess.')).toBeVisible();
    await page.getByRole('button', { name: 'Review Alice vs Bob' }).click();
    await expect(page).toHaveURL(new RegExp(`/games/${gameId}/analysis$`));
    await expect(page.getByRole('heading', { name: 'Game review' })).toBeVisible();
    expect(jobs).toBe(0);
    await page.goBack();
    await page.getByLabel('Source', { exact: true }).selectOption(source);
    await page.getByLabel('Username', { exact: true }).fill('Alice');
    await page.getByLabel('Number of games').fill('3');
    await page.getByRole('button', { name: 'Import online games', exact: true }).click();
    await expect(page.getByText('0 games added. 1 already in Your Games. 1 skipped: not standard chess.')).toBeVisible();
    await expect(page.getByRole('button', { name: 'Review Alice vs Bob' })).toHaveCount(0);
    expect(jobs).toBe(0);
  });
}

test('shows three White-perspective engine lines and commits a clicked PV prefix on a narrow screen', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const initialFen = new Chess().fen();
  let authorization = '';
  await page.route('**/v1/analysis/position', async route => {
    const { fen } = route.request().postDataJSON() as { fen: string };
    if (fen !== initialFen) return route.fallback();
    authorization = route.request().headers().authorization ?? '';
    await route.fulfill({ json: { fen, lines: [
      { score_cp: 42, mate: null, moves: [{ uci: 'e2e4', san: 'e4' }, { uci: 'e7e5', san: 'e5' }] },
      { score_cp: -20, mate: null, moves: [{ uci: 'd2d4', san: 'd4' }, { uci: 'd7d5', san: 'd5' }] },
      { score_cp: null, mate: -7, moves: [{ uci: 'g1f3', san: 'Nf3' }, { uci: 'd7d5', san: 'd5' }, { uci: 'g2g3', san: 'g3' }] },
    ] } });
  });
  await page.goto('/analysis');
  const engine = page.getByTestId('multipv-lines');
  await expect(engine.getByLabel('Line 1 evaluation +0.42')).toBeVisible();
  await expect(engine.getByLabel('Line 2 evaluation -0.20')).toBeVisible();
  await expect(engine.getByLabel('Line 3 evaluation −M7')).toBeVisible();
  expect(authorization).toBe('Bearer test-token');
  await engine.getByRole('button', { name: 'Play line 3 to 2. g3' }).click();
  const game = new Chess();
  game.move('Nf3'); game.move('d5'); game.move('g3');
  await checkFen(page, game.fen());
  await expect(page.getByRole('list', { name: 'Current moves' }).getByRole('button', { name: '2. g3' })).toHaveAttribute('aria-current', 'step');
  await expect(engine.getByLabel('Line 1 evaluation +0.25')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
});

test('retains sibling lines and downloads setup PGN with black-to-move variations', async ({ page }) => {
  await page.goto('/analysis');
  const fen = 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 17';
  await boardTool(page, 'Analysis', 'Load position');
  await page.getByLabel('FEN', { exact: true }).fill(fen);
  await page.getByRole('button', { name: 'Load FEN' }).click();
  await expect(page.getByText('New position. Black to move.', { exact: true })).toBeAttached();
  await movePiece(page, page.locator('.cg-wrap'), 'e7', 'e5');
  await checkFen(page,
    'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 18',
  );
  await movePiece(page, page.locator('.cg-wrap'), 'g1', 'f3');
  await expect(page.getByRole('button', { name: 'Make move' })).toBeEnabled();
  await page.getByRole('button', { name: 'First', exact: true }).click();
  await checkFen(page, fen);
  await movePiece(page, page.locator('.cg-wrap'), 'c7', 'c5');
  await checkFen(page,
    'rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 18',
  );
  await movePiece(page, page.locator('.cg-wrap'), 'b1', 'c3');
  const variations = page.getByRole('list', { name: 'Current moves' });
  await expect(variations.getByRole('button', { name: '18. Nf3' })).toBeVisible();
  await expect(variations.getByRole('button', { name: 'Variation: 18. Nc3' })).toHaveAttribute('aria-current', 'step');
  await variations.getByRole('button', { name: '17... e5' }).click();
  await checkFen(page,
    'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 18',
  );
  const downloadPromise = page.waitForEvent('download');
  await boardTool(page, 'Analysis', 'Download game (PGN)');
  const download = await downloadPromise;
  expect(download.suggestedFilename()).toBe('analysis.pgn');
  const path = await download.path();
  expect(path).not.toBeNull();
  const pgn = await readFile(path!, 'utf8');
  expect(pgn).toContain('[SetUp "1"]');
  expect(pgn).toContain(`[FEN "${fen}"]`);
  expect(pgn).toContain('17... e5 (17... c5 18. Nc3) 18. Nf3 *');
});

test('keeps the board usable and asks a busy engine again without a Retry press', async ({ page }) => {
  let requests = 0;
  await page.route('**/v1/analysis/position', async route => {
    requests += 1;
    if (requests > 1) return route.fallback();
    await route.fulfill({ status: 503, json: { detail: 'Engine busy. Retry shortly.' } });
  });
  await page.goto('/analysis');
  await expect(page.getByText('Analysing this position…')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Make move' })).toBeEnabled();
  await expect(page.getByRole('button', { name: 'Retry', exact: true })).toHaveCount(0);
  await expect(page.getByLabel('Line 1 evaluation +0.25')).toBeVisible();
  expect(requests).toBe(2);
  await movePiece(page, page.locator('.cg-wrap'), 'e2', 'e4');
  await checkFen(page,
    'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1',
  );
});

test('ignores stale analysis after A to B to A navigation', async ({ page }) => {
  const releases = Array.from({ length: 3 }, () => Promise.withResolvers<void>());
  const completed = Array.from({ length: 3 }, () => Promise.withResolvers<void>());
  let requests = 0;
  await page.route('**/v1/analysis/position', async route => {
    const index = requests++;
    if (index >= releases.length) return route.fallback();
    const { fen } = route.request().postDataJSON() as { fen: string };
    await releases[index].promise;
    const uci = index === 1 ? 'e7e5' : index === 0 ? 'd2d4' : 'e2e4';
    const san = index === 1 ? 'e5' : index === 0 ? 'd4' : 'e4';
    await route.fulfill({ json: { fen, lines: [{
      score_cp: index === 2 ? 55 : 111, mate: null, moves: [{ uci, san }],
    }] } });
    completed[index].resolve();
  });
  await page.goto('/analysis');
  await expect.poll(() => requests).toBe(1);
  await expect(page.getByRole('button', { name: 'Make move' })).toBeEnabled();
  await movePiece(page, page.locator('.cg-wrap'), 'e2', 'e4');
  await expect.poll(() => requests).toBe(2);
  await page.getByRole('button', { name: 'First', exact: true }).click();
  await expect.poll(() => requests).toBe(3);
  releases[2].resolve();
  await expect(page.getByLabel('Line 1 evaluation +0.55')).toBeVisible();
  releases[0].resolve(); releases[1].resolve();
  await Promise.all(completed.map(item => item.promise));
  await expect(page.getByLabel('Line 1 evaluation +0.55')).toBeVisible();
  await expect(page.getByLabel('Line 1 evaluation +1.11')).toHaveCount(0);
});

test('explains the engine lines and highlights the moves a claim cites', async ({ page }) => {
  // Template response of the server for recorded Stockfish 18 lines
  // (regenerate: uv run python tests/fixtures/write_analysis_explanation_e2e.py).
  const explanation = JSON.parse(await readFile(
    new URL('./fixtures/analysis-explanation-start.json', import.meta.url), 'utf8',
  )) as PositionExplanationRead;
  let requested: unknown = null;
  await page.route('**/v1/analysis/position/explanation', async route => {
    requested = route.request().postDataJSON();
    await route.fulfill({ json: explanation });
  });
  await page.goto('/analysis');
  const engine = page.getByTestId('multipv-lines');
  await engine.getByRole('button', { name: 'Explain lines' }).click();
  const claims = page.getByRole('list', { name: 'Reasons' });
  await expect(claims.getByRole('listitem')).toHaveCount(explanation.claims.length);
  expect(requested).toEqual({ player_id: expect.any(String), fen: new Chess().fen() });
  await expect(engine.getByLabel('Line 2 evaluation +0.35')).toBeVisible();
  await expect(engine.locator('[data-cited="true"]')).toHaveCount(0);

  const lineTwo = explanation.claims.find(claim => claim.line_id === 'line-2')!;
  const claim = claims.getByRole('button', { name: `Line 2 · ${explanation.lines[1].moves[0].san}: Preview line` });
  await claim.hover();
  const cited = engine.getByLabel('Engine line 2').locator('[data-cited="true"]');
  await expect(cited).toHaveCount(lineTwo.moves.length);
  await expect(engine.getByLabel('Engine line 1').locator('[data-cited="true"]')).toHaveCount(0);

  const first = explanation.claims[0];
  const opening = claims.getByRole('button', { name: `Line 1 · ${explanation.lines[0].moves[0].san}: Preview line` });
  await opening.click();
  await expect(opening).toHaveAttribute('aria-pressed', 'true');
  const preview = page.getByRole('status').filter({ hasText: 'Line preview.' });
  await expect(preview).toBeVisible();
  const otherMove = engine.getByLabel('Engine line 2').getByRole('button').first();
  await otherMove.hover();
  await claim.hover();
  await expect(preview).toBeVisible();
  await otherMove.focus();
  await claim.focus();
  await expect(preview).toBeVisible();
  await expect(engine.locator('[data-cited="true"]')).toHaveText(
    explanation.lines[0].moves.slice(0, first.moves.length).map(move => move.san),
  );
});

for (const viewport of [{ width: 1919, height: 1024 }, { width: 320, height: 640 }]) {
  test(`Review explanation labels sit beside their text at ${viewport.width} px`, async ({ page }) => {
    // The label names the line and its first move, which outgrew a fixed column and covered the text (#43).
    const explanation = JSON.parse(await readFile(
      new URL('./fixtures/analysis-explanation-start.json', import.meta.url), 'utf8',
    )) as PositionExplanationRead;
    await page.route('**/v1/analysis/position/explanation', route => route.fulfill({ json: explanation }));
    const gameId = '00000000-0000-0000-0000-000000000001';
    await page.route(`**/v1/games/${gameId}/review`, route => route.fulfill({ json: makeGameReview({ game_id: gameId }) }));
    await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
    await page.setViewportSize(viewport);
    await page.goto('/games/' + gameId + '/analysis?ply=0');
    const engine = page.getByTestId('multipv-lines');
    await engine.getByRole('switch', { name: 'Engine' }).click();
    await engine.getByRole('button', { name: 'Explain lines' }).click();
    const rows = page.getByRole('list', { name: 'Reasons' }).locator('.analysis-line-claim');
    await expect(rows).toHaveCount(explanation.claims.length);
    const placed = await rows.evaluateAll(items => items.map(item => {
      const [label, text] = [...item.children] as HTMLElement[];
      return {
        beside: label.getBoundingClientRect().right <= text.getBoundingClientRect().left,
        whole: label.scrollWidth <= label.clientWidth,
      };
    }));
    expect(placed).toEqual(explanation.claims.map(() => ({ beside: true, whole: true })));
  });
}

for (const [device, viewport] of [
  ['desktop', { width: 1440, height: 900 }], ['phone', { width: 390, height: 844 }],
] as const) {
  test(`Board sentence evidence replays in place on ${device}`, async ({ page }) => {
    const explanation = JSON.parse(await readFile(
      new URL('./fixtures/analysis-explanation-start.json', import.meta.url), 'utf8',
    )) as PositionExplanationRead;
    await page.route('**/v1/analysis/position/explanation', route => route.fulfill({ json: explanation }));
    await page.setViewportSize(viewport);
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.goto('/analysis');
    await page.getByRole('button', { name: 'Explain lines' }).click();
    const first = page.getByRole('list', { name: 'Reasons' }).getByRole('listitem').first();
    const evidence = first.getByRole('button', { name: 'Show on the board' });
    await evidence.press('Enter');
    const hide = first.getByRole('button', { name: 'Hide on the board' });
    await expect(hide).toBeFocused();
    const clip = first.getByRole('group', { name: 'Example: Example for line 1' });
    await expect(clip.getByRole('status')).toHaveText('Start of the example. Move 0 of 1.');
    await expect(clip.getByRole('button', { name: 'Play example' })).toHaveCount(0);
    if (device === 'phone') await expect(clip.locator('.line-playback__bar')).toHaveCSS('position', 'fixed');
    await clip.getByRole('button', { name: 'Next move' }).click();
    await expect(clip.getByRole('status')).toHaveText('Move 1 of 1: e4.');
    const selected = page.getByRole('list', { name: 'Current moves' }).locator('[aria-current="step"]');
    await expect(selected).toHaveText('Initial position');
    await clip.getByRole('button', { name: 'Return to position' }).click();
    await expect(evidence).toBeFocused();
    await expect(page.getByRole('status').filter({ hasText: 'Line preview.' })).toHaveCount(0);
  });

  test(`Review sentence evidence returns to the selected ply on ${device}`, async ({ page }) => {
    const gameId = '00000000-0000-0000-0000-000000000001';
    const review = makeGameReview({ game_id: gameId });
    await page.route(`**/v1/games/${gameId}/review`, route => route.fulfill({ json: review }));
    await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
    await page.route(`**/v1/games/${gameId}/review/3/explanation`, route =>
      route.fulfill({ json: reviewComparison(review.moves[2].source_fen) }));
    await page.setViewportSize(viewport);
    await page.goto(`/games/${gameId}/analysis?ply=3`);
    await boardTool(page, 'Review', 'Explain my move');
    const preferred = page.getByRole('group', { name: 'Better move' });
    await preferred.getByRole('button', { name: 'Show on the board' }).click();
    await expect(reviewBoardStatus(page)).toContainText('Before your move.');
    const clip = preferred.getByRole('group', { name: 'Example: Evidence: Better move' });
    await expect(clip.getByRole('status')).toHaveText('Start of the example. Move 0 of 1.');
    if (device === 'phone') await expect(clip.locator('.line-playback__bar')).toHaveCSS('position', 'fixed');
    await clip.getByRole('button', { name: 'Next move' }).click();
    await expect(reviewBoardStatus(page)).toContainText('Preview after 2. Nf3.');
    await expect(clip.getByRole('button', { name: 'Next move' })).toBeDisabled();
    await clip.getByRole('button', { name: 'Return to game' }).click();
    await expect(reviewBoardStatus(page)).toContainText('2. Bc4');
    await expect(preferred.getByRole('button', { name: 'Show on the board' })).toBeFocused();
  });
}

test('on a phone, retry and move examples share the board without covering controls', async ({ page }) => {
    // Retry goes back on the review board. Closing it restores the chosen move before an example opens.
    const gameId = '00000000-0000-0000-0000-000000000001';
    const review = makeGameReview({ game_id: gameId });
    await page.route(`**/v1/games/${gameId}/review`, route => route.fulfill({ json: review }));
    await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
    await page.route(`**/v1/games/${gameId}/review/3/explanation`, route =>
      route.fulfill({ json: reviewComparison(review.moves[2].source_fen) }));
    await page.setViewportSize({ width: 390, height: 844 });
    await page.goto(`/games/${gameId}/analysis`);
    await page.getByRole('button', { name: 'Retry', exact: true }).click();
    await expect(page.getByTestId('critical-moment-review')).toBeVisible();
    await expect(page.locator('main cg-board')).toHaveCount(1);
    await page.getByRole('button', { name: 'Close retry' }).click();
    await expect(reviewBoardStatus(page)).toContainText('2. Bc4');
    await boardTool(page, 'Review', 'Explain my move');
    const example = page.getByRole('group', { name: 'Example: You played' });
    await example.getByRole('button', { name: 'Next move' }).scrollIntoViewIfNeeded();
    await example.getByRole('button', { name: 'Next move' }).click();
    await expect(example.getByRole('status')).toContainText('Move 1 of 2: Bc4.');
    const board = page.getByTestId('review-board');
    const header = await page.locator('.app-header').boundingBox();
    const shown = await board.boundingBox();
    expect(shown!.y).toBeGreaterThanOrEqual(header!.y + header!.height - 1);
    expect(shown!.y).toBeLessThan(844 / 2);

    // At the page end, the last control sits above the fixed example bar.
    await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight));
    const covered = await page.evaluate(() => {
      // Skip controls in a box clipped to 1 px, which only a screen reader reaches, and fixed bars, which are not page content.
      const offPage = (item: HTMLElement) => {
        for (let node: HTMLElement | null = item; node; node = node.parentElement) {
          const style = getComputedStyle(node);
          if (style.position === 'fixed' || (node.getBoundingClientRect().height <= 1 && style.overflow !== 'visible')) return true;
        }
        return false;
      };
      const controls = [...document.querySelectorAll<HTMLElement>('main button, main a[href], main summary')]
        .filter(item => item.getClientRects().length && !offPage(item));
      const last = controls.reduce((low, item) => item.getBoundingClientRect().bottom > low.getBoundingClientRect().bottom ? item : low);
      const box = last.getBoundingClientRect();
      const hit = document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2);
      return { name: last.textContent?.trim(), covered: !hit || !(last === hit || last.contains(hit)) };
    });
    expect(covered).toEqual({ name: expect.any(String), covered: false });
});

test('a mistake’s dot and the current move keep their colours under the pointer', async ({ page }) => {
  const gameId = '00000000-0000-0000-0000-000000000001';
  const review = makeGameReview({ game_id: gameId });
  review.moves[4].band = 'mistake';
  await page.route(`**/v1/games/${gameId}/review`, route => route.fulfill({ json: review }));
  await page.route(`**/v1/games/${gameId}/analysis-status`, route => route.fulfill({ json: { status: 'completed' } }));
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto(`/games/${gameId}/analysis?ply=3`);
  const colour = (id: string) => page.getByTestId(id).evaluate(element => getComputedStyle(element).backgroundColor);
  await page.mouse.move(0, 0);
  for (const id of ['review-graph-ply-5', 'review-move-3']) {
    await expect(page.getByTestId(id)).toBeVisible();
    const before = await colour(id);
    await page.getByTestId(id).hover();
    await page.waitForTimeout(300); // Longer than any transition.
    expect(await colour(id)).toBe(before);
  }
});
