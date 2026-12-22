import { describe, expect, it } from 'vitest';
import { dayKey, formatDay, uniqueDays } from './dates';

describe('dates', () => {
  it('turns timestamps into local day keys and ignores junk', () => {
    expect(dayKey('2026-03-05T12:00:00')).toBe('2026-03-05');
    expect(dayKey('nope')).toBe('');
    expect(dayKey(undefined)).toBe('');
  });

  it('formats a plain day without shifting it across time zones', () => {
    expect(formatDay('2026-03-05')).toContain('2026');
    expect(formatDay('2026-03-05')).toMatch(/5/);
    expect(formatDay('')).toBe('');
  });

  it('lists unique days newest first', () => {
    expect(uniqueDays(['2026-01-02T10:00:00', '2026-01-03T09:00:00', '2026-01-02T23:00:00', null])).toEqual([
      '2026-01-03',
      '2026-01-02',
    ]);
  });
});
