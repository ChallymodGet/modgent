import { describe, expect, it } from 'vitest';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { apiPaths } from '../vite.config';

// The dev server and the hosted deployment must send the same paths to the API.
describe('API routing', () => {
  it('vite.config.ts and vercel.json forward the same API prefixes', () => {
    // Tests run from frontend/ (npm test); vercel.json is at the repository root.
    const vercel = JSON.parse(readFileSync(resolve(process.cwd(), '..', 'vercel.json'), 'utf8'));
    const hosted = vercel.rewrites
      .filter((rule: { destination: { service?: string } }) => rule.destination.service === 'api')
      .map((rule: { source: string }) => rule.source.replace(/\/?\(\.\*\)$/, ''));
    expect([...hosted].sort()).toEqual([...apiPaths].sort());
  });
});
