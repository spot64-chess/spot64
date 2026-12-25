import { expect, type Page } from '@playwright/test';

export async function boardTool(page: Page, screen: 'Analysis' | 'Review', action: string) {
  await page.getByRole('button', { name: `${screen} tools`, exact: true }).click();
  await page.getByRole('menuitem', { name: action, exact: true }).click();
}

export async function checkFen(page: Page, fen: string) {
  await boardTool(page, 'Analysis', 'Load position');
  await expect(page.getByLabel('FEN', { exact: true })).toHaveValue(fen);
  await page.getByRole('button', { name: 'Close dialog' }).click();
}

export const reviewBoardStatus = (page: Page) => page.locator('.owned-game-review .coach-board__foot [role="status"]');
