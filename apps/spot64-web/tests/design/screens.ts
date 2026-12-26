/* Photographs every screen of Spot64. Run it from apps/spot64-web:
     SCREENS_SET=before pnpm exec playwright test -c tests/design/playwright.config.ts
   The app is the real build on a real server, with a new, empty
   database in the system temporary folder. Only states that a real server cannot reach on demand
   (errors, a missing puzzle library, the desktop shell) use a mocked answer. */
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test as base, type Page } from '@playwright/test';
import { Chess } from 'chess.js';
import { attemptMovePiece, movePiece } from '../e2e/board';
import { boardTool } from '../e2e/game-analysis';
import { addDesignCourse, addExamplePack } from './course';
import { blindTestScreens, visitBlindTest } from './blindTest';
import { designFoundations, FOUNDATIONS_TEST_MS, foundationsScreens, visitFoundations } from './foundations';
import { photograph, settle } from './photo';
import { asDesktopApp, seed, seedEndgameReview, signIn, type Seed } from './seed';

const test = base.extend<object, { data: Seed }>({
  data: [async ({ playwright }, use, info) => {
    const request = await playwright.request.newContext({ baseURL: info.project.use.baseURL });
    await use(await seed(request));
    await request.dispose();
  }, { scope: 'worker', timeout: 600_000 }],
});

const ROOT = resolve(import.meta.dirname, '../../../..');
const button = (page: Page, name: string | RegExp) => page.getByRole('main').getByRole('button', { name, exact: typeof name === 'string' });
// Prefer visible text when a screen keeps another state out of sight.
const shows = (page: Page, text: string | RegExp) => expect(page.getByRole('main').getByText(text).filter({ visible: true }).first()).toBeVisible({ timeout: 60_000 });

/** Every seeded puzzle is a mate in one, so the legal moves hold the answer. */
function answers(fen: string): { right: string; wrong: string } {
  const moves = new Chess(fen).moves();
  const right = moves.find(move => move.endsWith('#'));
  const wrong = moves.find(move => !move.endsWith('#'));
  if (!right || !wrong) throw new Error(`Not a mate-in-one puzzle: ${fen}`);
  return { right, wrong };
}

test.describe('without data', () => {
  test('first-launch', async ({ page }, info) => {
    await page.goto('/');
    await expect(page.getByRole('button', { name: 'Start game' })).toBeEnabled();
    await photograph(page, info, 'first-launch');
  });

  for (const [name, path, text] of [
    ['today-empty', '/', 'Play your first game'],
    ['games-empty', '/games', 'No games yet'],
    ['training-empty', '/training', 'No lessons yet'],
    ['profile-empty', '/profile', 'Play a game'],
    ['coach-empty', '/coach', 'Your coach code'],
    ['not-found', '/no-such-page', 'Page not found'],
  ] as const) {
    test(name, async ({ page, data }, info) => {
      await signIn(page, data.fresh);
      await page.goto(path);
      await shows(page, text);
      await photograph(page, info, name);
    });
  }

  test('puzzles-empty', async ({ page, data }, info) => {
    await signIn(page, data.fresh);
    await page.route('**/v1/puzzles/modes', route => route.fulfill({ json: { themes: [], streak: { current: 0, best: 0, reset_reason: null } } }));
    await page.route('**/v1/puzzles/opening*', route => route.fulfill({ json: { status: 'empty', run: null, preview: null, daily: null, streak: null, message: '' } }));
    await page.goto('/puzzles');
    await expect(page.getByRole('link', { name: 'Get the desktop app' })).toBeVisible();
    await photograph(page, info, 'puzzles-empty');
  });
});

