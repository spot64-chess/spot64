import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { test } from 'vitest';
import { chromium } from '@playwright/test';
import { acquire, artifactProvenance, captureIdentity, captureMatches, compare, compareImages, downloadArtifact, fixtureVersion, measurementFacts, pictureEvidence, renderReport, renderSummary, sourceEvidence } from './visual-report.mjs';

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

test('advisory identity must match the actual checkout, fixture, project, viewport and job attempt', () => {
  const project = 'light-desktop';
  const fixture = { digest: 'c'.repeat(64), viewports: { desktop: '1440×900' } };
  const run = { id: 42, run_attempt: 2 };
  const identity = captureIdentity(SHA, project, '42', '2', 'capture', fixture);
  assert.equal(captureMatches(identity, SHA, project, run, fixture), true);
  for (const [key, value] of Object.entries({
    commit: OTHER, project: 'dark-desktop', runId: '43', attempt: '1', job: 'report', fixture: 'd'.repeat(64), viewport: '390×844',
  })) {
    assert.equal(captureMatches({ ...identity, [key]: value }, SHA, project, run, fixture), false, key);
  }
  assert.equal(captureMatches(null, SHA, project, run, fixture), false);
  assert.equal(captureMatches(identity, SHA, project, run, null), false);
});

test('acquisition rejects otherwise valid advisory evidence with a mismatched manifest', t => {
  const directory = mkdtempSync(join(tmpdir(), 'spot64-advisory-'));
  t.onTestFinished(() => rmSync(directory, { recursive: true, force: true }));
  const project = 'light-desktop', artifactName = `ui-exact-pictures-${project}-2`;
  const fixture = { digest: 'c'.repeat(64), viewports: { desktop: '1440×900' } };
  const run = { id: 42, run_attempt: 2, head_sha: SHA, path: '.github/workflows/visual-review.yml' };
  const artifact = { id: 45, name: artifactName, expired: false, digest: `sha256:${'d'.repeat(64)}` };
  const api = {
    'actions/runs/42': run,
    'actions/runs/42/artifacts?per_page=100': { artifacts: [artifact] },
    'actions/runs/42/attempts/2/jobs?per_page=100': { jobs: [{ name: `Exact-head pictures (${project})`, id: 43, conclusion: 'success' }] },
  };
  const identity = captureIdentity(SHA, project, '42', '2', 'capture', fixture);
  const get = identity => acquire('head', SHA, '42', [project], directory, fixture, {
    readApi: path => api[path],
    readLog: () => logs(SHA, artifact.id).replace(name, artifactName),
    download: (_artifact, target) => {
      writeFileSync(join(target, 'identity.json'), JSON.stringify(identity));
      writeFileSync(join(target, `analysis-${project}.webp`), 'picture');
    },
  })[project];
  const accepted = get(identity);
  assert.equal(accepted.available, true);
  assert.equal(accepted.pictures.analysis.image, join(directory, 'head', '42', project, `analysis-${project}.webp`));
  const rejected = get({ ...identity, fixture: 'e'.repeat(64) });
  assert.equal(rejected.available, false);
  assert.match(rejected.reason, /Advisory capture identity does not match/);
  assert.deepEqual(rejected.pictures, {});
});

test('artifact extraction refuses an expanded set larger than 64 MiB', t => {
  const directory = mkdtempSync(join(tmpdir(), 'spot64-picture-size-'));
  t.onTestFinished(() => rmSync(directory, { recursive: true, force: true }));
  const project = 'light-desktop';
  const source = join(directory, 'source'), output = join(directory, 'output');
  mkdirSync(source);
  mkdirSync(output);
  const member = Buffer.alloc(4 * 1024 * 1024);
  const names = Array.from({ length: 17 }, (_, i) => `screen-${i}-${project}.webp`);
  for (const name of names) writeFileSync(join(source, name), member);
  const zip = join(directory, 'pictures.zip');
  execFileSync('zip', ['-q', zip, ...names], { cwd: source });
  const bytes = readFileSync(zip);
  const artifact = { id: 42, size_in_bytes: bytes.length, digest: `sha256:${createHash('sha256').update(bytes).digest('hex')}` };
  assert.throws(() => downloadArtifact(artifact, output, project, () => bytes), /Picture artifact expands beyond limit/);
});

test('job summary identifies unavailable projects even when neither supplied a single screen', () => {
  const project = 'light-phone';
  const sources = commit => ({ commit, projects: {
    [project]: { available: false, reason: 'Advisory capture failure; exact pictures unavailable' },
  } });
  const summary = renderSummary(sources(SHA), sources(OTHER), [project], []);
  assert.match(summary, /light-phone.*Unavailable: Advisory capture failure/);
  assert.match(summary, /not a pass/);
  assert.match(summary, new RegExp(SHA));
  assert.match(summary, new RegExp(OTHER));
  assert.match(summary, /retains the same base SHA and captures only the head/);
  assert.match(summary, /update the PR onto a newer main commit with picture artifacts/);
  assert.match(summary, /non-exact PR-base evidence/);
});

