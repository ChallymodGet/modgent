import { describe, expect, it } from 'vitest';
import { render, screen } from '@testing-library/react';
import { boardLabel, boardTone, DiscoveryScan } from './DiscoveryScan';

describe('board status', () => {
  it.each([
    ['failed', 'scoring', undefined, 'Failed', 'danger'],
    ['reading', 'preparing', undefined, 'Waiting', 'accent'],
    ['reading', 'scoring', 4, 'Done', 'success'],
    ['check', 'searching', undefined, 'Needs you', 'warning'],
    ['reading', 'searching', 0, 'Reading', 'accent'],
    ['reading', 'searching', 6, '6', 'accent'],
    ['done', 'searching', 0, '0', 'success'],
    ['waiting', 'searching', undefined, 'Queued', 'muted'],
  ] as const)('%s during %s (count %p) → %s', (state, phase, count, label, tone) => {
    expect(boardLabel(state, phase, count)).toBe(label);
    expect(boardTone(state, phase)).toBe(tone);
  });
});

it('shows the latest message and count, falling back when there is no progress yet', () => {
  const { rerender } = render(<DiscoveryScan progress={null} fallback={null} />);
  expect(screen.getByText('Searching in the background')).toBeInTheDocument();

  rerender(<DiscoveryScan progress={{ message: 'Reading Indeed', found: 12, boards: { Indeed: 'reading' }, counts: { Indeed: 5 } }} />);
  expect(screen.getByText('Reading Indeed')).toBeInTheDocument();
  expect(screen.getByText('12')).toBeInTheDocument();
  expect(screen.getByText('5')).toBeInTheDocument();
});
