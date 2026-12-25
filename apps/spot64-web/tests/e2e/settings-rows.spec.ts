import { expect, test } from '@playwright/test';
import { prepareToday } from './today';

test('Settings fits in two desktop screens with four groups and preserved controls', async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/puzzles/library', route => route.fulfill({ json: { puzzles: 19 } }));
  await page.addInitScript(() => {
    localStorage.setItem('spot64-board-glide', 'slow');
    localStorage.setItem('spot64-health-panel', 'false');
    localStorage.setItem('spot64-notation', JSON.stringify({ pieces: 'letters', layout: 'sheet', size: 23 }));
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/settings');
  const main = page.getByRole('main');
  await expect(main.getByRole('heading', { level: 2 })).toHaveText(['Board', 'Downloads', 'You', 'About']);
  await expect(main.getByRole('navigation')).toHaveCount(0);
  await expect(main.getByRole('radio', { name: 'Slow' })).toBeChecked();
  await expect(main.getByRole('checkbox', { name: 'Position health panel' })).not.toBeChecked();
  await expect(main.getByRole('radio', { name: 'Letters' })).toBeChecked();
  await expect(main.getByRole('radio', { name: 'Score sheet' })).toBeChecked();
  await expect(main.getByRole('combobox', { name: 'Notation size' })).toHaveValue('23');
  await expect(main.getByText('19 puzzles installed.')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(1800);

  const about = main.getByRole('region', { name: 'About' });
  await expect(about.getByRole('region', { name: 'Version' })).toContainText('Browser version');
  await about.getByRole('link', { name: 'Read licences and board standards' }).click();
  await expect(page.getByRole('heading', { name: 'Spot64 licences' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Tournament standards' })).toBeVisible();
  await expect(page.getByRole('link', { name: /Inter: original copyright/ })).toBeVisible();
});

test('old Settings bookmarks open the row or dialog without triggering the action', async ({ page }) => {
  await prepareToday(page);
  let mutations = 0;
  await page.route('**/v1/players/*/progress/reset', route => { mutations++; return route.abort(); });
  await page.goto('/settings#settings-feedback');
  const feedback = page.getByRole('dialog', { name: 'Send feedback' });
  await expect(feedback).toBeVisible();
  await expect(feedback.getByText(/only your text and any device details/i)).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button', { name: 'Write feedback' })).toBeFocused();
  await page.evaluate(() => { window.location.hash = '#settings-reset'; });
  await expect(page.getByRole('dialog', { name: 'Start over' })).toBeVisible();
  expect(mutations).toBe(0);
  await page.keyboard.press('Escape');
  await page.evaluate(() => { window.location.hash = '#settings-moves'; });
  await expect(page.getByRole('region', { name: 'Pieces in notation' })).toBeFocused();
});

test('coach links preserve the sharing and student actions at their own address', async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/players/*/coaches', route => route.fulfill({ json: { coaches: [] } }));
  await page.route('**/v1/coaches/*/dashboard', route => route.fulfill({ json: { coach_id: 'player-1', students: [] } }));
  await page.goto('/settings');
  const sharing = page.getByRole('region', { name: 'Share with a coach' });
  await expect(sharing).toContainText('cannot open your games');
  await sharing.getByRole('link', { name: 'Open sharing' }).click();
  await expect(page).toHaveURL(/\/coach\?share=1$/);
  await expect(page.getByRole('button', { name: 'Share', exact: true })).toBeVisible();
  await expect(page.getByRole('button', { name: 'Download for your coach' })).toBeVisible();
  await page.goBack();
  await page.getByRole('link', { name: 'Open students' }).click();
  await expect(page).toHaveURL(/\/coach$/);
  await expect(page.getByRole('heading', { name: 'Your students' })).toBeVisible();
});
