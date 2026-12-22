import { Moon, Sun } from 'lucide-react';
import { cn } from '../utils/cn';
import type { Theme } from '../hooks/useTheme';
import { IconButton } from './ui/Button';

interface ThemeControlProps {
  theme: Theme;
  onChange: (theme: Theme) => void;
  className?: string;
}

/** One icon button for narrow headers, where the two-option switch doesn't fit. */
export function ThemeToggle({ theme, onChange, className }: ThemeControlProps) {
  const next = theme === 'dark' ? 'light' : 'dark';
  return (
    <IconButton label={`Switch to ${next} theme`} onClick={() => onChange(next)} className={cn('text-ink-soft', className)}>
      {theme === 'dark' ? <Sun size={16} strokeWidth={1.75} /> : <Moon size={16} strokeWidth={1.75} />}
    </IconButton>
  );
}

export function ThemeSwitch({ theme, onChange, className }: ThemeControlProps) {
  return (
    <div className={cn('grid grid-cols-2 rounded-lg bg-surface-muted p-0.5 text-xs', className)} role="group" aria-label="Color theme">
      {(['light', 'dark'] as const).map((option) => (
        <button
          key={option}
          type="button"
          onClick={() => onChange(option)}
          aria-pressed={theme === option}
          className={cn(
            'h-7 rounded-md px-2.5 capitalize transition-colors',
            theme === option ? 'bg-surface font-medium text-ink shadow-card' : 'text-ink-soft hover:text-ink'
          )}
        >
          {option}
        </button>
      ))}
    </div>
  );
}