test.describe('errors', () => {
  test('today-error', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await page.route('**/v1/players/*/games', route => route.fulfill({ status: 503, json: { detail: 'The server is busy.' } }));
    await page.goto('/');
    await shows(page, 'Try again');
    await photograph(page, info, 'today-error');
  });

  test('screen-error', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await page.route('**/assets/GamesListScreen-*.js', route => route.abort());
    await page.goto('/games');
    await shows(page, 'Screen unavailable');
    await photograph(page, info, 'screen-error');
  });

  test('analysis-error', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await page.route('**/v1/analysis/position', route => route.fulfill({ status: 503, json: { detail: 'The engine did not answer.' } }));
    await page.goto('/analysis');
    // A 503 is a busy engine: useEngine asks again after 1, 1.5 and 1.5 s (BUSY_RETRY_DELAYS_MS)
    // before the alert, so the default 5 s wait ends about when the alert appears.
    await expect(page.getByRole('main').getByRole('alert').first()).toBeVisible({ timeout: 20_000 });
    await photograph(page, info, 'analysis-error');
  });

  test('import-error', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await page.route('**/v1/games', route => route.fulfill({ status: 400, json: { detail: 'Invalid PGN' } }));
    await page.goto('/import');
    await page.getByTestId('pgn-textarea').fill('this is not a game');
    await page.getByTestId('import-btn').click();
    await expect(page.getByTestId('import-error')).toBeVisible();
    await photograph(page, info, 'import-error');
  });
});

test.describe('play', () => {
  const start = async (page: Page, coach = false) => {
    await page.goto('/play');
    if (coach) {
      await page.getByText('More options', { exact: true }).click();
      await page.getByTestId('coach-mode-toggle').check();
    }
    await expect(page.getByTestId('start-btn')).toBeEnabled();
    await page.getByTestId('bot-level-select').selectOption('1');
    await expect(page.getByTestId('start-btn')).toBeEnabled();
    await page.getByTestId('player-color-select').selectOption('white');
    await page.getByTestId('start-btn').click();
    await expect(page.getByTestId('session-info')).toBeVisible();
  };
  const closeTools = async (page: Page) => {
    const sheet = page.getByRole('dialog', { name: 'Tools' });
    if (await sheet.isVisible()) await sheet.getByRole('button', { name: 'Close dialog' }).click();
    else await button(page, 'Tools').click();
  };

  test('play-setup', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await page.goto('/play');
    await expect(page.getByTestId('start-btn')).toBeEnabled();
    await photograph(page, info, 'play-setup');
  });

  test('play-game and play-hint', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await start(page);
    await movePiece(page, page.getByTestId('chessground-board'), 'e2', 'e4');
    await expect(page.getByText(/Black played .* White to move/).first()).toBeAttached({ timeout: 30_000 });
    await expect(page.getByTestId('chessground-board').locator('square.last-move')).toHaveCount(2);
    await photograph(page, info, 'play-game');
    for (let step = 1; step <= 3; step += 1) {
      await button(page, 'Hint').click();
      await expect(page.getByRole('region', { name: 'Hint details' })).toBeVisible({ timeout: 60_000 });
      if (step === 3) await expect(page.getByRole('button', { name: /^Show line for / }).first()).toBeVisible({ timeout: 60_000 });
    }
    await shows(page, 'Explore a line without playing a move.');
    await photograph(page, info, 'play-hint');
  });

  test('play-candidates and play-result', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await start(page);
    await button(page, 'Tools').click();
    for (const candidate of ['e2e4', 'd2d4', 'f2f3']) await page.getByLabel('Add a move to check').selectOption(candidate);
    await button(page, 'Check moves').click();
    await expect(page.getByRole('list', { name: 'Checked moves' })).toBeVisible({ timeout: 60_000 });
    await photograph(page, info, 'play-candidates');
    await closeTools(page);
    await button(page, 'Resign').click();
    await button(page, 'Resign game').click();
    await expect(page.getByTestId('game-result')).toBeVisible();
    await photograph(page, info, 'play-result');
  });

  test('play-blunder-guard', async ({ page, data }, info) => {
    await signIn(page, data.player);
    // The grade is fixed, because the bot's replies decide which moves are blunders.
    await page.route('**/v1/play-sessions/*/assistance', route => {
      const { fen, moves } = route.request().postDataJSON() as { fen: string; moves: string[] };
      return route.fulfill({ json: { fen, generation: 1, mode: 'guard', assistance_modes: ['guard'],
        grades: [{ move: moves[0], san: 'g4', band: 'blunder', win_probability_loss: 0.31 }] } });
    });
    await start(page);
    await button(page, 'Tools').click();
    await page.getByRole('checkbox', { name: 'Blunder guard' }).check();
    await closeTools(page);
    await attemptMovePiece(page, page.getByTestId('chessground-board'), 'g2', 'g4');
    await expect(page.getByRole('alertdialog')).toBeVisible();
    await photograph(page, info, 'play-blunder-guard');
  });

  test('play-coach-review', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await page.route('**/v1/play-sessions/*/moves', route => route.fulfill({ json: {
      opponent_move: 'e7e5', status: 'active', critical_interruption: { opportunity_id: 'o', study_session_id: 's', lesson: {
        schema_version: '0.2.0', lesson_id: 'lesson-1',
        source: { kind: 'player_game', fen: 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2' },
        diagnosis: { primary: 'board_awareness.hanging_piece', secondary: [], confidence: 1, evidence_refs: [] },
        objective: { type: 'tactic', instruction: 'Attack the undefended pawn.' },
        interaction: { input: 'move', maximum_attempts: 1, accepted_moves: [{ san: 'Nf3', lan: 'g1f3' }] },
        hints: [{ level: 1, kind: 'nudge', text: 'Look at the e5 pawn.', visualizations: [] }], explanation: { text: 'Nf3 attacks e5 and develops a knight.' },
        verification: { status: 'verified', engine: 'stockfish', engine_binary_digest: 'd', nodes: 1, multipv: 1, verified_at: '2026-07-31T00:00:00Z' },
        mastery: { skill_key: 'board_awareness.hanging_piece', delta: 0.1 },
      } },
    } }));
    await start(page, true);
    await movePiece(page, page.getByTestId('chessground-board'), 'e2', 'e4');
    await expect(page.getByTestId('critical-moment-review')).toBeVisible();
    await photograph(page, info, 'play-coach-review');
    await button(page, 'Show answer').click();
    await expect(page.getByTestId('explanation')).toBeVisible();
    await photograph(page, info, 'play-coach-answer');
  });
});

