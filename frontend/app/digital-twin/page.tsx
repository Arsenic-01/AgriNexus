'use client';

import { useQuery } from '@tanstack/react-query';
import { FarmTwin3D } from '@/components/digital-twin/FarmTwin3D';
import { AlertBanner } from '@/components/ui/AlertBanner';
import { EmptyState } from '@/components/ui/EmptyState';
import { JobContextBar } from '@/components/ui/JobContextBar';
import { apiFetch } from '@/lib/api';
import { useAuthStore } from '@/stores/authStore';
import type { LiveSimulationState, SimulationJob } from '@/types/agrinexus';

export default function DigitalTwinPage() {
  const { activeJobId, setActiveJobId } = useAuthStore();

  const { data: jobs = [], isLoading: jobsLoading } = useQuery({
    queryKey: ['jobs'],
    queryFn: () => apiFetch<SimulationJob[]>('/api/jobs'),
  });

  const jobId = activeJobId || jobs[0]?.id || '';

  const { data: live, isLoading, error } = useQuery({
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
            Interactive 3D farm scene synced to the active simulation state, reservoir, sprinklers, and sensors
          </p>
        </div>
        <JobContextBar jobs={jobs} selectedJobId={jobId} onSelect={setActiveJobId} />
      </div>

      {error && (
        <AlertBanner variant="error">
          Failed to load 3D scene telemetry: {error instanceof Error ? error.message : 'Unknown error'}
        </AlertBanner>
      )}

      {!jobsLoading && !jobId ? (
        <EmptyState
          title="No simulation job selected"
          description="Create and run a simulation job to visualize crops, irrigation sprays, soil moisture, and tank levels in 3D."
          actionLabel="New Simulation Job"
          actionHref="/jobs/new"
        />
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
