import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}

export function formatStatusLabel(status: string | undefined): string {
  if (!status) return 'PENDING'
  const exactMap: Record<string, string> = {
    passed: 'PASS',
    passed_evaluated_checks: 'PASS (EVALUATED)',
    potential_violation: 'POTENTIAL NON-COMPLIANCE',
    inspector_confirmed_violation: 'CONFIRMED ISSUE',
    missing_evidence: 'NEEDS VERIFICATION',
    unreadable_information: 'NEEDS VERIFICATION',
    manual_review_required: 'HUMAN REVIEW REQUIRED',
    review_pending: 'PENDING REVIEW',
    not_applicable: 'NOT APPLICABLE',
    not_evaluated: 'MEASUREMENT REQUIRED',
    measurement_required: 'MEASUREMENT REQUIRED',
    processing: 'PROCESSING',
    queued: 'PROCESSING',
    completed: 'COMPLETED',
  }
  if (exactMap[status]) return exactMap[status]
  return status.replace(/_/g, ' ').toUpperCase()
}

export function statusColorClasses(status: string | undefined): string {
  switch (status) {
    case 'passed':
    case 'passed_evaluated_checks':
    case 'completed':
      return 'bg-emerald-500/10 text-emerald-400 border-emerald-500/25'
    case 'potential_violation':
    case 'inspector_confirmed_violation':
      return 'bg-rose-500/10 text-rose-400 border-rose-500/25'
    case 'missing_evidence':
    case 'unreadable_information':
    case 'manual_review_required':
    case 'review_pending':
    case 'not_evaluated':
    case 'measurement_required':
      return 'bg-amber-500/10 text-amber-400 border-amber-500/25'
    case 'processing':
    case 'queued':
      return 'bg-sky-500/10 text-sky-400 border-sky-500/25'
    case 'not_applicable':
    default:
      return 'bg-slate-500/10 text-slate-400 border-slate-500/25'
  }
}