test('review exact endgame', async ({ page }, info) => {
  const { player, path } = await seedEndgameReview(page.request);
  await signIn(page, player);
  await page.goto(path);
  await shows(page, 'Exact: winning → drawn');
  await photograph(page, info, 'review-exact-endgame');
});

test.describe('review and analysis', () => {
  test.beforeEach(async ({ page, data }) => { await signIn(page, data.player); });

  test('games', async ({ page }, info) => {
    await page.goto('/games');
    await shows(page, /Morphy|Spot64|Reference/);
    await photograph(page, info, 'games');
  });

  test('review-start', async ({ page, data }, info) => {
    await page.goto(`/games/${data.games[3]}/analysis`);
    await expect(page.getByTestId('start-analysis')).toBeVisible();
    await photograph(page, info, 'review-start');
  });

  test('review and review-retry', async ({ page, data }, info) => {
    await page.goto('/games/' + data.games[0] + '/analysis');
    await expect(page.getByRole('heading', { name: 'Your mistakes', exact: true })).toBeVisible({ timeout: 60_000 });
    await photograph(page, info, 'review');
    const retry = page.getByRole('region', { name: 'Your mistakes' }).getByRole('button', { name: 'Retry', exact: true });
    await retry.click();
    await expect(page.getByRole('region', { name: /^Retry \d/ })).toBeVisible();
    await photograph(page, info, 'review-retry');
    await button(page, 'Show answer').click();
    await expect(page.getByTestId('mistake')).toBeVisible();
    await photograph(page, info, 'review-retry-answer');
  });

  test('review-only-move', async ({ page, data }, info) => {
    // The third seeded game has only-moves; select the first and open the rule behind it.
    await page.goto(`/games/${data.games[2]}/analysis`);
    await expect(page.getByTestId('review-accuracy')).toBeVisible({ timeout: 60_000 });
    await page.locator('button[data-testid^="review-move-"]').filter({ hasText: '□' }).first().click();
    await expect(page.locator('[aria-current="step"]').filter({ hasText: '□' }).first()).toHaveAccessibleName(/Only move/);
    const rule = page.getByText('How this works');
    await rule.click();
    await rule.scrollIntoViewIfNeeded();
    await photograph(page, info, 'review-only-move');
  });

  test('analysis and analysis-explained', async ({ page }, info) => {
    await page.goto('/analysis');
    const entry = page.getByRole('main').getByRole('textbox', { name: /Move/ }).first();
    const explain = button(page, /Explain/);
    for (const san of ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4']) {
      // The server refuses a burst of positions, so each evaluation arrives before the next move.
      await expect(explain).toBeEnabled({ timeout: 60_000 });
      await entry.fill(san);
      await entry.press('Enter');
      await expect(page.getByText(new RegExp(`^After \\d+\\.+ ${san}\\.`)).first()).toBeAttached();
    }
    await expect(explain).toBeEnabled({ timeout: 60_000 });
    await photograph(page, info, 'analysis');
    await explain.click();
    await expect(page.locator('.analysis-line-claim, main [role="alert"]').first()).toBeVisible({ timeout: 60_000 });
    await photograph(page, info, 'analysis-explained');
  });

  test('analysis-variant', async ({ page }, info) => {
    await page.goto('/analysis');
    await page.getByRole('button', { name: 'Analysis tools', exact: true }).click();
    await page.getByRole('menuitem', { name: 'Choose variant', exact: true }).click();
    await page.getByLabel('Variant', { exact: true }).selectOption({ label: 'Crazyhouse' });
    await button(page, /Open Crazyhouse/).click();
    await shows(page, 'Pieces in hand');
    await photograph(page, info, 'analysis-variant');
  });

  test('import', async ({ page }, info) => {
    await page.goto('/import');
    await shows(page, 'PGN game text');
    await photograph(page, info, 'import');
  });

  test('import-lessons and import-lesson', async ({ page }, info) => {
    await page.goto('/import');
    // The seeded player already has this game, and an exact copy is refused as a duplicate.
    const pgn = readFileSync(resolve(ROOT, 'tests/fixtures/reference_amateur_game.pgn'), 'utf8')
      .replace('"Reference amateur game"', `"Reference amateur game, imported in ${info.project.name}"`);
    await page.getByTestId('pgn-textarea').fill(pgn);
    await page.getByLabel('Your side').selectOption('white');
    await page.getByTestId('import-btn').click();
    await expect(page.getByTestId('lessons-list')).toBeVisible({ timeout: 100_000 });
    await photograph(page, info, 'import-lessons');
    await page.getByTestId('lessons-list').getByRole('button', { name: 'Review' }).first().click();
    await expect(page.getByRole('region', { name: 'Imported game lesson' })).toBeVisible();
    await photograph(page, info, 'import-lesson');
    await button(page, 'Show answer').click();
    await expect(page.getByTestId('explanation')).toBeVisible();
    await photograph(page, info, 'import-lesson-answer');
  });
});

