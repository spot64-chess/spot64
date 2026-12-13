/// <reference types="node" />
import { readFileSync } from 'node:fs';
import { join } from 'node:path';
import openapiTS, { astToString, COMMENT_HEADER } from 'openapi-typescript';
import { expect, it } from 'vitest';

const api = join(__dirname);

it('generated client types match the committed server schema', async () => {
  // The same generation as `pnpm run gen:api`, without writing the file.
  const schema: unknown = JSON.parse(readFileSync(join(api, 'openapi.json'), 'utf8'));
  const expected = COMMENT_HEADER + astToString(await openapiTS(schema as Parameters<typeof openapiTS>[0], { defaultNonNullable: false, silent: true }));
  const committed = readFileSync(join(api, 'schema.gen.ts'), 'utf8');
  expect(committed === expected, 'schema.gen.ts is stale: run `pnpm run gen:api` in apps/spot64-web').toBe(true);
}, 30_000);
