import { formatDay } from '../utils/dates';
import type { DateSelection } from '../hooks/useDateSelection';
import { Select } from './ui/Input';

export function DateFilter({ selection }: { selection: Pick<DateSelection, 'selected' | 'dates' | 'setSelected'> }) {
  if (selection.dates.length === 0) return null;
  return (
    <label className="flex shrink-0 items-center gap-2 text-[11px] font-medium tracking-wide text-ink-soft">
      Added
      <Select
        value={selection.selected}
        onChange={(event) => selection.setSelected(event.target.value)}
        options={[{ value: 'all', label: 'All dates' }, ...selection.dates.map((date) => ({ value: date, label: formatDay(date) }))]}
        className="h-7 bg-surface text-xs font-normal"
      />
    </label>
  );
}