test.describe('training and puzzles', () => {
  test.beforeEach(async ({ page, data }) => { await signIn(page, data.player); });

  test('training and training-hint', async ({ page }, info) => {
    await page.goto('/training');
    await expect(page.getByTestId('lesson-instruction')).toBeVisible();
    await photograph(page, info, 'training');
    await page.getByTestId('request-hint-button').click();
    await expect(page.getByTestId('lesson-hint')).toBeVisible();
    await photograph(page, info, 'training-hint');
  });

  test('training-safe-or-blunder', async ({ page }, info) => {
    await page.goto('/training');
    await expect(page.getByTestId('lesson-instruction')).toBeVisible();
    await page.getByRole('radio', { name: 'Safe or blunder' }).check();
    await shows(page, /Safe or blunder|No safe-or-blunder/);
    await settle(page);
    await photograph(page, info, 'training-safe-or-blunder');
  });

  test('puzzles, puzzle-wrong, puzzle-hint and puzzle-solved', async ({ page }, info) => {
    test.slow();
    const opened = page.waitForResponse(response => new URL(response.url()).pathname === '/v1/puzzles/opening' && response.ok());
    await page.goto('/puzzles');
    const { run, preview } = await (await opened).json() as { run: { fen: string } | null; preview: { fen: string } };
    const { right, wrong } = answers((run ?? preview).fen);
    await expect(page.getByTestId('puzzle-board')).toBeVisible();
    await photograph(page, info, 'puzzles');
    await button(page, 'Type a move').click();
    const entry = page.getByRole('main').getByRole('textbox', { name: /Move/ }).first();
    await entry.fill(wrong);
    await entry.press('Enter');
    await shows(page, 'is not the solution');
    await photograph(page, info, 'puzzle-wrong');
    await button(page, 'Try again').click();
    await button(page, 'Hint').click();
    await shows(page, 'Hint 1');
    await photograph(page, info, 'puzzle-hint');
    await entry.fill(right);
    await entry.press('Enter');
    await shows(page, 'Puzzle solved');
    await photograph(page, info, 'puzzle-solved');
  });

  test('puzzles-mistakes', async ({ page }, info) => {
    await page.goto('/puzzles');
    await page.getByRole('radio', { name: 'Your mistakes' }).check();
    await expect(page.getByRole('region', { name: 'Your mistakes' }).or(page.getByRole('heading', { name: 'Your mistakes' })).first()).toBeVisible();
    await photograph(page, info, 'puzzles-mistakes');
    await page.getByRole('button', { name: /^Retry move / }).first().click();
    await button(page, 'Show answer').click();
    await expect(page.getByTestId('explanation')).toBeVisible();
    await photograph(page, info, 'puzzles-mistake-answer');
  });
});

