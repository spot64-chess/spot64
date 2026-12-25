import { expect, test, type Page, type TestInfo } from '@playwright/test';
import { attachScreenshot } from './screenshot';
import { prepareToday } from './today';
import { strengthFixture } from '../../src/components/strength.test-fixtures';
import { checkUserDrawing } from './board';

const fen = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';
const long = 'LongUnbrokenPlayerAndEvidenceName'.repeat(5);
const lesson = {
  schema_version: '0.2.0', lesson_id: 'accessible-lesson', source: { kind: 'player_game', fen },
  diagnosis: { primary: 'tactics.fork', secondary: [], confidence: 1, evidence_refs: [] },
  objective: { type: 'tactic', instruction: `Find a developing move. ${long}` },
  interaction: { input: 'move', maximum_attempts: 2, accepted_moves: [{ san: 'e4', lan: 'e2e4' }] },
  hints: [{ level: 1, kind: 'nudge', text: `Inspect the centre. ${long}`, visualizations: [] }],
  explanation: { text: `Development helps your pieces. ${long}` },
  verification: { status: 'verified', engine: 'stockfish', engine_binary_digest: 'digest', nodes: 1, multipv: 1, verified_at: '2026-11-13T00:00:00Z' },
  mastery: { skill_key: 'tactics.fork', delta: 0.1 },
};
const evidence = { player_id: 'player-1', evidence_items: [{ evidence_id: long, kind: 'tactical-motif', position_id: long,
  claim: long, payload: {}, producer: { name: 'spot64', version: '1' } }] };
const patterns = { player_id: 'player-1', minimum_occurrences: 3, eligible_game_count: 3, recent_game_count: 3, provisional: [], recent_mistakes: [{ concept: 'tactics.fork', name: long, games: 3 }], status: 'no_recurring_diagnosis', recurring_diagnoses: [], study_units: {},
  skill_moves: { 'tactics.fork': [{ game_id: 'game-1', ply: 9, move_number: 5, colour: 'white', san: 'Nc7', opponent: long, loss: 0.3 }] } };

async function capture(page: Page, info: TestInfo, state: string) {
  const widths = await page.evaluate(() => {
    const main = document.querySelector('main')!;
    return { document: [document.documentElement.scrollWidth, document.documentElement.clientWidth], main: [main.scrollWidth, main.clientWidth] };
  });
  expect(widths.document[0], `${state} document`).toBeLessThanOrEqual(widths.document[1]);
  expect(widths.main[0], `${state} main`).toBeLessThanOrEqual(widths.main[1]);
  await info.attach(`${state}-widths`, { body: JSON.stringify(widths), contentType: 'application/json' });
  await info.attach(`${state}-tree`, { body: await page.locator('main').ariaSnapshot(), contentType: 'text/plain' });
  await attachScreenshot(page, info, `${state}-screen`, { fullPage: true });
}

