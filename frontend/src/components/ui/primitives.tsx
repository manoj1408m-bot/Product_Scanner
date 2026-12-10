import React from 'react'
import { cva, type VariantProps } from 'class-variance-authority'
import { cn, formatStatusLabel, statusColorClasses } from '@/lib/utils'

const buttonVariants = cva(
  'inline-flex items-center justify-center gap-2 rounded-lg text-sm font-medium transition-all focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-sky-400 disabled:pointer-events-none disabled:opacity-50 cursor-pointer',
  {
    variants: {
      variant: {
        primary: 'bg-sky-500 text-slate-950 hover:bg-sky-400 shadow-sm shadow-sky-500/20',
        secondary: 'bg-indigo-500/20 text-indigo-300 border border-indigo-500/30 hover:bg-indigo-500/30',
        outline: 'border border-[var(--border-subtle)] bg-transparent hover:bg-slate-800/40 text-[var(--text-primary)]',
        ghost: 'bg-transparent hover:bg-slate-800/40 text-[var(--text-secondary)] hover:text-[var(--text-primary)]',
        danger: 'bg-rose-500/15 text-rose-400 border border-rose-500/30 hover:bg-rose-500/25',
      },
      size: {
        sm: 'h-8 px-3 text-xs',
        md: 'h-10 px-4',
        lg: 'h-11 px-6 text-base',
      },
    },
    defaultVariants: {
      variant: 'primary',
      size: 'md',
    },
  },
)

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>,
    VariantProps<typeof buttonVariants> {}

export const Button: React.FC<ButtonProps> = ({ className, variant, size, ...props }) => (
  <button className={cn(buttonVariants({ variant, size }), className)} {...props} />
)

export const Card: React.FC<React.HTMLAttributes<HTMLDivElement>> = ({ className, ...props }) => (
  <div className={cn('card-surface rounded-xl p-5 shadow-sm', className)} {...props} />
)

export const Badge: React.FC<React.HTMLAttributes<HTMLSpanElement> & { tone?: 'info' | 'success' | 'warning' | 'danger' | 'neutral' }> = ({
  className,
  tone = 'neutral',
  ...props
}) => {
  const tones = {
    info: 'bg-sky-500/15 text-sky-400 border-sky-500/30',
    success: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    warning: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
    danger: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
    neutral: 'bg-slate-500/15 text-slate-300 border-slate-500/30',
  }
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium',
        tones[tone],
        className,
      )}
      {...props}
    />
  )
}

export const StatusBadge: React.FC<{ status?: string; className?: string }> = ({ status, className }) => (
  <span
    className={cn(
      'inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium',
      statusColorClasses(status),
      className,
    )}
  >
    {formatStatusLabel(status)}
  </span>
)

export const Input: React.FC<React.InputHTMLAttributes<HTMLInputElement>> = ({ className, ...props }) => (
  <input
    className={cn(
      'w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] px-3 py-2 text-sm text-[var(--text-primary)] placeholder:text-[var(--text-secondary)] focus:border-sky-400 focus:outline-none',
      className,
    )}
    {...props}
  />
)

export const Select: React.FC<React.SelectHTMLAttributes<HTMLSelectElement>> = ({ className, ...props }) => (
  <select
    className={cn(
      'w-full rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-secondary)] px-3 py-2 text-sm text-[var(--text-primary)] focus:border-sky-400 focus:outline-none',
      className,
    )}
    {...props}
  />
)

export const Skeleton: React.FC<{ className?: string }> = ({ className }) => (
  <div className={cn('animate-pulse rounded-lg bg-slate-700/30', className)} />
)

export const EmptyState: React.FC<{
  icon?: React.ReactNode
  title: string
  description: string
  action?: React.ReactNode
}> = ({ icon, title, description, action }) => (
  <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-[var(--border-subtle)] p-10 text-center">
    {icon && <div className="mb-3 rounded-full bg-sky-500/10 p-3 text-sky-400">{icon}</div>}
    <h3 className="font-display text-base font-semibold text-[var(--text-primary)]">{title}</h3>
    <p className="mt-1 max-w-md text-sm text-[var(--text-secondary)]">{description}</p>
    {action && <div className="mt-4">{action}</div>}
  </div>
)