for (const screen of blindTestScreens) {
  test(screen.name, async ({ page }, info) => {
    await visitBlindTest(page, screen);
    await photograph(page, info, screen.name);
  });
}

test('foundations pictures', async ({ page, data }, info) => {
  test.setTimeout(FOUNDATIONS_TEST_MS);
  const fixture = await designFoundations(page.request, data.player);
  await signIn(page, fixture.player);
  for (const screen of foundationsScreens) {
    await visitFoundations(page, screen, fixture);
    await photograph(page, info, screen.name);
  }
  await page.goto('/library');
  await expect(page.getByRole('link', { name: 'Foundations', exact: true })).toBeVisible();
  await photograph(page, info, 'library-foundations');
  const train = await page.context().newPage();
  try {
    await signIn(train, data.player);
    await train.goto('/training');
    await expect(train.getByTestId('lesson-board')).toBeVisible();
    await expect(train.getByRole('radio', { name: 'Foundations', exact: true })).toBeVisible();
    await photograph(train, info, 'train-foundations');
  } finally { await train.close(); }
});

test.describe('study, progress and settings', () => {
  test.beforeEach(async ({ page, data }) => { await signIn(page, data.player); });

  test('library', async ({ page }, info) => {
    await page.goto('/library');
    await shows(page, 'Community lesson packs');
    await photograph(page, info, 'library');
  });

  test('library-pack and library-lesson', async ({ page }, info) => {
    await page.goto('/library');
    // Each project installs its own copy.
    await addExamplePack(page, info.project.name);
    await photograph(page, info, 'library-pack');
    await button(page, /^Open Finish with the queen/).first().click();
    await expect(button(page, 'Back to lesson packs')).toBeVisible();
    await photograph(page, info, 'library-lesson');
  });

  test('library-course, library-course-page and library-course-lesson', async ({ page }, info) => {
    await page.goto('/library');
    await addDesignCourse(page, `design-course-${info.project.name}`);
    const open = button(page, /^Open Drive the king to the corner/).first();
    await photograph(page, info, 'library-course');
    await button(page, /^Read What checkmate is/).first().click();
    await expect(page.getByRole('heading', { name: 'What checkmate is' })).toBeVisible();
    await photograph(page, info, 'library-course-page');
    await button(page, 'Back to lesson packs').click();
    await open.click();
    await expect(button(page, 'Back to lesson packs')).toBeVisible();
    await movePiece(page, page.locator('.cg-wrap'), 'c6', 'c7');
    await expect(page.getByText('Correct. Keep going.')).toBeVisible();
    await movePiece(page, page.locator('.cg-wrap'), 'h1', 'a1');
    await expect(page.getByRole('region', { name: 'Also accepted' })).toBeVisible();
    await photograph(page, info, 'library-course-lesson');
  });

  for (const [name, path, text] of [
    ['today', '/', 'See more'],
    ['profile', '/profile', 'Accuracy in your games'],
    ['explorer', '/explorer', 'Opening Explorer'],
    ['famous', '/famous', 'Famous games'],
    ['settings', '/settings', 'Read licences and board standards'],
  ] as const) {
    test(name, async ({ page }, info) => {
      await page.goto(path);
      await shows(page, text);
      if (name === 'explorer') await expect(page.getByRole('list', { name: 'Opening families' })).toBeVisible();
      await photograph(page, info, name);
    });
  }

  test('settings-record-files', async ({ page }, info) => {
    await page.goto('/settings');
    const save = async (name: string) => {
      const [file] = await Promise.all([page.waitForEvent('download'), button(page, name).click()]);
      return await file.path();
    };
    await button(page, 'Save a copy…').click();
    const archive = await save('Save player archive');
    const record = await save('Save training record');
    await page.keyboard.press('Escape');
    await button(page, 'Restore a copy…').click();
    // The player is still here, so the archive is refused and the record has nothing to add.
    await page.getByLabel('Restore a player archive…', { exact: true }).and(page.locator('input')).setInputFiles(archive);
    await shows(page, 'This player is already in Spot64');
    await page.getByLabel('Restore a training record…', { exact: true }).and(page.locator('input')).setInputFiles(record);
    await shows(page, 'Nothing to add');
    await photograph(page, info, 'settings-record-files', page.getByRole('dialog', { name: 'Restore a copy of your record' }));
  });

  test('explorer-family', async ({ page }, info) => {
    await page.goto('/explorer');
    await page.getByRole('list', { name: 'Opening families' }).getByRole('button').first().click();
    await shows(page, 'Missions');
    await photograph(page, info, 'explorer-family');
  });

  test('famous-study', async ({ page }, info) => {
    await page.goto('/famous');
    await page.locator('[aria-label="Famous games"]').getByRole('button').first().click();
    await shows(page, 'Back to famous games');
    await photograph(page, info, 'famous-study');
  });
});

