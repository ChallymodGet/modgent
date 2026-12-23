import type { TaskProgress } from '../../utils/tasks';
import { Card, Dot, SweepBar, type DotTone } from './Surface';

// "Job APIs" is the watched company boards and public feeds (src/api/discovery.py).
const BOARDS = ['LinkedIn', 'Indeed', 'Wellfound', 'Job APIs'] as const;

export const SCAN_FALLBACK = 'Searching in the background';

/** What to print beside a board, given its state and the run's phase. */
export function boardLabel(state: string, phase: string | undefined, count: number | undefined): string {
  if (state === 'failed') return 'Failed';
  if (phase === 'preparing') return 'Waiting';
  if (phase === 'scoring') return 'Done';
  switch (state) {
    case 'check':
      return 'Needs you';
    case 'opening':
      return 'Opening';
    case 'reading':
      return count ? String(count) : 'Reading';
    case 'done':
      return count != null ? String(count) : 'Done';
    default:
      return 'Queued';
  }
}

export function boardTone(state: string, phase: string | undefined): DotTone {
  if (state === 'failed') return 'danger';
  if (state === 'done' || phase === 'scoring') return 'success';
  if (state === 'check') return 'warning';
  if (state === 'reading' || state === 'opening') return 'accent';
  return 'muted';
}

export function DiscoveryScan({ progress, fallback }: { progress: TaskProgress | null; fallback?: string | null }) {
  const phase = progress?.phase;
  const boards = progress?.boards ?? {};
  const counts = progress?.counts ?? {};

  return (
    <Card className="overflow-hidden">
      <SweepBar className="h-1" barClassName="w-1/3 bg-accent/80" duration="2.2s" />

      <div className="space-y-4 px-4 py-4">
        <div className="flex items-end justify-between gap-3">
          <div>
            <p className="text-[11px] font-medium tracking-wide text-ink-faint">Background search</p>
            <p className="mt-1 text-sm font-medium tracking-tight text-ink">{progress?.message || fallback || SCAN_FALLBACK}</p>
          </div>
          <p className="font-mono text-2xl tabular-nums leading-none text-ink">{progress?.found ?? 0}</p>
        </div>

        <div className="flex h-8 items-end gap-1" aria-hidden="true">
          {Array.from({ length: 18 }, (_, index) => (
            <span
              key={index}
              className="w-1 flex-1 origin-bottom rounded-full bg-accent/70"
              style={{
                height: `${30 + ((index * 17) % 70)}%`,
                animation: 'signal-bar 1.4s ease-in-out infinite',
                animationDelay: `${index * 70}ms`,
              }}
            />
          ))}
        </div>

        <ul className="space-y-2">
          {BOARDS.map((board) => {
            const state = boards[board] || 'waiting';
            return (
              <li key={board} className="flex items-center justify-between text-xs">
                <span className="flex items-center gap-2 text-ink">
                  <Dot tone={boardTone(state, phase)} />
                  {board}
                </span>
                <span className="font-mono tabular-nums text-ink-faint">{boardLabel(state, phase, counts[board])}</span>
              </li>
            );
          })}
        </ul>
        <p className="text-[11px] leading-relaxed text-ink-faint">
          LinkedIn stays in the background. Indeed opens a window only when the site asks for a human check.
        </p>
      </div>
    </Card>
  );
}
