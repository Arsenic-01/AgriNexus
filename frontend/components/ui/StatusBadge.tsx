'use client';

interface Props {
  status: string;
  className?: string;
}

const STYLE_MAP: Record<string, { pill: string; dot: string }> = {
  Completed: {
    pill: 'bg-agri-100 text-agri-800 dark:bg-agri-900/40 dark:text-agri-200 border-agri-500/30',
    dot: 'bg-agri-600',
  },
  Passed: {
    pill: 'bg-agri-100 text-agri-800 dark:bg-agri-900/40 dark:text-agri-200 border-agri-500/30',
    dot: 'bg-agri-600',
  },
  Valid: {
    pill: 'bg-agri-100 text-agri-800 dark:bg-agri-900/40 dark:text-agri-200 border-agri-500/30',
    dot: 'bg-agri-600',
  },
  Healthy: {
    pill: 'bg-agri-100 text-agri-800 dark:bg-agri-900/40 dark:text-agri-200 border-agri-500/30',
    dot: 'bg-agri-600',
  },
  Resolved: {
    pill: 'bg-agri-100 text-agri-800 dark:bg-agri-900/40 dark:text-agri-200 border-agri-500/30',
    dot: 'bg-agri-600',
  },
  Running: {
    pill: 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-200 border-sky-500/30',
    dot: 'bg-sky-600',
  },
  Irrigating: {
    pill: 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-200 border-sky-500/30',
    dot: 'bg-sky-600',
  },
  Active: {
    pill: 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-200 border-sky-500/30',
    dot: 'bg-sky-600',
  },
  Paused: {
    pill: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200 border-amber-500/30',
    dot: 'bg-amber-600',
  },
  Degraded: {
    pill: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200 border-amber-500/30',
    dot: 'bg-amber-600',
  },
  'Water Required': {
    pill: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200 border-amber-500/30',
    dot: 'bg-amber-600',
  },
  'Completed with Warnings': {
    pill: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200 border-amber-500/30',
    dot: 'bg-amber-600',
  },
  Acknowledged: {
    pill: 'bg-amber-100 text-amber-800 dark:bg-amber-900/40 dark:text-amber-200 border-amber-500/30',
    dot: 'bg-amber-600',
  },
  'Under Verification': {
    pill: 'bg-sky-100 text-sky-800 dark:bg-sky-900/40 dark:text-sky-200 border-sky-500/30',
    dot: 'bg-sky-600',
  },
  Failed: {
    pill: 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200 border-red-500/30',
    dot: 'bg-red-600',
  },
  'Failed Validation': {
    pill: 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200 border-red-500/30',
    dot: 'bg-red-600',
  },
  Invalid: {
    pill: 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200 border-red-500/30',
    dot: 'bg-red-600',
  },
  Critical: {
    pill: 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200 border-red-500/30',
    dot: 'bg-red-600',
  },
  Detected: {
    pill: 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200 border-red-500/30',
    dot: 'bg-red-600',
  },
  Offline: {
    pill: 'bg-red-100 text-red-800 dark:bg-red-900/40 dark:text-red-200 border-red-500/30',
    dot: 'bg-red-600',
  },
};

const DEFAULT_STYLE = {
  pill: 'bg-[var(--surface-muted)] text-[var(--text-muted)] border-[var(--border)]',
  dot: 'bg-slate-400',
};

export function StatusBadge({ status, className = '' }: Props) {
  const style = STYLE_MAP[status] || DEFAULT_STYLE;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap ${style.pill} ${className}`}
    >
      <span className={`h-1.5 w-1.5 rounded-full shrink-0 ${style.dot}`} aria-hidden="true" />
      {status}
    </span>
  );
}
