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
  interaction: { input: 'click', maximum_attempts: 3, accepted_moves: [{ san: 'e4' }] },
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
  await page.route('**/v1/learning/session?*', async route => {
    await route.fulfill({ json: { session_id: 'study-1', lessons: [lesson], move_choices: {}, contexts: {}, attempts_used: { [lesson.lesson_id]: 0 } } });
  });
  await page.route('**/v1/learning/lesson-attempts', async route => {
    attempt = route.request().postDataJSON() as Record<string, unknown>;
    await route.fulfill({ json: { id: 'attempt-1', success: true, grading_status: 'verified', profile_update_result: 'applied', attempts_used: 1 } });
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
  await page.route('**/v1/learning/session?*', route => route.fulfill({ json: {
    session_id: 'study-1', lessons: [lesson, { ...lesson, lesson_id: '00000000-0000-0000-0000-000000000002' }], move_choices: {},
    contexts: { [lesson.lesson_id]: { game_id: 'game-1', ply: 1, played_san: 'd4', opponent: 'Sparring Bot' } },
    attempts_used: { [lesson.lesson_id]: 0, '00000000-0000-0000-0000-000000000002': 0 },
  } }));
  await page.route('**/v1/learning/lesson-attempts', route => route.fulfill({ json: {
    ...results.shift(), grading_status: 'verified', profile_update_result: 'applied',
  } }));

  await page.goto('/training');
  const board = page.getByTestId('lesson-board');
  await movePiece(page, board, 'd2', 'd4');
  await expect(page.getByTestId('lesson-feedback')).toHaveText('d4 is not one of the good moves here. A new hint is shown.');
  await expectReachable(page.getByRole('button', { name: 'Try again', exact: true }));

  await page.getByRole('button', { name: 'Try again', exact: true }).click();
  await movePiece(page, board, 'e2', 'e4');
  await expect(page.getByTestId('lesson-feedback')).toHaveText('Correct.');
  await expectReachable(page.getByRole('button', { name: 'Next lesson', exact: true }));
  await expect(page.getByText('You played e4. The best reply is e5.')).toBeAttached();
});
