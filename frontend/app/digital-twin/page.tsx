'use client';

import Link from 'next/link';
import { useQuery } from '@tanstack/react-query';
import { FarmTwin3D } from '@/components/digital-twin/FarmTwin3D';
import { apiFetch } from '@/lib/api';
import { useAuthStore } from '@/stores/authStore';
import type { LiveSimulationState, SimulationJob } from '@/types/agrinexus';

export default function DigitalTwinPage() {
  const { activeJobId, setActiveJobId } = useAuthStore();

  const { data: jobs = [] } = useQuery({
    queryKey: ['jobs'],
    queryFn: () => apiFetch<SimulationJob[]>('/api/jobs'),
  });

  const jobId = activeJobId || jobs[0]?.id || '';

  const { data: live, isLoading } = useQuery({
    queryKey: ['job-live', jobId],
    queryFn: () => apiFetch<LiveSimulationState>(`/api/jobs/${jobId}/live`),
    enabled: Boolean(jobId),
    refetchInterval: 2000,
  });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">Interactive 3D Digital Twin</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Synchronized Three.js visualization of authoritative simulation state, water tank, sprinklers, and sensors
          </p>
        </div>

        {jobs.length > 0 && (
          <select
            value={jobId}
            onChange={(e) => setActiveJobId(e.target.value)}
            className="rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs"
          >
            {jobs.map((j) => (
              <option key={j.id} value={j.id}>
                {j.name} ({j.status})
              </option>
            ))}
          </select>
        )}
      </div>

      {!jobId ? (
        <div className="panel p-8 text-center text-xs text-[var(--text-muted)] space-y-2">
          <div>No simulation job selected or created yet.</div>
          <Link
            href="/jobs/new"
            className="inline-block rounded bg-agri-600 px-3 py-1.5 text-white font-medium"
          >
            Create Simulation Job
          </Link>
        </div>
      ) : isLoading || !live ? (
        <div className="panel p-8 text-center text-xs text-[var(--text-muted)]">
          Loading 3D simulation scene...
        </div>
      ) : (
        <FarmTwin3D state={live} />
      )}
    </div>
  );
}
