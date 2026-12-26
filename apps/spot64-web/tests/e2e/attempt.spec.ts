import { expect, test } from '@playwright/test';
import { movePiece } from './board';
import { prepareToday } from './today';

test.beforeEach(async ({ page }) => { await prepareToday(page); });

const lesson = {
  schema_version: '0.2.0',
  lesson_id: '00000000-0000-0000-0000-000000000001',
  source: { kind: 'player_game', fen: 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1' },
  diagnosis: { primary: 'tactics.fork', secondary: [], confidence: 1, evidence_refs: [] },
  objective: { type: 'find_best_move', instruction: 'Play e4.' },
  interaction: { input: 'click', maximum_attempts: 3, accepted_moves: [{ san: 'e4', lan: 'e2e4', reason: null }], solution: ['e2e4'] },
  hints: [{ level: 1, kind: 'prompt', text: 'Control the centre.' }],
  explanation: { text: 'e4 controls the centre.' },
  verification: { status: 'verified', engine: 'stockfish' },
};

test('records an accepted daily-training move from real board pointer input', async ({ page }) => {
  let attempt: Record<string, unknown> | undefined;
  await page.addInitScript(() => {
    localStorage.setItem('spot64_player_id', 'player-1');
    localStorage.setItem('spot64_player_token:player-1', 'test-token');
  });
  await page.route('**/v1/players', async route => {
    await route.fulfill({ json: { id: 'player-1', preferences: {}, access_token: 'test-token' } });
  });
  await page.route('**/v1/blind-test', route => route.fulfill({ json: { offer: null, rest: null, test: null } }));
  await page.route('**/v1/learning/session?*', async route => {
    await route.fulfill({ json: { session_id: 'study-1', lessons: [lesson], move_choices: {}, contexts: {}, attempts_used: { [lesson.lesson_id]: 0 },
      explanation_outcomes: {}, explanation_sentences: {} } });
  });
  await page.route('**/v1/learning/lesson-attempts', async route => {
    attempt = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({ json: { id: 'attempt-1', success: true, grading_status: 'verified', profile_update_result: 'applied', attempts_used: 1, judged_by: 'engine', reply_uci: null } });
  });

  await page.goto('/');
  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Train', exact: true }).click();
  const board = page.getByTestId('lesson-board');
  await movePiece(page, board, 'e2', 'e4');

  await expect(page.getByTestId('lesson-feedback')).toHaveText('Correct.');
  expect(attempt).toMatchObject({
    session_id: 'study-1',
    lesson_id: lesson.lesson_id,
    source_kind: 'persisted_opportunity',
    submitted_move: 'e2e4',
    hints_used: 0,
  });
});

/** The button is fully on screen and nothing (such as the phone's bottom navigation) covers its centre. */
async function expectReachable(button: import('@playwright/test').Locator): Promise<void> {
  await expect(button).toBeInViewport({ ratio: 1 });
  expect(await button.evaluate(element => {
    const box = element.getBoundingClientRect();
    return element.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2));
  })).toBe(true);
}

test('phone: after a move the feedback and the next step are on screen together', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const results = [
    { id: 'wrong', success: false, attempts_used: 1 },
    { id: 'right', success: true, attempts_used: 2, reply_uci: 'e7e5' },
  ];
  await page.addInitScript(() => {
    localStorage.setItem('spot64_player_id', 'player-1');
    localStorage.setItem('spot64_player_token:player-1', 'test-token');
  });
  await page.route('**/v1/players', route => route.fulfill({ json: { id: 'player-1', preferences: {}, access_token: 'test-token' } }));
  await page.route('**/v1/blind-test', route => route.fulfill({ json: { offer: null, rest: null, test: null } }));
  await page.route('**/v1/learning/session?*', route => route.fulfill({ json: {
    session_id: 'study-1', lessons: [lesson, { ...lesson, lesson_id: '00000000-0000-0000-0000-000000000002' }], move_choices: {},
    contexts: { [lesson.lesson_id]: { game_id: 'game-1', ply: 1, played_san: 'd4', opponent: 'Sparring Bot' } },
    attempts_used: { [lesson.lesson_id]: 0, '00000000-0000-0000-0000-000000000002': 0 }, explanation_outcomes: {}, explanation_sentences: {},
  } }));
  await page.route('**/v1/learning/lesson-attempts', route => route.fulfill({ json: {
    reply_uci: null, ...results.shift(), grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine',
  } }));

  await page.goto('/training');
  const board = page.getByTestId('lesson-board');
  await movePiece(page, board, 'd2', 'd4');
  await expect(page.getByTestId('lesson-feedback')).toHaveText('d4 is not one of the good moves here. A new hint is shown.');
  await expectReachable(page.getByRole('button', { name: 'Try again', exact: true }));

  await page.getByRole('button', { name: 'Try again', exact: true }).click();
  await movePiece(page, board, 'e2', 'e4');
  await expect(page.getByTestId('lesson-feedback')).toHaveText('Correct.');
  await expectReachable(page.getByRole('button', { name: 'Next', exact: true }));
  await page.getByRole('button', { name: 'Show your try' }).click();
  await expect(page.getByText('You played e4. The best reply is e5.')).toBeAttached();
});

