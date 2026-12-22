import React from 'react';
import { cn } from '../../utils/cn';

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger';
export type ButtonSize = 'sm' | 'md' | 'lg';

const variants: Record<ButtonVariant, string> = {
  primary: 'bg-accent text-accent-ink hover:bg-accent-hover',
  secondary: 'bg-surface-muted text-ink hover:bg-line',
  ghost: 'bg-transparent text-ink-soft hover:bg-surface-muted hover:text-ink',
  danger: 'bg-danger text-accent-ink hover:opacity-90',
};

const sizes: Record<ButtonSize, string> = {
  sm: 'px-2.5 py-1 text-xs h-7',
  md: 'px-3.5 py-2 text-sm h-9',
  lg: 'px-5 py-2.5 text-sm h-11',
};

/** Button styling, for elements that must look like a button but aren't one (a file-picker label). */
export function buttonClasses(variant: ButtonVariant = 'primary', size: ButtonSize = 'md', className?: string) {
  return cn(
    'inline-flex items-center justify-center gap-2 rounded-lg font-medium tracking-tight transition-transform duration-150 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent focus-visible:ring-offset-2 focus-visible:ring-offset-canvas disabled:opacity-50 disabled:cursor-not-allowed active:scale-[0.98]',
    variants[variant],
    sizes[size],
    className
  );
}

export function Spinner() {
  return <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-current/30 border-t-current" />;
}

interface ButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant;
  size?: ButtonSize;
  isLoading?: boolean;
}

export const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = 'primary', size = 'md', isLoading = false, disabled, type = 'button', children, ...rest }, ref) => (
    <button
      ref={ref}
      type={type}
      disabled={isLoading || disabled}
      className={buttonClasses(variant, size, className)}
      {...rest}
    >
      {isLoading && <Spinner />}
      {children}
    </button>
  )
);

Button.displayName = 'Button';

/** Square, icon-only. `compact` shrinks it on desktop where pointers are precise. */
export function iconButtonClasses({ compact = false, className }: { compact?: boolean; className?: string } = {}) {
  return cn(
    'inline-flex h-9 w-9 items-center justify-center rounded-lg text-ink-faint transition-colors hover:bg-surface-muted hover:text-ink active:bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent',
    compact && 'lg:h-7 lg:w-7',
    className
  );
}

interface IconButtonProps extends React.ButtonHTMLAttributes<HTMLButtonElement> {
  label: string;
  compact?: boolean;
}

export const IconButton = React.forwardRef<HTMLButtonElement, IconButtonProps>(
  ({ label, compact, className, type = 'button', children, ...rest }, ref) => (
    <button ref={ref} type={type} aria-label={label} title={label} className={iconButtonClasses({ compact, className })} {...rest}>
      {children}
    </button>
  )
);

IconButton.displayName = 'IconButton';
