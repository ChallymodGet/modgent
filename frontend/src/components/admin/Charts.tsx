import { useState, type ReactNode } from 'react';
import { cn } from '../../utils/cn';
import { Card } from '../ui/Surface';

/** A headline number with a label and an optional line of context under it. */
export function StatTile({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <Card className="p-4">
      <p className="text-xs text-ink-soft">{label}</p>
      <p className="mt-1 text-2xl font-semibold tabular-nums tracking-tight text-ink">{value}</p>
      {hint && <p className="mt-0.5 text-[11px] leading-snug text-ink-faint">{hint}</p>}
    </Card>
  );
}

/** A Card with a heading, for one chart or table. */
export function Panel({ title, description, children, className }: { title: string; description?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <Card className={cn('p-4 sm:p-5', className)}>
      <h4 className="text-sm font-medium text-ink">{title}</h4>
      {description && <p className="mt-0.5 text-xs leading-relaxed text-ink-soft">{description}</p>}
      <div className="mt-4">{children}</div>
    </Card>
  );
}

function shortDay(iso: string) {
  return new Date(`${iso}T00:00:00Z`).toLocaleDateString(undefined, { day: 'numeric', month: 'short', timeZone: 'UTC' });
}

/** The same numbers as a chart, as a table, for screen readers and exact values. */
function TableView({ rows, valueLabel }: { rows: Array<[string, ReactNode]>; valueLabel: string }) {
  return (
    <details className="mt-3 text-xs text-ink-soft">
      <summary className="cursor-pointer select-none text-ink-faint hover:text-ink">Show as a table</summary>
      <div className="mt-2 max-h-56 overflow-y-auto">
        <table className="w-full text-left">
          <thead>
            <tr className="text-ink-faint">
              <th className="py-1 font-normal">Day</th>
              <th className="py-1 text-right font-normal">{valueLabel}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map(([label, value]) => (
              <tr key={label} className="border-t border-line">
                <td className="py-1">{label}</td>
                <td className="py-1 text-right tabular-nums text-ink">{value}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export interface DailyPoint {
  date: string;
  value: number;
  /** An extra line in the tooltip, such as "2 failed". */
  note?: string;
}

/**
 * One value per day as columns: a single series in the accent color, with a
 * recessive grid, the peak labelled on the axis, and a tooltip on hover or focus.
 */
export function DailyBars({ points, valueLabel }: { points: DailyPoint[]; valueLabel: string }) {
  const [hover, setHover] = useState<number | null>(null);
  const max = Math.max(1, ...points.map((point) => point.value));
  const total = points.reduce((sum, point) => sum + point.value, 0);
  const active = hover !== null ? points[hover] : null;
  const ticks = [points[0], points[Math.floor(points.length / 2)], points[points.length - 1]].filter(Boolean);

  return (
    <div>
      <div className="mb-2 flex items-baseline justify-between gap-2">
        <p className="text-xl font-semibold tabular-nums text-ink">
          {total}
          <span className="ml-1.5 text-xs font-normal text-ink-faint">in total</span>
        </p>
        <p className="h-4 text-xs tabular-nums text-ink-soft" aria-live="polite">
          {active && (
            <>
              {shortDay(active.date)}: <span className="font-medium text-ink">{active.value}</span> {valueLabel.toLowerCase()}
              {active.note && <span className="text-ink-faint"> · {active.note}</span>}
            </>
          )}
        </p>
      </div>

      <div className="relative h-32" onMouseLeave={() => setHover(null)}>
        {/* Grid: the baseline, the middle and the peak. */}
        {[0, 0.5, 1].map((at) => (
          <div key={at} className={cn('pointer-events-none absolute inset-x-0 border-t', at === 0 ? 'border-line' : 'border-dashed border-line/60')} style={{ bottom: `${at * 100}%` }} />
        ))}
        <span className="pointer-events-none absolute -top-1.5 right-0 bg-surface pl-1 text-[10px] tabular-nums text-ink-faint">{max}</span>

        <div className="absolute inset-0 flex items-end gap-[2px] pr-6">
          {points.map((point, index) => (
            <div
              key={point.date}
              role="img"
              tabIndex={0}
              aria-label={`${shortDay(point.date)}: ${point.value} ${valueLabel.toLowerCase()}${point.note ? `, ${point.note}` : ''}`}
              onMouseEnter={() => setHover(index)}
              onFocus={() => setHover(index)}
              onBlur={() => setHover(null)}
              className="flex h-full min-w-0 flex-1 items-end outline-none"
            >
              <div
                className={cn('w-full rounded-t-[4px] transition-colors', hover === index ? 'bg-accent-hover' : 'bg-accent', point.value === 0 && 'bg-transparent')}
                style={{ height: `${(point.value / max) * 100}%`, minHeight: point.value ? 2 : 0 }}
              />
            </div>
          ))}
        </div>
      </div>

      <div className="mt-1.5 flex justify-between pr-6 text-[10px] text-ink-faint">
        {ticks.map((point) => (
          <span key={point.date}>{shortDay(point.date)}</span>
        ))}
      </div>

      <TableView rows={points.map((point) => [shortDay(point.date), point.note ? `${point.value} (${point.note})` : point.value])} valueLabel={valueLabel} />
    </div>
  );
}

/** Labelled horizontal bars, longest = the largest value. Every bar carries its number. */
export function HBars({ rows, format = String }: { rows: Array<{ label: string; count: number }>; format?: (count: number, index: number) => string }) {
  const max = Math.max(1, ...rows.map((row) => row.count));
  return (
    <ul className="space-y-2.5">
      {rows.map((row, index) => (
        <li key={row.label} className="grid grid-cols-[minmax(0,10rem)_1fr_auto] items-center gap-3 text-xs">
          <span className="truncate text-ink-soft" title={row.label}>
            {row.label}
          </span>
          <span className="h-2.5 overflow-hidden rounded-full bg-surface-muted">
            <span className="block h-full rounded-full bg-accent" style={{ width: `${(row.count / max) * 100}%` }} />
          </span>
          <span className="min-w-[3.5rem] text-right tabular-nums text-ink">{format(row.count, index)}</span>
        </li>
      ))}
    </ul>
  );
}
