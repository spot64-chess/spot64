/* A small format 2 course for the design suites, written here so they read no extra file: two chapters, a text
   page, a lesson with two accepted answers, a lesson the engine rejects and a mate in two with two lines. */
import { expect, type Page } from '@playwright/test';

export function designCourse(id: string) {
  return {
    format: 'spot64-lesson-pack', format_version: 2, id, title: 'First mates',
    author: 'Spot64 contributors', version: '1.0', licence: 'CC0-1.0', attribution: 'Spot64 contributors',
    chapters: [
      { id: 'queen', title: 'Mate with the queen', concepts: ['checkmate'], pages: [
        { kind: 'prose', id: 'what-mate-is', title: 'What checkmate is', concepts: ['checkmate'], prerequisites: ['check'], blocks: [
          { text: 'Checkmate ends the game: the king is in check and cannot get out of it.\nWith the queen next to the enemy king, your own king often protects the queen.' },
          { fen: '7k/6Q1/6K1/8/8/8/8/8 b - - 1 1', caption: 'Black is checkmated: the white king protects the queen.' },
        ] },
        { kind: 'lesson', id: 'two-queen-mates', title: 'Two ways to mate', fen: '7k/5Q2/6K1/8/8/8/8/8 w - - 0 1', objective: 'White to move: deliver checkmate.',
          concepts: ['checkmate'], prerequisites: ['check'], explanation: 'Qg7 and Qf8 both mate.', answers: [
            { id: 'qg7', move: 'f7g7', comment: 'The king on g6 protects the queen.' },
            { id: 'qf8', move: 'f7f8', comment: 'The queen covers the whole back rank.' },
          ] },
        { kind: 'lesson', id: 'rejected-stalemate', title: 'Rejected stalemate example', fen: '7k/5Q2/6K1/8/8/8/8/8 w - - 0 1', objective: 'White to move: deliver checkmate.',
          explanation: 'Qe6 stalemates.', answers: [{ id: 'qg7', move: 'f7g7' }, { id: 'qe6', move: 'f7e6' }] },
      ] },
      { id: 'rook', title: 'Mate with the rook', licence: 'CC-BY-4.0', attribution: 'Spot64 contributors, rook chapter', pages: [
        { kind: 'lesson', id: 'king-and-rook', title: 'Drive the king to the corner', fen: 'k7/8/2K5/8/8/8/8/7R w - - 0 1', objective: 'White to move: mate in two.',
          concepts: ['basic_mates'], prerequisites: ['checkmate'], explanation: 'Your king takes the squares next to the black king; then the rook mates on the edge.', answers: [
            { id: 'kb6', move: 'c6b6', reply: 'a8b8', then: [{ id: 'rh8', move: 'h1h8' }] },
            { id: 'kc7', move: 'c6c7', reply: 'a8a7', then: [{ id: 'ra1', move: 'h1a1' }] },
          ] },
      ] },
    ],
  };
}

/** Adds the course from Library and waits for the engine to check it. Adding an id already installed is refused with a
    message and changes nothing, so a later window of the same player reuses the course the first one added. */
export async function addDesignCourse(page: Page, id: string): Promise<void> {
  const main = page.getByRole('main');
  await main.getByLabel('Add a lesson pack file').setInputFiles({ name: 'course.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(designCourse(id))) });
  const open = main.getByRole('button', { name: /^Open Drive the king to the corner/ }).first();
  await expect(async () => {
    await main.getByRole('button', { name: 'Refresh the list', exact: true }).click();
    await expect(open).toBeVisible({ timeout: 1500 });
  }).toPass({ timeout: 60_000 });
}
