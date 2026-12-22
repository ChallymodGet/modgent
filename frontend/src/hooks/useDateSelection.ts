import { useState } from 'react';
import { dayKey, uniqueDays } from '../utils/dates';

/**
 * "Added on" filter state for a list: the days present in it, the chosen one,
 * and the filtered items. Falls back to "all" if the chosen day disappears.
 */
export function useDateSelection<T>(items: T[], getDate: (item: T) => string | null | undefined) {
  const [selected, setSelected] = useState('all');
  const dates = uniqueDays(items.map(getDate));
  const active = dates.includes(selected) ? selected : 'all';
  const visible = active === 'all' ? items : items.filter((item) => dayKey(getDate(item)) === active);
  return { selected: active, dates, setSelected, visible };
}

export type DateSelection = ReturnType<typeof useDateSelection>;
