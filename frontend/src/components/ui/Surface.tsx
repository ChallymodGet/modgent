import React from 'react';
import { cn } from '../../utils/cn';

/** The rounded, bordered panel every section sits in. */
export function Card({ className, ...rest }: React.HTMLAttributes<HTMLElement>) {
  return <section className={cn('rounded-2xl border border-line bg-surface shadow-card', className)} {...rest} />;
}

/** A padded Card with a heading, for form groups. */
export function FormCard({ title, description, icon, children }: { title: string; description?: React.ReactNode; icon?: React.ReactNode; children: React.ReactNode }) {
  return (
    <Card className="space-y-4 p-4 sm:p-5">
      <div>
        <h4 className="flex items-center gap-2 text-sm font-medium text-ink">
          {icon}
          {title}
        </h4>
        {description && <p className="mt-0.5 text-xs leading-relaxed text-ink-soft">{description}</p>}
      </div>
      {children}
    </Card>
  );
}

/** Title + subtitle on the left, a control (usually a date filter) on the right. */
export function SectionHeader({ title, description, action }: { title: string; description?: React.ReactNode; action?: React.ReactNode }) {
  return (
    <div className="mb-3 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h3 className="text-sm font-medium tracking-tight text-ink">{title}</h3>
        {description && <p className="mt-0.5 max-w-[62ch] text-xs leading-relaxed text-ink-soft">{description}</p>}
      </div>
      {action}
    </div>
  );
}

/** A dashed placeholder box for a whole section, or a quiet line inside a Card. */
export function EmptyState({ message, inline = false }: { message: string; inline?: boolean }) {
  if (inline) return <p className="py-10 text-center text-xs text-ink-faint">{message}</p>;
  return (
    <div className="rounded-2xl border border-dashed border-line px-6 py-16 text-center text-sm text-ink-soft">{message}</div>
  );
}

export function LoadingState() {
  return (
    <div className="mx-auto max-w-6xl space-y-3">
      {[0, 1, 2].map((row) => (
        <div key={row} className="h-16 animate-pulse rounded-2xl bg-surface-muted" />
      ))}
    </div>
  );
}

export const NO_MATCHES_ON_DATE = 'Nothing was added on that date.';

/**
 * Picks the empty message for a filtered list: nothing at all, nothing on the
 * chosen date, or null when there is something to show.
 */
export function emptyMessage(total: number, visible: number, whenNone: string): string | null {
  if (total === 0) return whenNone;
  if (visible === 0) return NO_MATCHES_ON_DATE;
  return null;
}

const dotTones = {
  accent: 'bg-accent',
  success: 'bg-success',
  warning: 'bg-warning',
  danger: 'bg-danger',
  muted: 'bg-line',
} as const;

export type DotTone = keyof typeof dotTones;

export function Dot({ tone, className, label }: { tone: DotTone; className?: string; label?: string }) {
  return <span className={cn('h-1.5 w-1.5 shrink-0 rounded-full', dotTones[tone], className)} aria-label={label} aria-hidden={label ? undefined : true} />;
}

/** The indeterminate sweep used while discovery runs. */
export function SweepBar({ className, barClassName, duration = '1.8s' }: { className?: string; barClassName?: string; duration?: string }) {
  return (
    <span className={cn('relative block overflow-hidden bg-surface-muted', className)}>
      <span className={cn('absolute inset-y-0 bg-accent', barClassName)} style={{ animation: `scan-sweep ${duration} cubic-bezier(0.4, 0, 0.2, 1) infinite` }} />
    </span>
  );
}
