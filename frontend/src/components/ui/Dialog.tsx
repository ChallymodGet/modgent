import { useEffect, useId } from 'react';
import { X } from 'lucide-react';
import { Button } from './Button';

interface DialogProps {
  title: string;
  description?: React.ReactNode;
  onClose: () => void;
  closeLabel?: string;
  /** Buttons along the bottom edge. */
  footer?: React.ReactNode;
  children: React.ReactNode;
}

/** A modal window: full screen on phones, a centred dialog from sm up. Escape closes it. */
export function Dialog({ title, description, onClose, closeLabel = 'Close', footer, children }: DialogProps) {
  const titleId = useId();

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    // dvh tracks the phone's browser bars and keyboard.
    <div className="fixed inset-0 z-40 flex items-center justify-center bg-ink/40 backdrop-blur-[2px] sm:p-4">
      <div role="dialog" aria-modal="true" aria-labelledby={titleId} className="flex h-dvh w-full max-w-4xl flex-col overflow-hidden border-line bg-surface shadow-card sm:h-auto sm:max-h-[82dvh] sm:rounded-2xl sm:border">
        <div className="flex items-start justify-between gap-3 border-b border-line px-4 pb-4 pt-[calc(1rem+env(safe-area-inset-top,0px))] sm:items-center sm:px-5 sm:pt-4">
          <div>
            <h2 id={titleId} className="text-sm font-medium tracking-tight text-ink">{title}</h2>
            {description && <p className="mt-0.5 text-xs text-ink-soft">{description}</p>}
          </div>
          <Button variant="ghost" size="sm" onClick={onClose} aria-label={closeLabel} className="shrink-0 max-sm:h-9 max-sm:w-9">
            <X size={16} strokeWidth={1.75} />
          </Button>
        </div>

        <div className="flex-1 space-y-6 overflow-y-auto overscroll-contain px-4 py-4 sm:px-5 sm:py-5">{children}</div>

        {footer && (
          <div className="flex justify-end gap-2 border-t border-line bg-surface-muted/60 px-4 pb-[calc(0.75rem+env(safe-area-inset-bottom,0px))] pt-3 sm:px-5 sm:pb-3">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}

/** A small captioned box inside a dialog. */
export function Panel({ caption, muted = false, children }: { caption: string; muted?: boolean; children: React.ReactNode }) {
  return (
    <div className={muted ? 'rounded-xl bg-surface-muted p-3' : 'rounded-xl border border-line bg-canvas p-3'}>
      <span className="mb-2 block text-[11px] font-medium text-ink-faint">{caption}</span>
      {children}
    </div>
  );
}
