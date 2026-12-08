import assert from 'node:assert/strict';
import { mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'vitest';
import { chromium } from '@playwright/test';
import { artifactProvenance, compare, compareImages, measurementFacts, pictureEvidence, renderReport } from './visual-report.mjs';

const SHA = 'a'.repeat(40);
const OTHER = 'b'.repeat(40);
const name = 'ui-pictures-light-desktop';
const logs = (sha, id = 42) => `2026-01-01T00:00:00.1Z [command]/usr/bin/git log -1 --format=%H\r\n2026-01-01T00:00:00.2Z ${sha}\r\n2026-01-01T00:00:01.1Z Artifact ${name} successfully finalized. Artifact ID ${id}\r\n`;

test('checkout evidence rejects a synthetic merge, an ambiguous checkout and a similarly prefixed artifact ID', () => {
  assert.deepEqual(artifactProvenance(logs(SHA), SHA, name, 42), { commit: SHA, reason: null });
  assert.deepEqual(artifactProvenance(logs(OTHER), SHA, name, 42), { commit: OTHER, reason: 'Checkout is not the requested exact commit' });
  assert.equal(artifactProvenance(logs(SHA) + logs(SHA), SHA, name, 42).commit, null);
  assert.equal(artifactProvenance(logs(SHA, 424), SHA, name, 42).reason, 'Artifact not tied to this job attempt');
});

test('missing measurement fields are unavailable, genuine zero/no-board retained without copying text', () => {
  assert.equal(measurementFacts(undefined), null);
  assert.deepEqual(measurementFacts({ board: null, sidewaysScroll: 0, controls: 0, smallTargets: [], lowContrast: ['fixture text'] }), {
    board: 'No board detected', sidewaysScroll: 0, pageHeight: null, controls: 0, smallTargets: 0, lowContrast: 1,
  });
  assert.deepEqual(measurementFacts({ board: { width: 300, top: 7 } }).board, { width: 300, top: 7 });
});

test('existing picture contract includes measurement-only cases but not another project or unrelated files', t => {
  const folder = mkdtempSync(join(tmpdir(), 'spot64-visual-'));
  t.onTestFinished(() => rmSync(folder, { recursive: true, force: true }));
  writeFileSync(join(folder, 'analysis-light-desktop.webp'), 'image');
  writeFileSync(join(folder, 'analysis-dark-desktop.webp'), 'image');
  writeFileSync(join(folder, 'measurements.json'), JSON.stringify({ 'play-game-light-desktop': { sidewaysScroll: 0 }, 'analysis-dark-desktop': { sidewaysScroll: 3 } }));
  const evidence = pictureEvidence(folder, 'light-desktop');
  assert.deepEqual(Object.keys(evidence), ['analysis', 'play-game']);
  assert.equal(evidence.analysis.measurement, null);
  assert.equal(evidence['play-game'].image, null);
  assert.equal(evidence['play-game'].measurement.sidewaysScroll, 0);
});

test('real Chromium WebP pixel comparison, evidence states, regions and report links', async t => {
  const folder = mkdtempSync(join(tmpdir(), 'spot64-visual-'));
  t.onTestFinished(() => rmSync(folder, { recursive: true, force: true }));
  const browser = await chromium.launch();
  t.onTestFinished(() => browser.close());
  const page = await browser.newPage();
  async function photo(filename, colour, width, height) {
    const bytes = await page.evaluate(({ colour, width, height }) => {
      const canvas = document.createElement('canvas');
      canvas.width = width; canvas.height = height;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = colour; ctx.fillRect(0, 0, width, height);
      return canvas.toDataURL('image/webp', 1).split(',')[1];
    }, { colour, width, height });
    const image = join(folder, filename);
    writeFileSync(image, Buffer.from(bytes, 'base64'));
    return { image, measurement: null };
  }
  const white = await photo('white.webp', 'white', 4, 3);
  const black = await photo('black.webp', 'black', 4, 3);
  const taller = await photo('taller.webp', 'white', 4, 4);
  const corrupt = { image: join(folder, 'broken.webp'), measurement: null };
  writeFileSync(corrupt.image, 'not a picture');
  assert.deepEqual((await compareImages(page, white.image, black.image)).region, { x: 0, y: 0, width: 4, height: 3 });
  const sizeDiff = await compareImages(page, white.image, taller.image);
  assert.equal(sizeDiff.total, 16);
  assert.equal(sizeDiff.changed, 4);
  assert.deepEqual(sizeDiff.region, { x: 0, y: 3, width: 4, height: 1 });
  const project = 'light-desktop', fixture = { digest: 'fixture', viewports: { desktop: '1440×900' } };
  const side = (pictures, available = true) => ({ commit: SHA, fixture, url: 'https://example.com/run', runId: 1, projects: {
    [project]: { available, reason: 'Artifact unavailable', checkout: SHA, artifact: 'https://example.com/artifact', access: 'Unavailable', pictures },
  } });
  const base = side({ change: white, same: white, missing: white, corrupt: white, 'no-picture': { image: null } });
  const head = side({ change: black, same: white, added: black, corrupt, 'no-picture': { image: null } });
  const rows = await compare(base, head, [project], folder, page);
  const results = Object.fromEntries(rows.map(row => [row.screen, row.status]));
  assert.deepEqual(results, { added: 'added', change: 'changed', corrupt: 'incomparable', missing: 'missing', 'no-picture': 'incomparable', same: 'unchanged' });
  const changed = rows.find(row => row.screen === 'change');
  assert.equal(changed.pixels.changed, 12);
  const delta = readFileSync(join(folder, changed.difference));
  assert.equal(delta.subarray(1, 4).toString(), 'PNG');
  const report = renderReport(base, head, [project], rows);
  assert.equal(changed.viewport, '1440×900');
  assert.equal(changed.beforeFixture, fixture.digest);
  assert.match(report, /advisory only/);
  assert.match(report, /https:\/\/example\.com\/artifact/);
  assert.match(report, /change-light-desktop-difference\.png/);
  assert.match(report, /Before: Unavailable/);
  const mismatched = await compare(base, { ...head, fixture: { digest: 'different' } }, [project], folder, page, 'same');
  assert.equal(mismatched[0].status, 'incomparable');
  assert.match(mismatched[0].reason, /Fixture/);
  const absent = await compare(base, side({}, false), [project], folder, page, 'same');
  assert.equal(absent[0].status, 'incomparable');
  assert.match(absent[0].reason, /unavailable/);
});
