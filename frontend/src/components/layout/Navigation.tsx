import { LayoutDashboard, Briefcase, User, Terminal, ShieldCheck } from 'lucide-react';
import { cn } from '../../utils/cn';
import { Dot } from '../ui/Surface';

export const TABS = [
  { id: 'dashboard', label: 'Command Center', short: 'Command', title: 'Command center', Icon: LayoutDashboard },
  { id: 'jobs', label: 'The Hunt', short: 'Hunt', title: 'The hunt', Icon: Briefcase },
  { id: 'profile', label: 'The Lab', short: 'Lab', title: 'The lab', Icon: User },
  { id: 'logs', label: 'The Ledger', short: 'Ledger', title: 'The ledger', Icon: Terminal },
  { id: 'admin', label: 'Admin', short: 'Admin', title: 'Admin', Icon: ShieldCheck },
] as const;

export type TabId = (typeof TABS)[number]['id'];

/** The tabs this person sees: Admin only for admins. */
export function visibleTabs(admin: boolean) {
  return TABS.filter((tab) => admin || tab.id !== 'admin');
}

interface NavProps {
  active: TabId;
  onChange: (tab: TabId) => void;
  working: boolean;
  admin?: boolean;
}

function Logo() {
  return (
    <>
      <img src="/Logos/Primary%20logo.svg" alt="ModGent, your AI career agent" className="h-auto w-full dark:hidden" />
      <img src="/Logos/Dark-background%20logo.svg" alt="ModGent, your AI career agent" className="hidden h-auto w-full dark:block" />
    </>
  );
}

/** Tablet and desktop. */
export function Sidebar({ active, onChange, working, admin = false }: NavProps) {
  return (
    <aside className="hidden w-[248px] shrink-0 flex-col border-r border-line bg-surface md:flex">
      <div className="px-4 pb-4 pt-5">
        <Logo />
      </div>

      <nav className="flex-1 space-y-0.5 px-3">
        {visibleTabs(admin).map(({ id, label, Icon }) => (
          <button
            key={id}
            type="button"
            onClick={() => onChange(id)}
            aria-current={active === id ? 'page' : undefined}
            className={cn(
              'flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm transition-colors',
              active === id ? 'bg-accent/10 font-semibold text-accent dark:text-accent-soft' : 'text-ink-soft hover:bg-surface-muted hover:text-ink'
            )}
          >
            <Icon size={16} strokeWidth={1.75} />
            {label}
          </button>
        ))}
      </nav>

      <div className="flex items-center justify-between border-t border-line px-4 py-4">
        <span className="text-[11px] text-ink-faint">Agent</span>
        <span className="inline-flex items-center gap-1.5 text-[11px] text-ink-soft">
          <Dot tone={working ? 'accent' : 'success'} />
          {working ? 'Working' : 'Idle'}
        </span>
      </div>
    </aside>
  );
}

/** Phones only. Sits in the main column's flow (not fixed), so content never hides behind it. */
export function BottomNav({ active, onChange, working, admin = false }: NavProps) {
  const tabs = visibleTabs(admin);
  return (
    <nav aria-label="Sections" style={{ gridTemplateColumns: `repeat(${tabs.length}, minmax(0, 1fr))` }} className="grid border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] md:hidden">
      {tabs.map(({ id, short, Icon }) => (
        <button
          key={id}
          type="button"
          onClick={() => onChange(id)}
          aria-current={active === id ? 'page' : undefined}
          className={cn(
            'relative flex h-14 flex-col items-center justify-center gap-1 text-[11px] transition-colors active:bg-surface-muted',
            active === id ? 'font-semibold text-accent dark:text-accent-soft' : 'text-ink-soft'
          )}
        >
          <Icon size={18} strokeWidth={1.75} />
          {short}
          {id === 'logs' && working && <Dot tone="accent" label="Agent working" className="absolute right-[calc(50%-14px)] top-2.5" />}
        </button>
      ))}
    </nav>
  );
}
