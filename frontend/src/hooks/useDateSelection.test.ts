import { describe, expect, it } from 'vitest';
import { act, renderHook } from '@testing-library/react';
import { useDateSelection } from './useDateSelection';

type Row = { id: string; at?: string };
const rows: Row[] = [
  { id: 'a', at: '2026-01-02T10:00:00' },
  { id: 'b', at: '2026-01-03T10:00:00' },
  { id: 'c' },
];

describe('useDateSelection', () => {
  it('starts on all dates and lists the days present', () => {
    const { result } = renderHook(() => useDateSelection(rows, (row) => row.at));
    expect(result.current.selected).toBe('all');
    expect(result.current.dates).toEqual(['2026-01-03', '2026-01-02']);
    expect(result.current.visible).toHaveLength(3);
  });

  it('filters to the chosen day', () => {
    const { result } = renderHook(() => useDateSelection(rows, (row) => row.at));
    act(() => result.current.setSelected('2026-01-02'));
    expect(result.current.visible.map((row) => row.id)).toEqual(['a']);
  });

  it('falls back to all dates when the chosen day disappears', () => {
    const { result, rerender } = renderHook(({ items }) => useDateSelection(items, (row) => row.at), { initialProps: { items: rows } });
    act(() => result.current.setSelected('2026-01-02'));
    rerender({ items: rows.filter((row) => row.id !== 'a') });
    expect(result.current.selected).toBe('all');
    expect(result.current.visible).toHaveLength(2);
  });
});
