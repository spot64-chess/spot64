// Run against a disposable local Spot64 production build. Set NODE_PATH to
// the node_modules containing playwright-core@1.28.1 and install its WebKit.
// node --test tests/compat/lesson-routes.cjs   (SPOT64_TEST_PORT defaults to 8000)
const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');
const { test } = require('node:test');
const { webkit } = require('playwright-core');

test('routes sharing lesson explanations load in WebKit without lookbehind', async () => {
  const origin = 'http://127.0.0.1:' + (process.env.SPOT64_TEST_PORT || '8000');
  const player = randomUUID();
  const headers = { 'Content-Type': 'application/json' };
  async function post(path, body) {
    const response = await fetch(origin + '/v1/' + path, {
      method: 'POST', headers, body: JSON.stringify(body),
    });
    assert.ok(response.ok, path + ' returned ' + response.status);
    return response.json();
  }
  const { access_token: token } = await post('players', { id: player });
  headers.Authorization = 'Bearer ' + token;
  await post('players/' + player + '/onboarding', { action: 'skip' });
  const game = await post('games', { player_id: player, owner_color: 'white', pgn: '1. e4 e5 *' });
  const browser = await webkit.launch();
  try {
    const page = await browser.newPage();
    const supportsLookbehind = await page.evaluate(() => {
      try { return new RegExp('(?<!a)b').test('b'); } catch { return false; }
    });
    assert.equal(supportsLookbehind, false, 'Use the WebKit build from Playwright 1.28.1');
    await page.addInitScript(({ player, token }) => {
      localStorage.setItem('spot64_player_id', player);
      localStorage.setItem('spot64_player_token:' + player, token);
    }, { player, token });
    for (const [path, text] of [
      ['/games/' + game.id + '/analysis', 'Game review'],
      ['/training', 'Find a move'],
      ['/import', 'Import public online games'],
      ['/play', 'Your bot'],
      ['/analysis', 'Load FEN'],
      ['/puzzles', 'Practice mode'],
    ]) {
      await page.goto(origin + path);
      await page.locator('main').getByText(text, { exact: true }).first().waitFor();
      assert.equal(await page.getByText('Screen unavailable', { exact: true }).count(), 0, path);
    }
  } finally {
    await browser.close();
  }
});
