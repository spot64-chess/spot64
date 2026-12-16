// Read existing synthetic CI screenshots only; never start a build or change a PR.
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { appendFileSync, lstatSync, mkdirSync, mkdtempSync, readFileSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';

const REPO = 'spot64-chess/spot64';
const PROJECTS = ['light-desktop', 'light-phone', 'dark-desktop', 'dark-phone'];
const CI = '.github/workflows/ci.yml';
const ADVISORY = '.github/workflows/visual-review.yml';
const SHA = /^[a-f0-9]{40}$/;
const SCREEN = /^[a-z0-9]+(?:-[a-z0-9]+)*$/;
const FIXTURE_FILES = [
  ...['screens.ts', 'course.ts', 'photo.ts', 'seed.ts', 'serve.sh', 'make-puzzles.py', 'playwright.config.ts', 'access.ts']
    .map(name => `apps/spot64-web/tests/design/${name}`),
  'apps/spot64-web/tests/e2e/board.ts',
  // File inputs read by seed.ts, screens.ts and the generator invoked by serve.sh.
  'tests/fixtures/reference_amateur_game.pgn',
  'tests/fixtures/lichess_themes/puzzles.csv',
  'docs/lesson-packs-example.json',
];
// Initial visual aid, not a correctness threshold: in the reviewed CI pair
// 48155808344 / 48166461897, five apparently identical desktop screens had
// nonzero decoded differences but no channel delta above 32.
const PIXEL_POLICY = {
  version: 1, channelTolerance: 32,
  basis: 'Observed low-amplitude WebP differences in CI runs 48155808344 and 48166461897; heuristic, not a calibrated noise detector.',
};
const CAPTURE_CAVEAT = 'Even with the same fixture version, random invitation codes, list ordering or timing can vary across captures. Changed means an observed pixel difference, not an established product change.';
const runLink = id => `https://github.com/${REPO}/actions/runs/${id}`;
const artifactLink = (run, id) => `${runLink(run)}/artifacts/${id}`;
const gh = (...args) => execFileSync('gh', args, { encoding: 'utf8', maxBuffer: 32 * 1024 * 1024 });
const api = path => JSON.parse(gh('api', `repos/${REPO}/${path}`));

export function fixtureVersion(commit, root = fileURLToPath(new URL('../../../', import.meta.url))) {
  try {
    const files = FIXTURE_FILES.map(file => {
      const entry = execFileSync('git', ['ls-tree', commit, '--', file], { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim();
      const blob = entry.match(/^\d+ blob ([a-f0-9]{40})\t/);
      if (!blob) throw new Error('missing fixture');
      return [file, blob[1]];
    });
    const config = execFileSync('git', ['show', `${commit}:apps/spot64-web/tests/design/playwright.config.ts`], { cwd: root, encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
    const viewports = Object.fromEntries(['desktop', 'phone'].map(size => {
      const dimensions = config.match(new RegExp(`const ${size} = \\{ width: (\\d+), height: (\\d+) \\}`));
      return [size, dimensions ? `${dimensions[1]}×${dimensions[2]}` : null];
    }));
    return { digest: createHash('sha256').update(JSON.stringify(files)).digest('hex'), files: Object.fromEntries(files), viewports };
  } catch {
    return null;
  }
}

export function captureIdentity(commit, project, runId, attempt, job, fixture = fixtureVersion(commit)) {
  const viewport = fixture?.viewports?.[project.split('-')[1]];
  if (!SHA.test(commit) || !PROJECTS.includes(project) || !viewport || !/^\d+$/.test(runId)
    || !/^\d+$/.test(attempt) || job !== 'capture') throw new Error('Exact capture identity unavailable');
  return { commit, project, runId: String(runId), attempt: String(attempt), job, fixture: fixture.digest, viewport };
}

export function captureMatches(identity, commit, project, run, fixture) {
  try {
    const expected = captureIdentity(commit, project, String(run.id), String(run.run_attempt), 'capture', fixture);
    return Object.entries(expected).every(([key, value]) => identity?.[key] === value);
  } catch { return false; }
}

// GitHub's run.head_sha is the PR head, but the default checkout actually runs a merge commit.
// Require the checkout step's observed SHA and the artifact ID emitted by this job attempt.
export function artifactProvenance(log, expectedCommit, name, id) {
  // eslint-disable-next-line no-control-regex -- GitHub's log formatting includes ANSI escapes.
  const clean = log.replace(/\x1b\[[0-9;]*m/g, '');
  const checkout = [...clean.matchAll(/\[command\][^\r\n]*git log -1 --format=%H\r?\n[^\n]*?\s([a-f0-9]{40})\r?$/gm)];
  const commit = checkout.length === 1 ? checkout[0][1] : null;
  if (commit !== expectedCommit) {
    return { commit, reason: commit ? 'Checkout is not the requested exact commit' : 'Checkout SHA unavailable' };
  }
  const uploaded = clean.split('\n').some(line => line.includes(`Artifact ${name} successfully finalized. Artifact ID ${id}`)
    && line.trimEnd().endsWith(`Artifact ID ${id}`));
  return { commit, reason: uploaded ? null : 'Artifact not tied to this job attempt' };
}

function regular(directory, name) {
  const path = join(directory, name);
  try {
    const stat = lstatSync(path);
    return stat.isFile() && stat.size <= 4 * 1024 * 1024 ? path : null;
  } catch { return null; }
}

function measurements(directory) {
  const file = regular(directory, 'measurements.json');
  if (!file) return {};
  try {
    const value = JSON.parse(readFileSync(file, 'utf8'));
    return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
  } catch { return {}; }
}

export function pictureEvidence(directory, project) {
  const suffix = `-${project}`;
  const raw = measurements(directory);
  const names = new Set([...Object.keys(raw), ...readdirSync(directory).filter(name => name.endsWith('.webp')).map(name => name.slice(0, -5))]);
  return Object.fromEntries([...names].sort().filter(key => key.endsWith(suffix) && SCREEN.test(key.slice(0, -suffix.length)))
    .map(key => [key.slice(0, -suffix.length), { image: regular(directory, `${key}.webp`), measurement: measurementFacts(raw[key]) }]));
}

// Keep numeric facts only; the producer's text snippets are in the complete synthetic artifact.
const number = value => typeof value === 'number' && Number.isFinite(value) ? value : null;
const count = value => Array.isArray(value) ? value.length : null;
export function measurementFacts(raw) {
  if (!raw || typeof raw !== 'object') return null;
  return {
    board: raw.board === null ? 'No board detected' : raw.board && typeof raw.board === 'object'
      ? { width: number(raw.board.width), top: number(raw.board.top) } : null,
    sidewaysScroll: number(raw.sidewaysScroll), pageHeight: number(raw.pageHeight),
    controls: number(raw.controls), smallTargets: count(raw.smallTargets), lowContrast: count(raw.lowContrast),
  };
}

export function downloadArtifact(artifact, target, project, readBytes = (id, limit) => execFileSync('gh',
  ['api', `repos/${REPO}/actions/artifacts/${id}/zip`, '--allow-escape-sequences'], { maxBuffer: limit })) {
  // Download by immutable ID, not name (which may be replaced during a rerun).
  const limit = 32 * 1024 * 1024;
  if (!/^sha256:[a-f0-9]{64}$/.test(artifact.digest ?? '') || artifact.size_in_bytes > limit) {
    throw new Error('Artifact digest or size unavailable');
  }
  const bytes = readBytes(artifact.id, limit);
  if (`sha256:${createHash('sha256').update(bytes).digest('hex')}` !== artifact.digest) throw new Error('Artifact digest mismatch');
  const archive = join(target, 'artifact.zip');
  writeFileSync(archive, bytes);
  const names = execFileSync('unzip', ['-Z1', archive], { encoding: 'utf8', maxBuffer: 1024 * 1024 }).split(/\r?\n/);
  const pictures = names.filter(name => name === 'measurements.json' || name === 'identity.json'
    || (name.endsWith(`-${project}.webp`) && SCREEN.test(name.slice(0, -5))));
  if (new Set(pictures).size !== pictures.length) throw new Error('Duplicate artifact member');
  // Fork-produced archives are untrusted. Bound the expanded total as well as
  // individual members, and stream only the known flat format (no path extraction).
  if (pictures.length > 256) throw new Error('Too many picture members');
  let expanded = 0;
  for (const name of pictures) {
    const member = execFileSync('unzip', ['-p', archive, name], { maxBuffer: 4 * 1024 * 1024 });
    expanded += member.length;
    if (expanded > 64 * 1024 * 1024) throw new Error('Picture artifact expands beyond limit');
    writeFileSync(join(target, name), member);
  }
}

function unavailableItem(reason) {
  return { available: false, reason, checkout: null, artifact: null, artifactDigest: null, access: 'Unavailable', pictures: {} };
}

export function acquire(side, commit, runId, projects, directory, fixture, {
  readApi = api,
  readLog = id => gh('api', `repos/${REPO}/actions/jobs/${id}/logs`, '--allow-escape-sequences'),
  download = downloadArtifact,
} = {}) {
  const items = Object.fromEntries(projects.map(project => [project, unavailableItem('Run metadata unavailable')]));
  let run, artifacts, jobs;
  try {
    run = readApi(`actions/runs/${runId}`);
    if (run.head_sha !== commit || ![CI, ADVISORY].includes(run.path)) {
      return Object.fromEntries(projects.map(project => [project, unavailableItem('Run is not a supported picture workflow on the requested exact commit')]));
    }
    artifacts = readApi(`actions/runs/${runId}/artifacts?per_page=100`).artifacts;
    jobs = readApi(`actions/runs/${runId}/attempts/${run.run_attempt}/jobs?per_page=100`).jobs;
  } catch { return items; }
  const advisory = run.path === ADVISORY;
  for (const project of projects) {
    const item = items[project];
    const name = advisory ? `ui-exact-pictures-${project}-${run.run_attempt}` : `ui-pictures-${project}`;
    const matches = artifacts.filter(artifact => artifact.name === name && !artifact.expired);
    const matchingJobs = jobs.filter(candidate => candidate.name === (advisory
      ? `Exact-head pictures (${project})` : `UI access checks and pictures (${project})`));
    const job = matchingJobs.length === 1 ? matchingJobs[0] : null;
    if (job && job.conclusion !== 'skipped') {
      item.jobId = job.id;
      item.runId = runId;
      item.runAttempt = run.run_attempt;
    }
    if (advisory && job && job.conclusion !== 'success') {
      item.reason = `Advisory capture ${job.conclusion ?? 'unavailable'}; exact pictures unavailable`;
      continue;
    }
    if (matches.length !== 1 || !job) {
      item.reason = 'Artifact or matching job absent, expired or ambiguous';
      continue;
    }
    const artifact = matches[0];
    item.artifact = artifactLink(runId, artifact.id);
    try {
      const proof = artifactProvenance(readLog(job.id), commit, name, artifact.id);
      item.checkout = proof.commit;
      if (proof.reason) { item.reason = proof.reason; continue; }
      const access = job.steps?.find(step => step.name === 'UI access checks and design pictures');
      if (access?.conclusion === 'success') item.access = 'Combined access/picture step passed (sampled access screens only)';
      else if (access) item.access = `Combined access/picture step: ${access.conclusion ?? 'unavailable'}; access result unavailable`;
      else if (advisory) item.access = 'Not run by the picture-only advisory job';
      const target = join(directory, side, String(runId), project);
      mkdirSync(target, { recursive: true });
      download(artifact, target, project);
      if (advisory) {
        const identity = JSON.parse(readFileSync(join(target, 'identity.json'), 'utf8'));
        if (!captureMatches(identity, commit, project, run, fixture)) {
          item.reason = 'Advisory capture identity does not match its commit, fixture, project, viewport or job attempt';
          continue;
        }
      }
      item.artifactDigest = artifact.digest;
      item.pictures = pictureEvidence(target, project);
      if (!Object.values(item.pictures).some(picture => picture.image)) {
        item.reason = 'No pictures in exact-commit artifact';
        continue;
      }
      item.available = true;
      item.reason = null;
    } catch { item.reason = 'Checkout logs or artifact contents unavailable'; }
  }
  return items;
}

function discover(commit) {
  const runs = [];
  for (const workflow of [CI, ADVISORY]) {
    try {
      const { workflow_runs: candidates } = api(`actions/workflows/${workflow.split('/').at(-1)}/runs?head_sha=${commit}&status=completed&per_page=10`);
      // Required PR CI runs are synthetic merge-context, not exact-head evidence.
      runs.push(...candidates.filter(run => workflow !== CI || run.event !== 'pull_request'));
    } catch { /* Missing/expired workflow evidence is unavailable. */ }
  }
  return runs.sort((a, b) => b.id - a.id).map(run => String(run.id));
}

export function sourceEvidence(side, commit, runId, projects, directory, {
  currentRun, captureProjects = [], fixture = fixtureVersion(commit), find = discover, read = acquire,
} = {}) {
  const candidates = runId ? [runId] : [...new Set([...(currentRun ? [currentRun] : []), ...find(commit)])];
  const items = Object.fromEntries(projects.map(project => [project, unavailableItem('No exact-commit artifact found')]));
  const remaining = new Set(projects);
  for (const candidate of candidates) {
    if (!remaining.size) break;
    const found = read(side, commit, candidate, [...remaining], directory, fixture);
    for (const project of remaining) {
      const item = found[project];
      // Never hide a requested current capture's failure (including unavailable run metadata) with older evidence.
      if (item.available || (candidate === currentRun && captureProjects.includes(project))) remaining.delete(project);
      if (item.available || item.jobId || !items[project].jobId) items[project] = item;
    }
  }
  return { commit, fixture, runId: runId ?? null, url: runId ? runLink(runId) : null, projects: items };
}

// Isolated Chromium decodes the existing WebP format, as in the capture suite. It visits no site.
export async function compareImages(page, before, after) {
  const data = path => `data:image/webp;base64,${readFileSync(path).toString('base64')}`;
  return page.evaluate(async ([a, b, tolerance]) => {
    const decode = async src => { const img = new Image(); img.src = src; await img.decode(); return img; };
    const [left, right] = await Promise.all([decode(a), decode(b)]);
    const width = Math.max(left.naturalWidth, right.naturalWidth);
    const height = Math.max(left.naturalHeight, right.naturalHeight);
    if (width * height > 10_000_000) throw new Error('Image extent too large for comparison');
    const canvas = document.createElement('canvas');
    canvas.width = width; canvas.height = height;
    const ctx = canvas.getContext('2d', { willReadFrequently: true });
    const pixels = image => {
      ctx.clearRect(0, 0, width, height);
      ctx.drawImage(image, 0, 0);
      return ctx.getImageData(0, 0, width, height);
    };
    const beforeData = pixels(left).data;
    const output = pixels(right);
    const afterData = output.data;
    let changed = 0, aboveTolerance = 0, maxChannelDelta = 0, extentChanged = 0;
    let x1 = width, x2 = -1, y1 = height, y2 = -1;
    let strongX1 = width, strongX2 = -1, strongY1 = height, strongY2 = -1;
    for (let y = 0; y < height; y++) {
      for (let x = 0; x < width; x++) {
        const i = 4 * (y * width + x);
        // The union of the two image extents includes added/removed page content, not blank padding.
        const inLeft = x < left.naturalWidth && y < left.naturalHeight;
        const inRight = x < right.naturalWidth && y < right.naturalHeight;
        if (!inLeft && !inRight) continue;
        const extentDiffers = inLeft !== inRight;
        const delta = extentDiffers ? 0 : Math.max(
          Math.abs(beforeData[i] - afterData[i]), Math.abs(beforeData[i + 1] - afterData[i + 1]),
          Math.abs(beforeData[i + 2] - afterData[i + 2]), Math.abs(beforeData[i + 3] - afterData[i + 3]),
        );
        if (extentDiffers) extentChanged++;
        maxChannelDelta = Math.max(maxChannelDelta, delta);
        if (extentDiffers || delta) {
          changed++; x1 = Math.min(x1, x); x2 = Math.max(x2, x); y1 = Math.min(y1, y); y2 = Math.max(y2, y);
        }
        if (extentDiffers || delta > tolerance) {
          aboveTolerance++;
          strongX1 = Math.min(strongX1, x); strongX2 = Math.max(strongX2, x);
          strongY1 = Math.min(strongY1, y); strongY2 = Math.max(strongY2, y);
          afterData[i] = 255; afterData[i + 1] = 0; afterData[i + 2] = 125; afterData[i + 3] = 255;
        } else {
          const dim = Math.round((afterData[i] + afterData[i + 1] + afterData[i + 2]) / 6 + 100);
          // Show low-amplitude differences in subdued amber rather than obscuring strong regions.
          const tint = delta / (2 * tolerance);
          afterData[i] = dim + (255 - dim) * tint;
          afterData[i + 1] = dim + (160 - dim) * tint;
          afterData[i + 2] = dim * (1 - tint);
        }
      }
    }
    ctx.putImageData(output, 0, 0);
    return {
      changed, total: left.naturalWidth * left.naturalHeight + right.naturalWidth * right.naturalHeight
        - Math.min(left.naturalWidth, right.naturalWidth) * Math.min(left.naturalHeight, right.naturalHeight),
      beforeSize: [left.naturalWidth, left.naturalHeight], afterSize: [right.naturalWidth, right.naturalHeight],
      aboveTolerance, maxChannelDelta, extentChanged,
      region: changed ? { x: x1, y: y1, width: x2 - x1 + 1, height: y2 - y1 + 1 } : null,
      aboveToleranceRegion: aboveTolerance ? {
        x: strongX1, y: strongY1, width: strongX2 - strongX1 + 1, height: strongY2 - strongY1 + 1,
      } : null,
      diff: changed ? canvas.toDataURL('image/png').split(',')[1] : null,
    };
  }, [data(before), data(after), PIXEL_POLICY.channelTolerance]);
}

export async function compare(base, head, projects, directory, page, onlyScreen) {
  const rows = [];
  for (const project of projects) {
    const a = base.projects[project], b = head.projects[project];
    const screens = new Set(onlyScreen ? [onlyScreen] : [...Object.keys(a.pictures), ...Object.keys(b.pictures)]);
    for (const screen of [...screens].sort()) {
      const [theme, size] = project.split('-');
      const left = a.pictures[screen], right = b.pictures[screen];
      const beforeViewport = base.fixture?.viewports?.[size] ?? null;
      const afterViewport = head.fixture?.viewports?.[size] ?? null;
      const row = { screen, theme, viewport: beforeViewport === afterViewport ? beforeViewport : null, beforeViewport, afterViewport, project,
        beforeFixture: base.fixture?.digest ?? null, afterFixture: head.fixture?.digest ?? null, status: 'incomparable', reason: null,
        before: null, after: null, difference: null, beforeMeasurement: left?.measurement ?? null, afterMeasurement: right?.measurement ?? null };
      rows.push(row);
      for (const [side, picture] of [['before', left], ['after', right]]) {
        if (!picture?.image) continue;
        const name = `${screen}-${project}-${side}.webp`;
        writeFileSync(join(directory, name), readFileSync(picture.image));
        row[side] = name;
      }
      if (!a.available || !b.available) row.reason = 'One or both exact-commit artifacts unavailable';
      else if (!row.before && !row.after) row.reason = 'Neither side has a picture';
      else if (!row.before) row.status = 'added';
      else if (!row.after) row.status = 'missing';
      else if (!base.fixture || !head.fixture || base.fixture.digest !== head.fixture.digest) row.reason = 'Fixture version differs or is unavailable';
      else if (!row.viewport) row.reason = 'Viewport differs or is unavailable';
      else {
        let result;
        try { result = await compareImages(page, left.image, right.image); }
        catch { row.reason = 'Picture could not be decoded or compared'; continue; }
        const { diff, ...facts } = result;
        row.pixels = facts;
        row.status = facts.aboveTolerance ? 'changed' : facts.changed ? 'low-amplitude' : 'unchanged';
        if (diff) {
          row.difference = `${screen}-${project}-difference.png`;
          writeFileSync(join(directory, row.difference), Buffer.from(diff, 'base64'));
        }
      }
    }
  }
  return rows;
}

const html = value => String(value).replace(/[&<>"']/g, char => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[char]);
const val = value => value === null ? 'Unavailable' : html(value);
function facts(measure) {
  if (!measure) return 'Unavailable';
  const { board } = measure;
  return `Board: ${board && typeof board === 'object' ? `${val(board.width)} px wide, top ${val(board.top)} px` : val(board)}; `
    + `sideways scroll: ${val(measure.sidewaysScroll)} px; page height: ${val(measure.pageHeight)} px; `
    + `controls: ${val(measure.controls)}; small targets: ${val(measure.smallTargets)}; CSS low-contrast candidates: ${val(measure.lowContrast)}`;
}
const image = file => file ? `<a href="${html(file)}"><img loading="lazy" src="${html(file)}" alt="${html(file)}"></a>` : 'Unavailable';
export function renderReport(base, head, projects, rows, onlyScreen) {
  const coverage = ['changed', 'low-amplitude', 'added', 'missing', 'incomparable', 'unchanged'].map(status => `${status}: ${rows.filter(row => row.status === status).length}`).join(' · ');
  const source = (title, side) => `<h2>${title}</h2><p>Requested commit: <code>${html(side.commit)}</code><br>Fixture SHA-256: <code>${val(side.fixture?.digest ?? null)}</code>${side.url ? `<br><a href="${html(side.url)}">CI run ${html(side.runId)}</a>` : ''}</p><ul>`
    + projects.map(project => {
      const item = side.projects[project];
      const job = item.jobId ? `; <a href="${runLink(item.runId)}/job/${item.jobId}">run ${item.runId}, attempt ${item.runAttempt}, job ${item.jobId}</a>` : '';
      return `<li>${html(project)}: ${item.available ? `${Object.keys(item.pictures).length} screen records` : html(item.reason)}; checked out: <code>${val(item.checkout)}</code>; accessibility: ${html(item.access)}; ${item.artifact ? `<a href="${html(item.artifact)}">complete artifact</a>` : 'artifact unavailable'}${job}</li>`;
    }).join('') + '</ul>';
  return `<!doctype html><html lang="en"><meta charset="utf-8"><title>Spot64 visual review</title><style>body{font:16px system-ui;margin:2rem;color:#222}code{overflow-wrap:anywhere}article{border-top:1px solid #bbb;padding:1rem 0}.images{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:1rem}.images img{width:100%;height:auto}.images h4{margin:.5rem 0}a{color:#0645ad}@media(max-width:700px){.images{grid-template-columns:1fr}}</style>
<h1>Spot64 visual review — advisory only</h1><p>${html(coverage)}. ${onlyScreen ? `Screen filter: ${html(onlyScreen)}.` : ''}</p>
<p>All exact decoded WebP pixel differences are counted in the raw metrics. Magenta marks pixels with an absolute RGBA channel delta above ${PIXEL_POLICY.channelTolerance} (0–255) or pixels outside the other image's extent. Amber marks nonzero differences at or below the tolerance. A low-amplitude row has only the latter; it can reflect compression or a real subtle change, so inspect the before and after images. ${html(PIXEL_POLICY.basis)} Unchanged pixels do not establish behaviour, accessibility or chess correctness. Added/missing mean absent on one evidence side, not a confirmed product addition/removal. The measurement contrast probe samples CSS colours, not all backgrounds; the combined access suite samples screens, not every capture. Pictures can be cropped at 5000 px.</p>
<p>${html(CAPTURE_CAVEAT)}</p>
${source('Base', base)}${source('Head', head)}
${rows.map(row => `<article><h3>${html(row.screen)} — ${html(row.theme)} ${row.viewport ? html(row.viewport) : `${val(row.beforeViewport)} → ${val(row.afterViewport)}`} — ${html(row.status)}</h3>
${row.reason ? `<p>${html(row.reason)}</p>` : ''}${row.pixels ? `<p>${row.pixels.aboveTolerance} / ${row.pixels.total} above tolerance or outside the other image's extent; highlighted region ${html(JSON.stringify(row.pixels.aboveToleranceRegion))}. Raw: ${row.pixels.changed} changed pixels, region ${html(JSON.stringify(row.pixels.region))}, maximum overlapping channel delta ${row.pixels.maxChannelDelta}, extent-only pixels ${row.pixels.extentChanged}. Images ${row.pixels.beforeSize.join('×')} → ${row.pixels.afterSize.join('×')}.</p>` : ''}
<p>Before: ${facts(row.beforeMeasurement)}<br>After: ${facts(row.afterMeasurement)}</p><div class="images"><div><h4>Before</h4>${image(row.before)}</div><div><h4>After</h4>${image(row.after)}</div><div><h4>Difference</h4>${image(row.difference)}</div></div></article>`).join('\n')}
</html>`;
}

export function renderSummary(base, head, projects, rows) {
  const lines = ['## Exact-commit visual review — advisory only', '',
    `Base: \`${base.commit}\` · Head: \`${head.commit}\``, '',
    'Unavailable or unchanged evidence is not a pass and does not establish UI correctness.', '',
    '| Project | Base evidence | Head evidence |', '| --- | --- | --- |'];
  const evidence = item => `${item.available ? 'Available' : `Unavailable: ${item.reason}`}${item.artifact ? ` ([artifact](${item.artifact}))` : ''}`;
  for (const project of projects) lines.push(`| ${project} | ${evidence(base.projects[project])} | ${evidence(head.projects[project])} |`);
  if (projects.some(project => !base.projects[project].available)) {
    lines.push('', 'Exact base pictures are unavailable for one or more projects. Re-running this advisory workflow retains the same base SHA and captures only the head. '
      + 'Ask a maintainer to check or re-run existing CI for that exact base, then re-run the advisory workflow. If exact base pictures cannot be obtained, update the PR onto a newer main commit with picture artifacts and use its new report. '
      + 'A local comparison against an older ancestor can provide context, but label it as non-exact PR-base evidence; it cannot replace the exact comparison.');
  }
  lines.push('', ...['changed', 'low-amplitude', 'added', 'missing', 'incomparable', 'unchanged'].map(status => {
    const selected = rows.filter(row => row.status === status);
    const names = status === 'unchanged' ? '' : selected.map(row => `${row.screen} (${row.project})`).join(', ');
    return `- **${status}: ${selected.length}**${names ? ` — ${names}` : ''}`;
  }), '', 'Open the report artifact for before/after images, highlighted regions, measurements and immutable source identities.', '');
  return lines.join('\n');
}

function publicSource(source) {
  return { ...source, projects: Object.fromEntries(Object.entries(source.projects).map(([project, { pictures, ...item }]) => [project, { ...item, screens: Object.keys(pictures) }])) };
}

async function main() {
  const { values } = parseArgs({ options: {
    base: { type: 'string' }, 'base-run': { type: 'string' }, head: { type: 'string' }, 'head-run': { type: 'string' },
    'current-run': { type: 'string' }, 'capture-projects': { type: 'string' }, output: { type: 'string' }, project: { type: 'string', multiple: true },
    screen: { type: 'string' }, help: { type: 'boolean' }, missing: { type: 'boolean' }, fixture: { type: 'boolean' },
  } });
  if (values.help) {
    console.log(`node apps/spot64-web/scripts/visual-report.mjs --base SHA [--base-run RUN] --head SHA [--head-run RUN] --output NEW_DIR [--project light-desktop] [--screen NAME]
Automatically finds exact-commit CI/advisory artifacts unless run IDs are specified. Requires gh, unzip, the commits in local git, installed frontend dependencies and Playwright Chromium. No CI or PR changes.

Workflow options:
  --missing --head SHA [--head-run RUN] [--project PROJECT]  Print JSON array of projects with no available exact-head pictures.
  --fixture --head SHA                                    Print fixture digest, file identities and viewports from the exact Git tree.
  --current-run RUN                                       Also inspect this in-progress advisory run for head evidence.
  --capture-projects JSON                                 Expected capture projects in --current-run (JSON array); failed current captures stay unavailable, without falling back to older runs.`);
    return;
  }
  const projects = [...new Set(values.project ?? PROJECTS)];
  const captureProjects = JSON.parse(values['capture-projects'] ?? '[]');
  if (!Array.isArray(captureProjects) || !captureProjects.every(project => PROJECTS.includes(project))
    || (captureProjects.length && !values['current-run'])) throw new Error('Invalid current capture projects');
  if (!projects.every(project => PROJECTS.includes(project))) throw new Error('Invalid project');
  if (values.fixture) {
    if (!SHA.test(values.head ?? '')) throw new Error('Fixture requires the full commit SHA');
    const fixture = fixtureVersion(values.head);
    if (!fixture || !Object.values(fixture.viewports).every(Boolean)) throw new Error('Exact fixture identity unavailable');
    console.log(JSON.stringify(fixture));
    return;
  }
  if (!SHA.test(values.head ?? '') || (!values.missing && (!SHA.test(values.base ?? '') || !values.output))
    || [values['base-run'], values['head-run'], values['current-run']].some(value => value !== undefined && !/^\d+$/.test(value))
    || (values.screen && !SCREEN.test(values.screen))) throw new Error('Specify full commit SHAs and valid run/output/screen options (see --help)');
  const scratch = mkdtempSync(join(tmpdir(), 'spot64-visual-artifacts-'));
  try {
    const head = sourceEvidence('head', values.head, values['head-run'], projects, scratch, { currentRun: values['current-run'], captureProjects });
    if (values.missing) {
      console.log(JSON.stringify(projects.filter(project => !head.projects[project].available)));
      return;
    }
    const base = sourceEvidence('base', values.base, values['base-run'], projects, scratch);
    const directory = resolve(values.output);
    mkdirSync(directory); // Never overwrite earlier evidence.
    const { chromium } = await import('@playwright/test');
    const browser = await chromium.launch();
    try {
      const rows = await compare(base, head, projects, directory, await browser.newPage(), values.screen);
      writeFileSync(join(directory, 'report.html'), renderReport(base, head, projects, rows, values.screen));
      writeFileSync(join(directory, 'report.json'), JSON.stringify({ pixelDifferencePolicy: PIXEL_POLICY, captureCaveat: CAPTURE_CAVEAT, base: publicSource(base), head: publicSource(head), projects, screen: values.screen ?? null, rows }, null, 2) + '\n');
      if (process.env.GITHUB_STEP_SUMMARY) appendFileSync(process.env.GITHUB_STEP_SUMMARY, renderSummary(base, head, projects, rows));
      console.log(join(directory, 'report.html'));
    } finally { await browser.close(); }
  } finally { rmSync(scratch, { recursive: true, force: true }); }
}

if (process.argv[1] && pathToFileURL(resolve(process.argv[1])).href === import.meta.url) {
  await main();
}
