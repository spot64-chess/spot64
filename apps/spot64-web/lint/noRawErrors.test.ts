import { mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { spawnSync } from 'node:child_process';
import { expect, it } from 'vitest';

it('fails oxlint when a component passes raw exception text to a player', () => {
  const dir = mkdtempSync(join(process.cwd(), 'src', 'lint-error-test-'));
  try {
    const source = join(dir, 'Offender.tsx');
    writeFileSync(source, `export function Offender({ error }: { error: Error }) { return <p>{error.message}{String(error)}</p>; }`);
    const executable = join(process.cwd(), 'node_modules', '.bin', process.platform === 'win32' ? 'oxlint.CMD' : 'oxlint');
    const result = spawnSync(executable, [source], { encoding: 'utf8', shell: process.platform === 'win32' });
    expect(result.status).toBe(1);
    const output = `${result.stdout}\n${result.stderr}`;
    expect(output.match(/spot64-ui[/(]no-raw-errors\)?/g)).toHaveLength(2);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
