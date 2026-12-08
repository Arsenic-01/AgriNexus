'use client';

import { useQuery } from '@tanstack/react-query';
import { apiFetch } from '@/lib/api';
import { useAuthStore } from '@/stores/authStore';
import type { LiveSimulationState, SimulationJob } from '@/types/agrinexus';

export default function IrrigationPage() {
  const { activeJobId, setActiveJobId } = useAuthStore();
  const { data: jobs = [] } = useQuery({
    queryKey: ['jobs'],
    queryFn: () => apiFetch<SimulationJob[]>('/api/jobs'),
  });
  const jobId = activeJobId || jobs[0]?.id || '';

  const { data: live } = useQuery({
    queryKey: ['job-live', jobId],
    queryFn: () => apiFetch<LiveSimulationState>(`/api/jobs/${jobId}/live`),
    enabled: Boolean(jobId),
  });

  const { data: ops } = useQuery({
    queryKey: ['job-ops', jobId],
    queryFn: () => apiFetch<Record<string, unknown>>(`/api/jobs/${jobId}/operational-summary`),
    enabled: Boolean(jobId),
  });

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h1 className="text-lg font-semibold">Irrigation Schedules &amp; Dynamic Reallocation</h1>
          <p className="text-xs text-[var(--text-muted)]">
            Active &amp; upcoming irrigation cycles, field availability, and rainfall-triggered rights reallocation
          </p>
        </div>
        {jobs.length > 0 && (
          <select
            value={jobId}
            onChange={(e) => setActiveJobId(e.target.value)}
            className="rounded border border-[var(--border)] bg-[var(--surface)] px-3 py-1.5 text-xs"
          >
            {jobs.map((j) => (
              <option key={j.id} value={j.id}>{j.name}</option>
            ))}
          </select>
        )}
      </div>

      {live && (
        <>
          <div className="panel p-4 overflow-x-auto">
            <h2 className="text-sm font-semibold mb-2">Field Water &amp; Operational Status</h2>
            <table className="w-full text-xs">
              <thead>
                <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                  <th className="py-1.5 pr-3">Field</th>
                  <th className="py-1.5 pr-3">Operational</th>
                  <th className="py-1.5 pr-3">Water Status</th>
                  <th className="py-1.5 pr-3">Estimated VWC</th>
                  <th className="py-1.5 pr-3">Reserved (L)</th>
                  <th className="py-1.5 pr-3">Consumed (L)</th>
                  <th className="py-1.5">State Flags</th>
                </tr>
              </thead>
              <tbody>
                {live.fields.map((f) => (
                  <tr key={f.id} className="border-b border-[var(--border)] last:border-0">
                    <td className="py-2 pr-3 font-medium">{f.name}</td>
                    <td className="py-2 pr-3">{f.operational_status}</td>
                    <td className="py-2 pr-3">{f.water_status}</td>
                    <td className="py-2 pr-3">{f.estimated_vwc !== null ? `${(f.estimated_vwc * 100).toFixed(2)}%` : 'Review Required'}</td>
                    <td className="py-2 pr-3">{f.reserved_liters.toFixed(1)}</td>
                    <td className="py-2 pr-3">{f.consumed_liters.toFixed(1)}</td>
                    <td className="py-2">
                      {f.is_irrigating && <span className="mr-1 rounded bg-sky-100 px-1.5 py-0.5 text-sky-800">Irrigating</span>}
                      {f.is_frozen && <span className="rounded bg-slate-200 px-1.5 py-0.5 text-slate-800">Frozen</span>}
                      {!f.is_irrigating && !f.is_frozen && <span className="text-[var(--text-muted)]">Nominal</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel p-4 overflow-x-auto">
            <h2 className="text-sm font-semibold mb-2">Irrigation Schedule Timeline ({live.schedules.length})</h2>
            {live.schedules.length === 0 ? (
              <div className="text-xs text-[var(--text-muted)]">No irrigation schedules created yet for this job.</div>
            ) : (
              <table className="w-full text-xs">
                <thead>
                  <tr className="border-b border-[var(--border)] text-left text-[var(--text-muted)]">
                    <th className="py-1.5 pr-3">Field</th>
                    <th className="py-1.5 pr-3">Status</th>
                    <th className="py-1.5 pr-3">Window</th>
                    <th className="py-1.5 pr-3">Flow</th>
                    <th className="py-1.5 pr-3">Allocated / Consumed</th>
                    <th className="py-1.5">Decision Explanation</th>
                  </tr>
                </thead>
                <tbody>
                  {live.schedules.map((s) => (
                    <tr key={s.id} className="border-b border-[var(--border)] last:border-0">
                      <td className="py-2 pr-3 font-medium">{s.field_name}</td>
                      <td className="py-2 pr-3 font-semibold">{s.status}</td>
                      <td className="py-2 pr-3">{s.scheduled_start.slice(11, 16)} → {s.scheduled_end.slice(11, 16)}</td>
                      <td className="py-2 pr-3">{s.active_flow_l_min} L/min</td>
                      <td className="py-2 pr-3">{s.allocated_liters.toFixed(1)} / {s.consumed_liters.toFixed(1)} L</td>
                      <td className="py-2 text-[var(--text-muted)]">{s.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        </>
      )}

      {ops && (
        <div className="panel p-4 text-xs space-y-1.5">
          <h2 className="text-sm font-semibold">Operational Query Snapshot (Q1–Q12 Verification)</h2>
          <div>Currently Irrigating Fields: <strong>{(ops.q1_currently_irrigating as unknown[]).length}</strong></div>
          <div>Upcoming Schedules: <strong>{(ops.q2_upcoming_irrigation as unknown[]).length}</strong></div>
          <div>Reallocations Recorded: <strong>{(ops.q11_reallocations as unknown[]).length}</strong></div>
        </div>
      )}
    </div>
  );
}
