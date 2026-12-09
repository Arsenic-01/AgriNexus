'use client';

import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { AlertBanner } from '@/components/ui/AlertBanner';
import { StatusBadge } from '@/components/ui/StatusBadge';
import { apiFetch } from '@/lib/api';
import { formatAlgorithm } from '@/lib/formatters';
import type { Farm, SimulationJob } from '@/types/agrinexus';

interface DashboardResponse {
  stats: {
    total_users: number | null;
    total_farms: number;
    total_fields: number;
    total_jobs: number;
    running_jobs: number;
    completed_jobs: number;
    failed_jobs: number;
    passed_evaluations: number;
    failed_evaluations: number;
  };
  recent_jobs: SimulationJob[];
  farms: Farm[];
  model_status: string;
  model_versions: Record<string, string>;
}

export default function DashboardPage() {
  const { data, isLoading, error } = useQuery({
    queryKey: ['dashboard-stats'],
    queryFn: () => apiFetch<DashboardResponse>('/api/dashboard/stats'),
  });

  if (isLoading) {
    return <div className="panel p-6 text-xs text-[var(--text-muted)]">Loading operational overview...</div>;
  }
  if (error || !data) {
    return (
      <AlertBanner variant="error">
        Failed to load dashboard: {error instanceof Error ? error.message : 'Backend unavailable'}
      </AlertBanner>
    );
  }

  const s = data.stats;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold">Operational Overview</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Summary of configured farms, simulation jobs, and active ML models
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="rounded border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1.5">
            ML Pipeline: <strong className="capitalize">{data.model_status.replaceAll('_', ' ')}</strong>
          </span>
          <Link
            href="/jobs/new"
            className="rounded bg-agri-600 px-3.5 py-1.5 font-medium text-white hover:bg-agri-700"
          >
            New Simulation Job
          </Link>
        </div>
      </div>

      {/* KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3">
        {[
          { label: 'Total Farms', value: s.total_farms },
          { label: 'Configured Fields', value: s.total_fields },
          { label: 'Simulation Jobs', value: s.total_jobs },
          { label: 'Completed / Running', value: `${s.completed_jobs} / ${s.running_jobs}` },
          { label: 'Passed Evaluations', value: `${s.passed_evaluations} (${s.failed_evaluations} warn/fail)` },
        ].map((kpi) => (
          <div key={kpi.label} className="panel p-3.5">
            <div className="text-[11px] text-[var(--text-muted)]">{kpi.label}</div>
            <div className="mt-1 text-lg sm:text-xl font-semibold tabular-nums">{kpi.value}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-start">
        {/* Recent Jobs */}
        <div className="lg:col-span-2 panel p-4 space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold">Recent Simulation Jobs</h2>
            <Link href="/jobs" className="text-xs text-agri-600 hover:underline">
              View all jobs
            </Link>
          </div>

          {data.recent_jobs.length === 0 ? (
            <div className="panel-muted p-6 text-center text-xs text-[var(--text-muted)] space-y-2">
              <div>No simulation jobs executed yet.</div>
              <Link href="/jobs/new" className="inline-block text-agri-600 font-medium hover:underline">
                Create your first 7-day simulation
              </Link>
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                    <th className="py-2 pr-3">Job</th>
                    <th className="py-2 pr-3">Strategy</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Evaluation</th>
                    <th className="py-2 pr-3">Budget</th>
                    <th className="py-2">Progress</th>
                  </tr>
                </thead>
                <tbody>
                  {data.recent_jobs.map((job) => (
                    <tr key={job.id} className="border-b border-[var(--border)] last:border-0">
                      <td className="py-2 pr-3 font-medium">
                        <Link href={`/jobs/${job.id}`} className="text-agri-600 hover:underline">
                          {job.name}
                        </Link>
                      </td>
                      <td className="py-2 pr-3 text-[var(--text-muted)]">{formatAlgorithm(job.algorithm)}</td>
                      <td className="py-2 pr-3"><StatusBadge status={job.status} /></td>
                      <td className="py-2 pr-3"><StatusBadge status={job.research_outcome} /></td>
                      <td className="py-2 pr-3 tabular-nums">{job.initial_water_budget_l} L</td>
                      <td className="py-2 tabular-nums">
                        {job.current_tick}/{job.total_ticks}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>

        {/* Active Farms & Model Versions */}
        <div className="space-y-4">
          <div className="panel p-4 space-y-2.5">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Virtual Farms ({s.total_farms})</h2>
              <Link href="/farms" className="text-xs text-agri-600 hover:underline">
                Manage all
              </Link>
            </div>
            {data.farms.slice(0, 4).map((farm) => (
              <Link
                key={farm.id}
                href={`/farms?id=${farm.id}`}
                className="block panel-muted p-2.5 text-xs hover:border-agri-600 transition-colors"
              >
                <div className="font-medium truncate">{farm.name}</div>
                <div className="text-[11px] text-[var(--text-muted)]">
                  {farm.field_count} fields · {farm.total_area_m2} m² · {farm.source_type}
                </div>
              </Link>
            ))}
          </div>

          <div className="panel p-4 space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold">Active Model Versions</h2>
              <Link href="/predictions" className="text-xs text-agri-600 hover:underline">
                Details
              </Link>
            </div>
            {Object.entries(data.model_versions).map(([k, v]) => (
              <div key={k} className="flex items-center justify-between gap-2 border-b border-[var(--border)] py-1 last:border-0">
                <span className="text-[var(--text-muted)] capitalize">{k.replaceAll('_', ' ')}</span>
                <span className="font-mono text-[11px] truncate">{v}</span>
              </div>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}
