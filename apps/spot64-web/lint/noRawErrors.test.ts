import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { expect, it } from 'vitest';

const executable = join(process.cwd(), 'node_modules', '.bin', process.platform === 'win32' ? 'oxlint.CMD' : 'oxlint');

function lint(sourceName: string, source: string) {
  const dir = mkdtempSync(join(process.cwd(), 'src', 'lint-error-test-'));
  try {
    const path = join(dir, sourceName);
    writeFileSync(path, source);
    const result = spawnSync(executable, [path], { encoding: 'utf8', shell: process.platform === 'win32' });
    return { status: result.status, errors: (`${result.stdout}\n${result.stderr}`).match(/spot64-ui[/(]no-raw-errors\)?/g) ?? [] };
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}

it('fails oxlint for raw exception text in components', () => {
  const result = lint('Offender.tsx', [
    'export function Offender({ error, loadError }: { error: Error; loadError: Error }) {',
    'return <p>{error.message}{String(error)}{`Failed: ${error}`}{error.toString()}{"Failed: " + error}{loadError.message}</p>;',
    '}',
  ].join('\n'));
  expect(result.status).toBe(1);
  expect(result.errors).toHaveLength(6);
});

it('catches arbitrary caught names in TS hooks and promise handlers', () => {
  const result = lint('useOffender.ts', [
    'export function hook(setNotice: (text: string) => void) {',
    'try { throw new Error(); } catch (unexpected) { setNotice(unexpected.message); setNotice(`${unexpected}`); }',
    'Promise.resolve().catch(problem => { setNotice(String(problem)); setNotice(problem.toString()); setNotice("Failed: " + problem); });',
    '}',
  ].join('\n'));
  expect(result.status).toBe(1);
  expect(result.errors).toHaveLength(5);
});

it('allows diagnostics, comparisons and the shared wording layer', () => {
  const result = lint('Allowed.tsx', [
    'declare const logger: { warn(text: unknown): void };',
    'declare const errorNotice: (error: unknown, action: string) => string;',
    'export function Allowed({ error }: { error: Error }) {',
    'console.error(error.message); console.warn(String(error)); console.info(`${error}`); logger.warn(error.toString()); logger.warn("Failed: " + error);',
    'if (error.message === "expected") { throw new Error(String(error)); }',
    'try { throw error; } catch (unexpected) { console.error(unexpected.message); }',
    'Promise.resolve().catch(problem => console.warn(`${problem}`));',
    'return <p>{errorNotice(error, "load the game")}</p>;',
    '}',
  ].join('\n'));
  expect(result.status).toBe(0);
  expect(result.errors).toHaveLength(0);
});
