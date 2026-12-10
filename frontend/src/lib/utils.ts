import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatStatusLabel(status: string | undefined): string {
  if (!status) return 'Pending'
  return status.replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
}

export function statusColorClasses(status: string | undefined): string {
  switch (status) {
    case 'passed':
    case 'passed_evaluated_checks':
    case 'completed':
      return 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
    case 'potential_violation':
    case 'inspector_confirmed_violation':
      return 'bg-rose-500/15 text-rose-400 border-rose-500/30'
    case 'missing_evidence':
    case 'unreadable_information':
    case 'manual_review_required':
    case 'review_pending':
      return 'bg-amber-500/15 text-amber-400 border-amber-500/30'
    case 'not_applicable':
    default:
      return 'bg-slate-500/15 text-slate-400 border-slate-500/30'
  }
}
