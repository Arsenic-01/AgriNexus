'use client';

import Link from 'next/link';
import { useState } from 'react';
import { useRouter } from 'next/navigation';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, Copy, Pencil, Plus, Trash2, X } from 'lucide-react';
import { apiFetch } from '@/lib/api';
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
            Independent, checkpointed agricultural simulation experiments — rename, duplicate, or delete runs
          </p>
        </div>
        <Link
          href="/jobs/new"
          className="flex items-center gap-1.5 rounded bg-agri-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-agri-700"
        >
          <Plus className="h-3.5 w-3.5" /> Configure New Job
        </Link>
      </div>

      {error && (
        <div className="rounded border border-red-400 bg-red-50 dark:bg-red-950/30 px-3 py-2 text-xs text-red-700 dark:text-red-300">
          {error}
        </div>
      )}
      {feedback && (
        <div className="rounded border border-agri-500 bg-agri-50 dark:bg-agri-900/30 px-3 py-2 text-xs text-agri-700 dark:text-agri-200">
          {feedback}
        </div>
      )}

      <div className="panel p-4">
        {isLoading ? (
          <div className="text-xs text-[var(--text-muted)]">Loading simulation jobs...</div>
        ) : jobs.length === 0 ? (
          <div className="py-8 text-center text-xs text-[var(--text-muted)] space-y-2">
            <div>No simulation jobs yet. Click &quot;Configure New Job&quot; to run a 7-day simulation.</div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                  <th className="py-2 pr-3">Job Name</th>
                  <th className="py-2 pr-3">Algorithm</th>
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
                              title="Save name"
                              className="rounded bg-agri-600 p-1 text-white hover:bg-agri-700"
                            >
                              <Check className="h-3.5 w-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={() => setEditingId(null)}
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
                      <td className="py-2.5 pr-3">{job.algorithm}</td>
                      <td className="py-2.5 pr-3 font-medium">{job.status}</td>
                      <td className="py-2.5 pr-3">{job.research_outcome}</td>
                      <td className="py-2.5 pr-3">{job.duration_days}d ({job.tick_minutes}m)</td>
                      <td className="py-2.5 pr-3">{job.initial_water_budget_l} L</td>
                      <td className="py-2.5 pr-3">{job.current_tick}/{job.total_ticks}</td>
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
    </div>
  );
}
