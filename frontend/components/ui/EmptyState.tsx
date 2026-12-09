'use client';

import Link from 'next/link';
import { FolderOpen } from 'lucide-react';

interface Props {
  title: string;
  description?: string;
  actionLabel?: string;
  actionHref?: string;
}

export function EmptyState({ title, description, actionLabel, actionHref }: Props) {
  return (
    <div className="panel p-8 text-center text-xs space-y-2.5">
      <div className="mx-auto flex h-10 w-10 items-center justify-center rounded-full bg-[var(--surface-muted)] text-[var(--text-muted)]">
        <FolderOpen className="h-5 w-5" />
      </div>
      <div className="text-sm font-semibold">{title}</div>
      {description && <p className="text-[var(--text-muted)] max-w-md mx-auto">{description}</p>}
      {actionLabel && actionHref && (
        <div className="pt-1">
          <Link
            href={actionHref}
            className="inline-flex items-center rounded bg-agri-600 px-3.5 py-1.5 text-xs font-medium text-white hover:bg-agri-700"
          >
            {actionLabel}
          </Link>
        </div>
      )}
    </div>
  );
}
