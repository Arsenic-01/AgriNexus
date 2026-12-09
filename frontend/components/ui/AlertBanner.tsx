'use client';

import { AlertTriangle, CheckCircle2, Info } from 'lucide-react';

interface Props {
  variant?: 'error' | 'success' | 'warning' | 'info';
  children: React.ReactNode;
  className?: string;
}

const VARIANT_CLASSES: Record<NonNullable<Props['variant']>, string> = {
  error: 'border-red-400/80 bg-red-50 dark:bg-red-950/30 text-red-700 dark:text-red-300',
  success: 'border-agri-500/80 bg-agri-50 dark:bg-agri-900/30 text-agri-800 dark:text-agri-200',
  warning: 'border-amber-400/80 bg-amber-50 dark:bg-amber-950/30 text-amber-800 dark:text-amber-200',
  info: 'border-sky-400/80 bg-sky-50 dark:bg-sky-950/30 text-sky-800 dark:text-sky-200',
};

export function AlertBanner({ variant = 'info', children, className = '' }: Props) {
  const Icon =
    variant === 'success'
      ? CheckCircle2
      : variant === 'info'
      ? Info
      : AlertTriangle;

  return (
    <div
      role={variant === 'error' ? 'alert' : 'status'}
      className={`flex items-start gap-2 rounded-md border px-3 py-2 text-xs ${VARIANT_CLASSES[variant]} ${className}`}
    >
      <Icon className="h-4 w-4 shrink-0 mt-0.5" />
      <div className="min-w-0 flex-1">{children}</div>
    </div>
  );
}