for (const phone of [false, true]) {
  test.describe(phone ? 'phone lesson' : 'desktop lesson', () => {
    test.use({
      viewport: phone ? { width: 390, height: 844 } : { width: 1440, height: 900 },
      hasTouch: phone,
    });

    test('plays the checked line on the lesson board and leaves historical words alone', async ({ page }) => {
      const text = 'd4 claims the centre.';
      const historical = { ...lesson, lesson_id: '00000000-0000-0000-0000-000000000002' };
      let attempts = 0;
      await page.emulateMedia({ reducedMotion: 'reduce' });
      await page.route('**/v1/blind-test', route => route.fulfill({ json: { offer: null, rest: null, test: null } }));
      await page.route('**/v1/learning/session?*', route => route.fulfill({ json: {
        session_id: 'study-1', lessons: [{ ...lesson, explanation: { text } }, historical],
        move_choices: {}, contexts: {}, attempts_used: { [lesson.lesson_id]: 0, [historical.lesson_id]: 0 },
        explanation_outcomes: { [lesson.lesson_id]: { kind: 'accepted', model: 'fixture', reason: null } },
        explanation_sentences: {
          [lesson.lesson_id]: [{ text, kind: 'line', detail: 'd4', origin_fen: lesson.source.fen, moves: ['d2d4'], squares: [], premises: [] }],
          [historical.lesson_id]: [{ text: historical.explanation.text, kind: 'unavailable', detail: null, origin_fen: null, moves: [], squares: [], premises: [] }],
        },
      } }));
      await page.route('**/v1/learning/lesson-attempts', route => {
        attempts++;
        return route.fulfill({ json: { id: 'correct', success: true, attempts_used: 1, grading_status: 'verified', profile_update_result: 'applied', judged_by: 'engine', reply_uci: 'e7e5' } });
      });
      await page.goto('/training');
      const board = page.getByTestId('lesson-board');
      await expect(board).toBeVisible();
      const before = (await board.boundingBox())!;
      await expect(page.getByTestId('lesson-explanation')).toHaveCount(0);
      await page.getByRole('button', { name: 'Type a move' }).click();
      await page.getByRole('textbox', { name: 'Move to play' }).fill('e4');
      await page.getByRole('button', { name: 'Make move' }).click();

      const mistake = page.getByRole('region', { name: 'Training controls' }).getByTestId('mistake');
      const modelCredit = mistake.getByText('Written by your local model');
      await expect(modelCredit).toBeVisible();
      const after = (await board.boundingBox())!;
      const answer = (await mistake.boundingBox())!;
      expect(after.width).toBe(before.width);
      if (!phone) {
        expect(after).toEqual(before);
        expect(answer.x).toBeGreaterThan(after.x + after.width);
        expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(900);
      } else {
        expect(answer.y).toBeGreaterThanOrEqual(after.y + after.height);
      }
      const seeWhy = mistake.getByRole('button', { name: 'See why' });
      if (phone) await seeWhy.tap(); else await seeWhy.press('Enter');
      const evidence = page.getByRole('dialog', { name: 'Why this move?' });
      await expect(evidence.getByText(text)).toBeVisible();
      await evidence.getByRole('button', { name: 'Show on the board' }).click();
      await expect(evidence).toHaveCount(0);
      const play = mistake.getByRole('button', { name: 'Play the line' });
      if (phone) await play.tap(); else await play.press('Enter');
      await expect(mistake.getByRole('status')).toContainText(text);
      const pieces = page.locator('[aria-label="Pieces by square"]');
      await expect(pieces).toContainText('d4: White pawn');
      await expect(page.locator('main cg-board')).toHaveCount(1);
      await mistake.getByRole('button', { name: 'Return to position' }).click();
      await expect(play).toBeFocused();
      await expect(pieces).toContainText('d2: White pawn');
      await page.getByRole('button', { name: 'Show your try' }).click();
      await expect(pieces).toContainText('e4: White pawn');
      await expect(pieces).toContainText('e5: Black pawn');
      await expect(page.getByTestId('lesson-feedback')).toHaveText('Correct.');
      expect(attempts).toBe(1);

      await page.getByTestId('next-lesson-button').click();
      await movePiece(page, board, 'e2', 'e4');
      await expect(mistake.getByRole('status')).toBeVisible();
      await expect(modelCredit).toHaveCount(0);
      await expect(play).toHaveCount(0);
      await seeWhy.click();
      await expect(evidence.getByText(historical.explanation.text)).toBeVisible();
      await expect(evidence.getByRole('button', { name: 'Show on the board' })).toHaveCount(0);
    });
  });
}