test('a failed current capture remains unavailable while other projects reuse exact evidence', () => {
  const projects = ['light-desktop', 'dark-phone', 'light-phone'];
  const unavailable = { available: false, reason: 'Run metadata unavailable' };
  const good = runId => ({ available: true, runId });
  const runs = {
    10: Object.fromEntries(projects.map(project => [project, unavailable])),
    9: { 'light-desktop': good('9'), 'dark-phone': good('9'), 'light-phone': unavailable },
    8: { 'light-phone': good('8') },
  };
  const result = sourceEvidence('head', SHA, undefined, projects, '', {
    currentRun: '10', captureProjects: ['light-desktop'], fixture: null,
    find: () => ['9', '8'], read: (_side, _sha, runId) => runs[runId],
  });
  assert.deepEqual(result.projects, {
    'light-desktop': unavailable, 'dark-phone': good('9'), 'light-phone': good('8'),
  });
});

test('each direct data fixture, the design course and the puzzle generator change the identity of otherwise identical immutable trees', t => {
  const folder = mkdtempSync(join(tmpdir(), 'spot64-fixtures-'));
  t.onTestFinished(() => rmSync(folder, { recursive: true, force: true }));
  const git = (...args) => execFileSync('git', args, { cwd: folder, encoding: 'utf8' }).trim();
  git('init', '-q');
  const design = 'apps/spot64-web/tests/design';
  const inputs = ['tests/fixtures/reference_amateur_game.pgn', 'tests/fixtures/lichess_themes/puzzles.csv', 'docs/lesson-packs-example.json'];
  const generator = `${design}/make-puzzles.py`;
  const course = `${design}/course.ts`;
  for (const file of [
    ...['screens.ts', 'course.ts', 'photo.ts', 'seed.ts', 'serve.sh', 'access.ts', 'playwright.config.ts', 'make-puzzles.py']
      .map(name => `${design}/${name}`),
    'apps/spot64-web/tests/e2e/board.ts', ...inputs,
  ]) {
    const path = join(folder, file);
    mkdirSync(dirname(path), { recursive: true });
    writeFileSync(path, file);
  }
  git('add', '.');
  const before = git('write-tree');
  const initial = fixtureVersion(before, folder);
  assert.ok(initial);
  for (const file of [generator, course, ...inputs]) {
    const path = join(folder, file);
    writeFileSync(path, `changed ${file}`);
    git('add', file);
    const after = git('write-tree');
    const next = fixtureVersion(after, folder);
    assert.ok(next);
    assert.notEqual(next.digest, initial.digest, `${file} must change fixture identity`);
    assert.deepEqual(fixtureVersion(before, folder), initial);
    writeFileSync(path, file);
    git('add', file);
  }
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

// In the full parallel run, the other workers compete with Chromium for the CPU: closing it
// took 0.1-0.6 s normally and up to 26.5 s (17 full runs on a 10-core Mac, #483), past
// Vitest's 10 s hook limit. Alone, the whole file takes about 4 s.
const CHROMIUM_TEST_MS = 30_000;
const CHROMIUM_CLOSE_MS = 60_000;

test('real Chromium WebP pixel comparison, evidence states, regions and report links', async t => {
  const folder = mkdtempSync(join(tmpdir(), 'spot64-visual-'));
  t.onTestFinished(() => rmSync(folder, { recursive: true, force: true }));
  const browser = await chromium.launch();
  t.onTestFinished(() => browser.close(), CHROMIUM_CLOSE_MS);
  const page = await browser.newPage();
  async function photo(filename, colour, width, height, patch = null) {
    const bytes = await page.evaluate(({ colour, width, height, patch }) => {
      const canvas = document.createElement('canvas');
      canvas.width = width; canvas.height = height;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = colour; ctx.fillRect(0, 0, width, height);
      if (patch) {
        ctx.fillStyle = patch.colour;
        ctx.fillRect(patch.x, patch.y, patch.width, patch.height);
      }
      return canvas.toDataURL('image/webp', 1).split(',')[1];
    }, { colour, width, height, patch });
    const image = join(folder, filename);
    writeFileSync(image, Buffer.from(bytes, 'base64'));
    return { image, measurement: null };
  }
  const white = await photo('white.webp', 'white', 4, 3);
  const black = await photo('black.webp', 'black', 4, 3);
  const taller = await photo('taller.webp', 'white', 4, 4);
  const gray = await photo('gray.webp', '#808080', 64, 64);
  const noise = await photo('noise.webp', '#888888', 64, 64);
  const spot = await photo('spot.webp', '#808080', 64, 64, { colour: 'black', x: 30, y: 30, width: 2, height: 2 });
  const corrupt = { image: join(folder, 'broken.webp'), measurement: null };
  writeFileSync(corrupt.image, 'not a picture');
  assert.deepEqual((await compareImages(page, white.image, black.image)).region, { x: 0, y: 0, width: 4, height: 3 });
  const sizeDiff = await compareImages(page, white.image, taller.image);
  assert.equal(sizeDiff.total, 16);
  assert.equal(sizeDiff.changed, 4);
  assert.deepEqual(sizeDiff.region, { x: 0, y: 3, width: 4, height: 1 });
  assert.equal(sizeDiff.extentChanged, 4);
  assert.equal(sizeDiff.aboveTolerance, 4);
  assert.deepEqual(sizeDiff.aboveToleranceRegion, { x: 0, y: 3, width: 4, height: 1 });
  const project = 'light-desktop', fixture = { digest: 'fixture', viewports: { desktop: '1440×900' } };
  const side = (pictures, available = true) => ({ commit: SHA, fixture, url: 'https://example.com/run', runId: 1, projects: {
    [project]: { available, reason: 'Artifact unavailable', checkout: SHA, artifact: 'https://example.com/artifact', access: 'Unavailable', pictures },
  } });
  const base = side({ change: white, same: white, missing: white, corrupt: white, 'no-picture': { image: null }, noise: gray, spot: gray });
  const head = side({ change: black, same: white, added: black, corrupt, 'no-picture': { image: null }, noise, spot });
  const rows = await compare(base, head, [project], folder, page);
  const results = Object.fromEntries(rows.map(row => [row.screen, row.status]));
  assert.deepEqual(results, { added: 'added', change: 'changed', corrupt: 'incomparable', missing: 'missing', 'no-picture': 'incomparable', noise: 'low-amplitude', same: 'unchanged', spot: 'changed' });
  const changed = rows.find(row => row.screen === 'change');
  assert.equal(changed.pixels.changed, 12);
  assert.equal(changed.pixels.aboveTolerance, 12);
  const noiseRow = rows.find(row => row.screen === 'noise');
  assert.equal(noiseRow.pixels.changed, 64 * 64);
  assert.ok(noiseRow.pixels.maxChannelDelta > 0 && noiseRow.pixels.maxChannelDelta <= 32);
  assert.deepEqual(noiseRow.pixels.region, { x: 0, y: 0, width: 64, height: 64 });
  assert.equal(noiseRow.pixels.aboveTolerance, 0);
  assert.equal(noiseRow.pixels.aboveToleranceRegion, null);
  assert.ok(noiseRow.difference); // Low-amplitude evidence still has its own diff image.
  const spotRow = rows.find(row => row.screen === 'spot');
  assert.ok(spotRow.pixels.aboveTolerance > 0 && spotRow.pixels.aboveTolerance < 64);
  const region = spotRow.pixels.aboveToleranceRegion;
  assert.ok(region.x <= 30 && region.y <= 30 && region.x + region.width >= 32 && region.y + region.height >= 32);
  assert.ok(region.width <= 8 && region.height <= 8);
  const overlayPixel = (row, x, y) => page.evaluate(async ({ data, x, y }) => {
    const image = new Image();
    image.src = `data:image/png;base64,${data}`;
    await image.decode();
    const canvas = document.createElement('canvas');
    canvas.width = image.width; canvas.height = image.height;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(image, 0, 0);
    return Array.from(ctx.getImageData(x, y, 1, 1).data);
  }, { data: readFileSync(join(folder, row.difference)).toString('base64'), x, y });
  assert.deepEqual(await overlayPixel(spotRow, 30, 30), [255, 0, 125, 255]);
  const amber = await overlayPixel(noiseRow, 0, 0);
  assert.ok(amber[0] > amber[1] && amber[1] > amber[2]);
  const delta = readFileSync(join(folder, changed.difference));
  assert.equal(delta.subarray(1, 4).toString(), 'PNG');
  const report = renderReport(base, head, [project], rows);
  assert.equal(changed.viewport, '1440×900');
  assert.equal(changed.beforeFixture, fixture.digest);
  assert.match(report, /advisory only/);
  assert.match(report, /https:\/\/example\.com\/artifact/);
  assert.match(report, /change-light-desktop-difference\.png/);
  assert.match(report, /Before: Unavailable/);
  assert.match(report, /it can reflect compression or a real subtle change/);
  assert.match(report, /random invitation codes, list ordering or timing/);
  assert.match(report, /not an established product change/);
  const summary = renderSummary(base, head, [project], rows);
  assert.match(summary, /\*\*changed: 2\*\* — change \(light-desktop\), spot \(light-desktop\)/);
  assert.match(summary, /\*\*added: 1\*\* — added \(light-desktop\)/);
  assert.match(summary, /\*\*missing: 1\*\* — missing \(light-desktop\)/);
  assert.match(summary, /\*\*incomparable: 2\*\*/);
  assert.match(summary, /\*\*unchanged: 1\*\*/);
  await page.setViewportSize({ width: 390, height: 844 });
  await page.setContent(report);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth), 0);
  const mismatched = await compare(base, { ...head, fixture: { digest: 'different' } }, [project], folder, page, 'same');
  assert.equal(mismatched[0].status, 'incomparable');
  assert.match(mismatched[0].reason, /Fixture/);
  const absent = await compare(base, side({}, false), [project], folder, page, 'same');
  assert.equal(absent[0].status, 'incomparable');
  assert.match(absent[0].reason, /unavailable/);
}, CHROMIUM_TEST_MS);
