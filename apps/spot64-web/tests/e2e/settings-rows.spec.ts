import { expect, test } from '@playwright/test';
import { prepareToday } from './today';
import { asDesktopApp } from '../design/seed';

test('an available desktop update marks only Settings until you open its row', async ({ page }) => {
  await prepareToday(page);
  await asDesktopApp(page);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/');
  const nav = page.getByRole('navigation', { name: 'Main navigation' });
  const settings = nav.getByRole('button', { name: 'Settings, update available' });
  await expect(settings).toBeVisible();
  await expect(page.getByText('Version 1.3.0 is ready to download.')).toHaveCount(0);
  await expect(nav.getByRole('button', { name: 'Update', exact: true })).toHaveCount(0);
  await settings.click();
  const row = page.getByRole('region', { name: 'Updates', exact: true });
  await expect(row).toContainText('Version 1.3.0 is ready to download.');
  await expect(row.getByRole('button')).toHaveText('Update');
  await expect(page.getByRole('checkbox', { name: 'Automatically check for updates' })).toHaveAccessibleDescription('Looks for updates. You choose when to download.');
});

test('Settings fits in two desktop screens with four groups and preserved controls', async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/puzzles/library', route => route.fulfill({ json: { puzzles: 19 } }));
  await page.addInitScript(() => {
    localStorage.setItem('spot64-board-sounds', 'false');
    localStorage.setItem('spot64-health-panel', 'false');
    localStorage.setItem('spot64-notation', JSON.stringify({ pieces: 'letters', layout: 'sheet', size: 23 }));
  });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto('/settings');
  const main = page.getByRole('main');
  await expect(main.getByRole('heading', { level: 2 })).toHaveText(['Board', 'Downloads', 'You', 'About']);
  await expect(main.getByRole('region')).toHaveCount(4);
  await expect(main.getByRole('navigation')).toHaveCount(0);
  await expect(main.getByRole('checkbox', { name: 'Move sounds' })).not.toBeChecked();
  await expect(main.getByRole('checkbox', { name: 'Position health panel' })).not.toBeChecked();
  await expect(main.getByRole('radio', { name: 'Letters' })).toBeChecked();
  await expect(main.getByRole('radio', { name: 'Score sheet' })).toBeChecked();
  await expect(main.getByRole('combobox', { name: 'Notation size' })).toHaveValue('23');
  await expect(main.getByText('19 puzzles installed.')).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollHeight)).toBeLessThanOrEqual(1800);

  const about = main.getByRole('region', { name: 'About' });
  const version = about.getByRole('group', { name: 'Version' });
  await expect(version).toContainText('Browser version');
  await expect(version.getByRole('link', { name: 'Read release notes' })).toBeVisible();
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
  await expect(page.getByRole('group', { name: 'Pieces in notation', exact: true })).toBeFocused();
  await page.evaluate(() => { window.location.hash = '#settings-release-notes'; });
  await expect(page.getByRole('group', { name: 'Version' })).toBeFocused();
  await page.evaluate(() => { window.location.hash = '#settings-play-puzzles'; });
  await expect(page.getByRole('group', { name: 'Puzzle library' })).toBeFocused();
});

test('coach links preserve the sharing and student actions at their own address', async ({ page }) => {
  await prepareToday(page);
  await page.route('**/v1/players/*/coaches', route => route.fulfill({ json: { coaches: [] } }));
  await page.route('**/v1/coaches/*/dashboard', route => route.fulfill({ json: { coach_id: 'player-1', students: [] } }));
  await page.goto('/settings');
  const sharing = page.getByRole('group', { name: 'Share with a coach' });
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
