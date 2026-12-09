'use client';

import Link from 'next/link';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Copy, Pencil, Plus, Trash2, X } from 'lucide-react';
import { AlertBanner } from '@/components/ui/AlertBanner';
import { EmptyState } from '@/components/ui/EmptyState';
import { StatusBadge } from '@/components/ui/StatusBadge';
import { apiFetch } from '@/lib/api';
import { formatAlgorithm } from '@/lib/formatters';
import { useAuthStore } from '@/stores/authStore';
import type { SimulationJob } from '@/types/agrinexus';

export default function JobsPage() {
  const router = useRouter();
  const qc = useQueryClient();
  const { activeJobId, setActiveJobId } = useAuthStore();

  const [editingId, setEditingId] = useState<string | null>(null);
  const [editName, setEditName] = useState('');
  const [busyId, setBusyId] = useState<string | null>(null);
  const [feedback, setFeedback] = useState('');
  const [error, setError] = useState('');

  const { data: jobs = [], isLoading } = useQuery({
    queryKey: ['jobs'],
    queryFn: () => apiFetch<SimulationJob[]>('/api/jobs'),
  });

  async function handleDuplicate(id: string) {
    setError('');
    setBusyId(id);
    try {
      const dup = await apiFetch<SimulationJob>(`/api/jobs/${id}/duplicate`, { method: 'POST' });
      await qc.invalidateQueries({ queryKey: ['jobs'] });
      setActiveJobId(dup.id);
      router.push(`/jobs/${dup.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to duplicate job');
    } finally {
      setBusyId(null);
    }
  }

  async function handleSaveRename(id: string) {
    const trimmed = editName.trim();
    if (trimmed.length < 2) {
      setError('Job name must be at least 2 characters');
      return;
    }
    setError('');
    setBusyId(id);
    try {
      await apiFetch(`/api/jobs/${id}`, {
        method: 'PATCH',
        body: JSON.stringify({ name: trimmed }),
      });
      setEditingId(null);
      setFeedback('Job updated successfully');
      await qc.invalidateQueries({ queryKey: ['jobs'] });
      await qc.invalidateQueries({ queryKey: ['job', id] });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to update job');
    } finally {
      setBusyId(null);
    }
  }

  async function handleDelete(job: SimulationJob) {
    if (!window.confirm(`Delete simulation job "${job.name}" and its water ledger history?`)) {
      return;
    }
    setError('');
    setBusyId(job.id);
    try {
      await apiFetch(`/api/jobs/${job.id}`, { method: 'DELETE' });
      if (activeJobId === job.id) {
        setActiveJobId(null);
      }
      setFeedback(`Deleted "${job.name}"`);
      await qc.invalidateQueries({ queryKey: ['jobs'] });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete job');
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">Simulation Jobs</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Manage, run, duplicate, and inspect irrigation simulation experiments
          </p>
        </div>
        <Link
          href="/jobs/new"
          className="flex items-center gap-1.5 rounded bg-agri-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-agri-700"
        >
          <Plus className="h-3.5 w-3.5" /> New Simulation Job
        </Link>
      </div>

      {error && <AlertBanner variant="error">{error}</AlertBanner>}
      {feedback && <AlertBanner variant="success">{feedback}</AlertBanner>}

      {isLoading ? (
        <div className="panel p-6 text-xs text-[var(--text-muted)]">Loading simulation jobs...</div>
      ) : jobs.length === 0 ? (
        <EmptyState
          title="No simulation jobs yet"
          description="Create your first multi-field simulation experiment to evaluate sensor reliability, allocations, and water ledger reconciliation."
          actionLabel="New Simulation Job"
          actionHref="/jobs/new"
        />
      ) : (
        <div className="panel p-4 overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                <th className="py-2 pr-3">Job Name</th>
                <th className="py-2 pr-3">Strategy</th>
                <th className="py-2 pr-3">Status</th>
                <th className="py-2 pr-3">Research Outcome</th>
                <th className="py-2 pr-3">Duration / Tick</th>
                <th className="py-2 pr-3">Water Budget</th>
                <th className="py-2 pr-3">Progress</th>
                <th className="py-2">Actions</th>
              </tr>
            </thead>
            <tbody>
              {jobs.map((job) => {
                const isEditing = editingId === job.id;
                const isBusy = busyId === job.id;
                return (
                  <tr key={job.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="py-2.5 pr-3 font-medium">
                      {isEditing ? (
                        <div className="flex items-center gap-1">
                          <input
                            type="text"
                            aria-label="Edit job name"
                            value={editName}
                            onChange={(e) => setEditName(e.target.value)}
                            onKeyDown={(e) => {
                              if (e.key === 'Enter') handleSaveRename(job.id);
                              if (e.key === 'Escape') setEditingId(null);
                            }}
                            className="rounded border border-[var(--border)] bg-[var(--bg)] px-2 py-1 text-xs w-48"
                            autoFocus
                          />
                          <button
                            type="button"
                            disabled={isBusy}
                            onClick={() => handleSaveRename(job.id)}
                            aria-label="Save name"
                            title="Save name"
                            className="rounded bg-agri-600 p-1 text-white hover:bg-agri-700"
                          >
                            <Check className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => setEditingId(null)}
                            aria-label="Cancel rename"
                            title="Cancel rename"
                            className="rounded border border-[var(--border)] p-1 hover:bg-[var(--surface-muted)]"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      ) : (
                        <Link
                          href={`/jobs/${job.id}`}
                          onClick={() => setActiveJobId(job.id)}
                          className="text-agri-600 hover:underline"
                        >
                          {job.name}
                        </Link>
                      )}
                    </td>
                    <td className="py-2.5 pr-3 text-[var(--text-muted)]">{formatAlgorithm(job.algorithm)}</td>
                    <td className="py-2.5 pr-3"><StatusBadge status={job.status} /></td>
                    <td className="py-2.5 pr-3"><StatusBadge status={job.research_outcome} /></td>
                    <td className="py-2.5 pr-3 tabular-nums">{job.duration_days}d ({job.tick_minutes}m)</td>
                    <td className="py-2.5 pr-3 tabular-nums">{job.initial_water_budget_l} L</td>
                    <td className="py-2.5 pr-3 tabular-nums">{job.current_tick}/{job.total_ticks}</td>
                    <td className="py-2.5">
                      <div className="flex items-center gap-1.5">
                        <Link
                          href={`/jobs/${job.id}`}
                          onClick={() => setActiveJobId(job.id)}
                          className="rounded border border-[var(--border)] px-2 py-1 hover:bg-[var(--surface-muted)]"
                        >
                          Open
                        </Link>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => {
                            setEditingId(job.id);
                            setEditName(job.name);
                          }}
                          title="Rename job"
                          className="flex items-center gap-1 rounded border border-[var(--border)] px-2 py-1 hover:bg-[var(--surface-muted)]"
                        >
                          <Pencil className="h-3 w-3" /> Edit
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleDuplicate(job.id)}
                          title="Duplicate job"
                          className="flex items-center gap-1 rounded border border-[var(--border)] px-2 py-1 hover:bg-[var(--surface-muted)]"
                        >
                          <Copy className="h-3 w-3" /> Duplicate
                        </button>
                        <button
                          type="button"
                          disabled={isBusy}
                          onClick={() => handleDelete(job)}
                          title="Delete job"
                          className="flex items-center gap-1 rounded border border-red-400/70 px-2 py-1 text-red-600 hover:bg-red-50 dark:hover:bg-red-950/30"
                        >
                          <Trash2 className="h-3 w-3" /> Delete
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
