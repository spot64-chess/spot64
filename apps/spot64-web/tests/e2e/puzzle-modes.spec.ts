import { expect, test } from '@playwright/test';
import type { PuzzleRunRead } from '../../src/api/types';
import { prepareToday } from './today';

const daily = { utc_day: '2026-11-13', rating: 1200, rated_count: 0, provisional: true,
  overdue_count: 0, total: 10, completed: 0, remaining: 10,
  actual_mix: { due: 0, weak: 0, exploration: 10 }, message: 'Daily reserved, not started.' };

test('keyboard chooses modes, finishes before switching, resumes binding and exposes source mistakes at 320px', async ({ page }, testInfo) => {
  await prepareToday(page);
  await page.setViewportSize({ width: 320, height: 720 });
  let run: PuzzleRunRead | null = null;
  let streak = { current: 0, best: 0, reset_reason: null as string | null };
  const starts: unknown[] = [];
  await page.route('**/v1/puzzles/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith('/modes')) return route.fulfill({ json: { themes: ['fork'], streak } });
    if (path.endsWith('/opening')) return route.fulfill({ json: {
      status: run?.state === 'active' ? 'ready' : 'idle', run: run?.state === 'active' ? run : null, preview: null, daily, streak, message: '',
    } });
    if (path.endsWith('/mistakes')) return route.fulfill({ json: { items: [{
      lesson_id: 'owned-lesson', game_id: '00000000-0000-0000-0000-000000000001', ply: 7, provisional: false, due: true, attempts_remaining: 2, diagnosis: 'threat_processing.missed_capture',
    }], excluded: { no_review_schedule: 1, retired: 2, untrusted: 3, exhausted: 4 }, offset: 0, limit: 20, has_more: false,
    skill_names: { 'threat_processing.missed_capture': 'Missed capture' } } });
    if (path.endsWith('/runs')) {
      if (request.postData() && run?.state !== 'active') {
        const body = request.postDataJSON(); starts.push(body);
        run = { run_id: `run-${starts.length}`, puzzle_id: `puzzle-${starts.length}`,
          fen: 'rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1', setup: 'e2e4',
          played_moves: [], cursor: 0, revision: 0, wrong_attempts: 0, maximum_wrong_attempts: 3,
          state: 'active', hint_step: 0, hints: [], selection_reason: body.mode,
          widening: '200', rated: false, mode: body.mode, theme: body.theme ?? null, streak, daily };
      }
      return route.fulfill({ json: { status: run ? 'ready' : 'exhausted', run, daily, streak, message: run ? 'Run resumed.' : 'Daily complete.' } });
    }
    if (!run) throw new Error('No active mode fixture');
    if (path.endsWith('/abandon')) run = { ...run, state: 'abandoned', revision: run.revision + 1 };
    else if (path.endsWith('/moves')) {
      expect(request.postDataJSON().move).toBe('e7e5');
      streak = { current: 1, best: 1, reset_reason: null };
      run = { ...run, state: 'solved', cursor: 1, revision: 1, played_moves: ['e7e5'], streak,
        fen: 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq - 0 2' };
    }
    return route.fulfill({ json: run });
  });
  await page.goto('/puzzles');
  const themeRadio = page.getByRole('radio', { name: 'Themes', exact: true });
  await expect(themeRadio).toBeEnabled();
  await themeRadio.focus(); await page.keyboard.press('Space');
  await page.keyboard.press('Tab');
  await expect(page.getByRole('combobox', { name: 'Theme', exact: true })).toBeFocused();
  await page.keyboard.press('Tab'); await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Show solution', exact: true })).toBeEnabled();
  expect(starts).toEqual([{ mode: 'theme', theme: 'fork' }]);
  await expect(page.getByRole('radio', { name: 'Streak', exact: true })).toBeDisabled();
  await page.reload();
  await expect(page.getByTestId('puzzle-board')).toBeVisible();
  await expect(themeRadio).toBeDisabled();
  const rules = page.getByText('How this works', { selector: 'summary', exact: true });
  await rules.focus(); await page.keyboard.press('Enter');
  await page.getByRole('button', { name: 'Give up', exact: true }).focus(); await page.keyboard.press('Enter');
  const streakRadio = page.getByRole('radio', { name: 'Streak', exact: true });
  await expect(streakRadio).toBeEnabled();
  await streakRadio.focus(); await page.keyboard.press('Space');
  await expect(streakRadio).toBeChecked();
  await page.keyboard.press('Tab'); await page.keyboard.press('Enter');
  await expect(page.getByRole('button', { name: 'Show solution', exact: true })).toBeEnabled();
  const type = page.getByRole('button', { name: 'Type a move' });
  await type.focus(); await page.keyboard.press('Enter');
  const move = page.getByRole('textbox', { name: 'Move (UCI or SAN)' });
  await move.focus(); await page.keyboard.type('e5'); await page.keyboard.press('Enter');
  await expect(page.getByText('Streak: 1 · Best: 1')).toBeVisible();
  const mistakesRadio = page.getByRole('radio', { name: 'Your mistakes', exact: true });
  await mistakesRadio.focus(); await page.keyboard.press('Space');
  await expect(page.getByRole('link', { name: 'Review move 4' })).toHaveAttribute('href', /analysis\?ply=7$/);
  await expect(page.getByRole('button', { name: 'Retry move 4' })).toBeEnabled();
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
  await testInfo.attach('mode-keyboard-tree', { body: await page.locator('main').ariaSnapshot(), contentType: 'text/plain' });
});

test('Puzzles in the phone navigation leaves themed practice, and Back returns to it', async ({ page }) => {
  await prepareToday(page);
  await page.setViewportSize({ width: 390, height: 844 });
  const starts: unknown[] = [];
  const streak = { current: 0, best: 0, reset_reason: null };
  await page.route('**/v1/puzzles/**', async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (path.endsWith('/modes')) return route.fulfill({ json: { themes: ['fork'], streak } });
    if (path.endsWith('/opening')) return route.fulfill({ json: { status: 'idle', run: null, preview: null, daily, streak, message: '' } });
    if (path.endsWith('/runs') && request.method() === 'POST') {
      starts.push(request.postDataJSON());
      return route.fulfill({ json: { status: 'exhausted', run: null, daily, streak, message: 'No unseen fork puzzles.' } });
    }
    throw new Error(`Unexpected puzzle request ${request.method()} ${path}`);
  });
  await page.goto('/puzzles?theme=fork');
  await expect(page.getByRole('radio', { name: 'Themes', exact: true })).toBeChecked();
  expect(starts).toEqual([]);
  await page.getByRole('button', { name: 'Start theme', exact: true }).click();
  await expect.poll(() => starts).toEqual([{ mode: 'theme', theme: 'fork' }]);

  await page.getByRole('navigation', { name: 'Main navigation' }).getByRole('button', { name: 'Puzzles', exact: true }).click();
  await expect(page).toHaveURL(/\/puzzles$/);
  await expect(page.getByRole('radio', { name: 'Daily', exact: true })).toBeChecked();
  expect(starts).toHaveLength(1);

  await page.goBack();
  await expect(page).toHaveURL(/\/puzzles\?theme=fork$/);
  await expect(page.getByRole('radio', { name: 'Themes', exact: true })).toBeChecked();
  expect(starts).toEqual([{ mode: 'theme', theme: 'fork' }]);
});