test('coach', async ({ page, data }, info) => {
  await signIn(page, data.coach);
  await page.goto('/coach');
  await shows(page, 'Most frequent mistake');
  await photograph(page, info, 'coach');
  await page.getByRole('region', { name: 'Your students' }).getByRole('button').first().click();
  await shows(page, 'Back to all students');
  await shows(page, 'Before and after practice');
  await photograph(page, info, 'coach-student');
});

test.describe('desktop app', () => {
  // The desktop window cannot become as narrow as a phone.
  test.beforeEach(({ viewport }) => { test.skip(viewport!.width < 768); });

  test('desktop-today', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await asDesktopApp(page);
    await page.goto('/');
    await shows(page, 'See more');
    await photograph(page, info, 'desktop-today');
  });

  test('settings-licences', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await asDesktopApp(page);
    await page.goto('/settings');
    await page.getByRole('link', { name: 'Read licences and board standards' }).click();
    await expect(page.getByRole('heading', { name: 'Tournament standards' })).toBeVisible();
    await photograph(page, info, 'settings-licences');
  });

  test('desktop-settings', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await asDesktopApp(page);
    await page.goto('/settings');
    await shows(page, 'Download five-piece tables');
    await expect(page.getByRole('group', { name: 'Updates', exact: true }).getByRole('button', { name: 'Update', exact: true })).toBeEnabled();
    await photograph(page, info, 'desktop-settings');
  });

  test('desktop-endgame-offer', async ({ page, data }, info) => {
    await signIn(page, data.player);
    await asDesktopApp(page);
    await page.goto('/analysis');
    await boardTool(page, 'Analysis', 'Load position');
    await page.getByLabel('FEN', { exact: true }).fill('8/8/3k4/8/3P4/4Q3/3K1r2/8 w - - 0 1');
    await page.getByRole('button', { name: 'Load FEN' }).press('Enter');
    await expect(page.getByText('New position. White to move.', { exact: true })).toBeAttached();
    const engine = page.getByRole('region', { name: 'Engine evaluation' });
    await expect(engine.getByRole('group', { name: 'Engine line 3' })).toBeVisible();
    await expect(engine.getByRole('button', { name: 'Not now' })).toBeInViewport({ ratio: 1 });
    await photograph(page, info, 'desktop-endgame-offer');
  });

  test('desktop-failure', async ({ page }, info) => {
    await asDesktopApp(page, { failure: { kind: 'stopped', message: 'The server stopped before it was ready.', logPath: 'spot64-server.log' } });
    await page.goto('/');
    await shows(page, "Spot64 couldn't start");
    await photograph(page, info, 'desktop-failure');
  });
});
