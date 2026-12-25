import { expect, test } from '@playwright/test';
import { prepareToday } from './today';

for (const colorScheme of ['light', 'dark'] as const) {
  test(`reset progress keeps primary ink on Continue and reload (${colorScheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme });
    await prepareToday(page);
    await page.route('**/v1/players/*/progress/reset', route => route.fulfill({ json: {
      player_id: 'player-1', reset_at: '2026-11-30T12:00:00Z', cleared: {},
    } }));
    await page.goto('/settings#settings-reset');
    const panel = page.getByRole('dialog', { name: 'Start over' });
    const opener = panel.getByRole('button', { name: 'Reset learning progress…' });
    const danger = await opener.evaluate(element => getComputedStyle(element).color);

    await opener.click();
    await panel.getByLabel('Type RESET PROGRESS to confirm').fill('RESET PROGRESS');
    const confirm = panel.getByRole('button', { name: 'Permanently reset learning progress' });
    const primaryInk = await confirm.evaluate(element => getComputedStyle(element).color);
    expect(primaryInk).not.toBe(danger);
    await confirm.click();

    const proceed = panel.getByRole('button', { name: 'Continue and reload' });
    await expect(proceed).toBeVisible();
    expect(await proceed.evaluate(element => getComputedStyle(element).color)).toBe(primaryInk);
  });
}
