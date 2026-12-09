'use client';

import Link from 'next/link';
import { ExternalLink } from 'lucide-react';
import { StatusBadge } from '@/components/ui/StatusBadge';
import type { SimulationJob } from '@/types/agrinexus';

interface Props {
  jobs: SimulationJob[];
  selectedJobId: string;
  onSelect: (jobId: string) => void;
}

export function JobContextBar({ jobs, selectedJobId, onSelect }: Props) {
  const selected = jobs.find((j) => j.id === selectedJobId) || jobs[0] || null;
  if (!selected) return null;

  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <StatusBadge status={selected.status} />
      <select
        aria-label="Select simulation job"
        value={selected.id}
        onChange={(e) => onSelect(e.target.value)}
        className="rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs max-w-xs"
      >
        {jobs.map((j) => (
          <option key={j.id} value={j.id}>
            {j.name} ({j.status})
          </option>
        ))}
      </select>
      <Link
        href={`/jobs/${selected.id}`}
        className="inline-flex items-center gap-1 rounded border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5 text-xs hover:bg-[var(--surface-muted)]"
        title="Open job cockpit & full report"
      >
        <span>Job Cockpit</span>
        <ExternalLink className="h-3 w-3" />
      </Link>
    </div>
  );
}