for (const viewport of [{ width: 320, height: 640 }, { width: 640, height: 320 }]) {
  test.describe(`populated routes ${viewport.width}x${viewport.height}`, () => {
    test.use({ viewport, hasTouch: true, reducedMotion: 'reduce' });
    test('populated reports, library studies, lessons, live play and import reflow', async ({ page }, info) => {
      await prepareToday(page);
      await page.route('**/v1/players', async route => {
        const { id } = route.request().postDataJSON() as { id: string };
        await route.fulfill({ json: { id, preferences: {}, access_token: 'test-token' } });
      });
      await page.route('**/v1/players/*/progress', route => route.fulfill({ json: { player_id: 'player-1', skills: [{ concept: 'tactics.fork', name: long, mastery: 0.7, uncertainty: 0.1 }] } }));
      await page.route('**/v1/players/*/patterns', route => route.fulfill({ json: patterns }));
      await page.route('**/v1/players/*/profile', route => route.fulfill({ json: { player_id: 'player-1', rating: 1200, display_name: long } }));
      await page.route('**/v1/players/*/games*', route => route.fulfill({ json: { items: [{ id: '00000000-0000-0000-0000-000000000001', white: long, black: long, result: '1-0', date: '2026.11.13', created_at: '2026-11-13T00:00:00Z', diagnosis_count: 2 }], next_cursor: null } }));
      const student = { student_id: long, profile: { player_id: long, display_name: long, rating: 1200 }, linked_at: '2026-11-13T00:00:00Z',
        skills: [{ concept: 'tactics.fork', name: long, mastery: 0.3, uncertainty: 0.1 }], strength: strengthFixture, patterns };
      await page.route('**/v1/coaches/*/dashboard', route => route.fulfill({ json: { coach_id: 'player-1', students: [student] } }));
      await page.route('**/v1/coaches/*/students/*', route => route.fulfill({ json: { ...student, evidence, recurrence: { player_id: long,
        minimum_games_per_period: 3, minimum_owner_moves_per_game: 20, coverage: {}, caveat: long, patterns: [] } } }));
      await page.route('**/v1/learning/session?*', route => route.fulfill({ json: { session_id: 'study-1', lessons: [lesson], move_choices: {}, contexts: {}, attempts_used: { [lesson.lesson_id]: 0 },
        explanation_outcomes: {}, explanation_sentences: {} } }));
      await page.route('**/v1/learning/lesson-attempts', route => route.fulfill({ json: { id: 'attempt-1', success: true, grading_status: 'verified', profile_update_result: 'applied', attempts_used: 1, judged_by: 'engine', reply_uci: null } }));
      await page.route('**/v1/content/famous-games', route => route.fulfill({ json: [{ id: 'opera', skill_mapping: {}, payload: { title: 'Opera Game', historical_context: long, strategic_context: long, moves: ['e4'], decisions: [{ id: 'opening', ply: 0, fen, prompt: long, played_move: 'e4', accepted_moves: ['e4'], verified_alternatives: [], hints: [long], comparison: long }] } }] }));
      await page.route('**/v1/content/opening-families', route => route.fulfill({ json: [{
        id: 'italian', name: 'Italian Game', learner_colour: 'white',
        instructional_purpose: long, moves: ['e4', 'e5', 'Nf3', 'Nc6', 'Bc4'],
        missions: [{ id: 'italian_dev_minor', description: long }],
      }] }));
      await page.route('**/v1/content/opening-families/italian/missions/italian_dev_minor/check?*', route => route.fulfill({ json: { met: false, moves_after_line: 0 } }));
      await page.route('**/v1/play-sessions', route => route.fulfill({ json: { id: 'accessible-play', player_id: 'player-1', opponent_config: {}, status: 'active', coach_mode: false, assistance_modes: [] } }));
      await page.route('**/v1/insights/position', route => route.fulfill({ json: { step: 3, fen, visualizations: [], candidates: [{ number: 1, move: 'e2e4', san: 'e4', line: ['e2e4', 'e7e5'], reasons: [{ tier: 'principle', kind: 'centre', description: long, line: ['e2e4'], squares: ['e4'] }], fallback: false, visualizations: [] }] } }));
      await page.route('**/v1/games', route => route.fulfill({ json: { id: 'import-game', white: long, black: long, result: '*', pgn: '1. e4 *', variant: 'chess' } }));
      await page.route('**/v1/games/import-game/analysis-jobs', route => route.fulfill({ json: { id: 'analysis-1', game_id: 'import-game', status: 'completed' } }));
      await page.route('**/v1/analysis-jobs/analysis-1', route => route.fulfill({ json: { id: 'analysis-1', game_id: 'import-game', status: 'completed' } }));
      await page.route('**/v1/games/import-game/learning-opportunities?*', route => route.fulfill({ json: {
        session_id: 'study-1', lessons: [lesson], next_cursor: null, skill_names: { [lesson.diagnosis.primary]: 'Fork' }, provisional_lesson_ids: [],
        explanation_outcomes: {}, explanation_sentences: {} } }));

      await page.goto('/profile');
      await expect(page.getByTestId('profile-screen')).toBeVisible();
      await expect(page.getByRole('heading', { name: 'Your progress' })).toBeVisible();
      await page.getByText('More progress', { exact: true }).click();
      await expect(page.getByRole('heading', { name: 'Your skills' })).toBeVisible();
      await capture(page, info, 'profile-populated');
      await page.goto('/coach');
      await expect(page.getByTestId('coach-dashboard')).toBeVisible();
      await capture(page, info, 'coach-students');
      await page.getByRole('button', { name: long }).click();
      await expect(page.getByRole('heading', { name: 'Puzzle rating' })).toBeVisible();
      await expect(page.getByRole('region', { name: 'Before and after practice' })).toBeVisible();
      await capture(page, info, 'coach-populated');
      await page.goto('/games');
      await expect(page.getByRole('button', { name: /vs/ })).toBeVisible();
      await capture(page, info, 'games-populated');
      await page.goto('/training');
      await expect(page.getByTestId('lesson-instruction')).toBeVisible();
      await page.getByTestId('request-hint-button').click();
      await expect(page.getByTestId('lesson-hint')).toBeVisible();
      await capture(page, info, 'training-hint');
      await checkUserDrawing(page, page.getByTestId('lesson-board'));
      await page.getByRole('textbox', { name: 'Move (UCI or SAN)' }).fill('e4');
      await page.getByRole('button', { name: 'Make move' }).click();
      await expect(page.getByTestId('lesson-explanation')).toBeVisible();
      await capture(page, info, 'training-completed');
      await page.goto('/famous');
      await page.getByRole('button', { name: 'Opera Game' }).click();
      await expect(page.getByRole('button', { name: 'Type a move' })).toBeVisible();
      await capture(page, info, 'famous-study');
      await checkUserDrawing(page, page.getByTestId('famous-game-board'));
      await page.goto('/explorer');
      await page.getByRole('button', { name: 'Italian Game' }).click();
      await expect(page.getByTestId('family-details')).toBeVisible();
      await expect(page.getByText(`Not yet: ${long}`, { exact: true })).toBeVisible();
      await capture(page, info, 'explorer-family');
      await checkUserDrawing(page, page.getByTestId('chessground-board'));
      await page.goto('/play');
      await page.getByTestId('start-btn').click();
      await expect(page.getByTestId('session-info')).toContainText('Status: active');
      await page.getByRole('button', { name: 'Hint', exact: true }).click();
      await expect(page.getByRole('button', { name: /^Show line for / }).first()).toBeVisible();
      await capture(page, info, 'play-candidates');
      await page.goto('/import');
      await page.getByTestId('pgn-textarea').fill('[White "player-1"]\n\n1. e4 *');
      await page.getByTestId('import-btn').click();
      await expect(page.getByTestId('lessons-list').getByRole('button', { name: 'Review', exact: true })).toBeVisible();
      await capture(page, info, 'import-opportunities');
    });
  });
}
